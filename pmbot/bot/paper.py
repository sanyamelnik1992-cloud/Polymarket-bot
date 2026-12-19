"""Paper broker: simulates resting post-only bids against the live public trade stream.

Fill rule (conservative "trade-through", identical to pmbot.maker_sim):
  our BUY at b on token X is hit by
    - a taker SELL of X executed at a price  < b        (we would have been the better bid)
    - a taker BUY of the complement at q with 1-q < b   (mint match against our bid)
  Equal price = we would be in the queue behind earlier orders -> no fill.
Queue model (paper_queue=True): the order joins the back of the queue at its price, behind the size shown there
at placement; trades AT our price first use up that queue, the rest fills us. Cancellations of orders ahead of us
are ignored (we never move up without trades), so this still undercounts fills at the touch.
Latency: an order becomes live `place_latency_ms` after the decision; a cancel takes effect
`cancel_latency_ms` after the decision. Trades are compared on the exchange match timestamp.
Re-quotes follow the live sequence (cancel confirmed, then place): a replacement bid on the same window side goes
live only after the old one is gone, and never if the old one filled while it was being cancelled (live gets
"matched" back and skips the re-bid). Without this a fast sweep filled both and over-closed a pair (replay 8 Nov).
"""
import asyncio
import bisect
import heapq
import itertools
import random
import time
from dataclasses import dataclass

from ..fees import fee_per_share


@dataclass
class PaperOrder:
    id: str
    token: str
    key: str            # window key
    side: str           # "U" / "D" (which outcome we bid for)
    price: float
    size: float
    remaining: float
    live_from: int
    cancel_at: int | None = None
    expires_at: int | None = None
    q_ahead: float | None = None   # queue model: shares ahead of us at our price (None = model off)
    after: frozenset = frozenset()  # ids of orders on the same window side that were being cancelled at placement
    checked: bool = False           # HonestPaperBroker: the post-only check at arrival was done
    dead: bool = False              # HonestPaperBroker: refused at arrival (it met the ask): never rested
    touched: int | None = None      # HonestPaperBroker: ms of the last print AT our price that did not fill us

    def live_at(self, ts):
        if ts < self.live_from:
            return False
        if self.cancel_at is not None and ts >= self.cancel_at:
            return False
        if self.expires_at is not None and ts >= self.expires_at:
            return False
        return self.remaining > 1e-9


class PaperBroker:
    mode = "paper"

    def __init__(self, place_latency_ms=150, cancel_latency_ms=150, on_fill=None, journal=None, fill_at_touch=False,
                 queue=False):
        self.place_latency = place_latency_ms
        self.cancel_latency = cancel_latency_ms
        self.touch = 1e-9 if fill_at_touch else -1e-9   # >0: a print at our price fills us (front of the queue)
        self.queue = queue
        self.orders = {}
        self._ids = itertools.count(1)
        self.on_fill = on_fill
        self.journal = journal

    async def start(self):
        return True

    async def stop(self):
        await self.cancel_all()

    async def place(self, token, key, side, price, size, now_ms, expiration_s=None, queue_ahead=None, end_s=None):
        oid = f"p{next(self._ids)}"
        exp = (expiration_s - 60) * 1000 if expiration_s else None   # GTD: effective expiry is 60s earlier
        live_from = now_ms + self.place_latency
        prev = [o for o in self.orders.values() if o.key == key and o.side == side and o.remaining > 1e-9
                and o.cancel_at is not None and o.cancel_at > now_ms]
        if prev:                       # live: the re-bid is sent once the cancel is confirmed
            live_from = max(live_from, max(o.cancel_at for o in prev) + self.place_latency)
        self.orders[oid] = PaperOrder(oid, token, key, side, price, size, size, live_from,
                                      expires_at=exp,
                                      q_ahead=float(queue_ahead or 0.0) if self.queue else None,
                                      after=frozenset(o.id for o in prev))
        return oid

    async def cancel(self, oids, now_ms):
        for oid in oids:
            o = self.orders.get(oid)
            if o and o.cancel_at is None:
                o.cancel_at = now_ms + self.cancel_latency

    async def cancel_all(self, now_ms=None):
        import time
        now_ms = now_ms or int(time.time() * 1000)
        await self.cancel(list(self.orders), now_ms)

    def gc(self, now_ms):
        """Forget orders that can no longer fill (cancelled long ago / filled)."""
        for oid in [k for k, o in self.orders.items()
                    if o.remaining <= 1e-9 or (o.cancel_at is not None and o.cancel_at < now_ms - 10_000)]:
            self.orders.pop(oid, None)

    def on_public_trade(self, token, complement_of, side, price, size, ts_ms):
        """Feed one public trade (taker side). `complement_of(token)` returns the other outcome token."""
        other = complement_of(token)
        # candidate orders: bids on `token` hit by a taker SELL, bids on the complement hit by a taker BUY
        cands = []
        for o in self.orders.values():
            if not o.live_at(ts_ms):
                continue
            if o.token == token and side == "SELL":
                px = price
            elif o.token == other and side == "BUY":
                px = 1 - price
            else:
                continue
            if px < o.price + self.touch:
                cands.append((o, size))
            elif o.q_ahead is not None and abs(px - o.price) < 1e-6:
                # a print AT our price: it eats the queue ahead of us first
                used = min(o.q_ahead, size)
                o.q_ahead -= used
                if size - used > 1e-9:
                    cands.append((o, size - used))
        left = size
        for o, avail in sorted(cands, key=lambda x: -x[0].price):   # best bid first
            if left <= 1e-9:
                break
            q = min(o.remaining, left, avail)
            o.remaining -= q
            left -= q
            if o.cancel_at is not None:    # filled while being cancelled: live would not have sent the re-bid
                for n in self.orders.values():
                    if o.id in n.after and (n.cancel_at is None or n.cancel_at > ts_ms):
                        n.cancel_at = min(n.live_from, ts_ms)
            fill = {"order_id": o.id, "token": o.token, "key": o.key, "side": o.side, "price": o.price,
                    "size": q, "fee_eq": fee_per_share(o.price) * q, "ts": ts_ms}
            if self.journal:
                self.journal.log("fill", mode="paper", **fill)
            if self.on_fill:
                self.on_fill(fill)


# ------------------------------------------------------------------------------------------------ the honest paper broker
# reports/110 (3 Dec): what the LIVE maker measured on 7 667 real orders (26 Nov - 2 Dec), and what the plain paper broker above
# assumes instead. On the same 101 windows the live maker had 41 % more fills than its paper twin, the extra ones lost money, and the
# twin's own profit came from fills the live maker never got.
#   1. The exchange's answer time is not a constant. It is slowest exactly when a quote must be pulled: after a Binance move of
#      0.6-1.2 bp in 2 s a cancel took 435 ms (median) and 807 ms (p75), after a calm 2 s 195 / 431 ms; a taker order is held 250 ms
#      (docs: "taker delay", clob-markets `itode`), so a cancel that needs more than that loses the race. Paper: 190 ms, always.
#   2. The bot WAITS for each answer (it cannot cancel an order it has no id for; the decision pass is stuck behind the request);
#      paper calls return at once.
#   3. A taker who clears a price level takes our order with it, although we are the last in the queue; the makers ahead of us
#      cancel first and leave us at the front. Paper counted the queue as it stood when we placed and never shortened it.
#   4. A fill reaches the bot 0.5-1.9 s after the match (median 0.8 s): until then it quotes on a stale position. Paper: at once.
#   5. A post-only bid that meets the ask on arrival is refused and the token pauses 300 ms. Paper: it rested.
HONEST_Q = (0.05, 0.25, 0.5, 0.75, 0.9, 0.97, 0.995)        # quantiles of the tables below
HONEST_STRESS_BP = (0.25, 0.6, 1.2, 2.5)                     # bucket edges: |Binance move| of the 2 s before the request, bp
HONEST_PLACE_MS = ((46, 86, 175, 392, 689, 1134, 2205), (58, 120, 228, 499, 883, 1533, 2759), (74, 152, 313, 656, 1067, 1867, 2741),
                   (86, 172, 317, 807, 1376, 2111, 3431), (139, 275, 617, 1226, 1849, 2277, 2814))
HONEST_CANCEL_MS = ((45, 100, 195, 431, 755, 1299, 2314), (59, 137, 306, 595, 1003, 1754, 2733), (90, 190, 435, 807, 1276, 2007, 2808),
                    (103, 206, 428, 977, 1530, 2147, 3302), (152, 274, 743, 1462, 1973, 2573, 4106))
# reports/155 (19 Dec): the NEX engine (live since 14 Dec) answers ~9x faster. pmbot-latprobe, 19 Dec 14:00-15:58 UTC (a Saturday), 481
# places / 320 cancels of 5-share bids 20+ c under the book, 0 refusals, 0 errors: cancel after a >= 2.5 bp move 48 ms median, 63 ms p90
# (old engine 7 Dec: 444 / 1459). Per bucket the element-wise max of its own quantiles and the pooled ones (reports/155_tools/nex_tables.py;
# on NEX the time hardly depends on the move, the small buckets are noisy). To be rebuilt with the Monday 21 Dec session.
HONEST_PLACE_MS_NEX = ((37, 42, 46, 50, 59, 77, 146), (38, 42, 45, 53, 60, 122, 180), (37, 42, 45, 50, 59, 77, 146),
                       (37, 42, 45, 50, 61, 77, 160), (40, 45, 48, 58, 75, 88, 146))
HONEST_CANCEL_MS_NEX = ((32, 37, 41, 53, 74, 91, 196), (38, 43, 56, 63, 76, 99, 196), (32, 37, 43, 58, 79, 99, 209),
                        (33, 38, 42, 53, 77, 94, 210), (35, 38, 48, 56, 74, 91, 196))
HONEST_TABLES = {"old": (HONEST_PLACE_MS, HONEST_CANCEL_MS),       # execution.paper_latency: the live maker tests of 26 Nov - 2 Dec
                 "nex": (HONEST_PLACE_MS_NEX, HONEST_CANCEL_MS_NEX)}   # the NEX probe of 19 Dec
HONEST_KNOWN_MS = (0, 460, 810, 1260, 1850, 2830, 5480)     # a fill reaches the bot this long after the match (the account stream;
                                                             # not measured on NEX: one fill in the probe, the old times are kept)
HONEST_NET_MS = 15                                           # the answer's way back: the order acts this long before we hear of it
HONEST_CROSS_PAUSE_MS = 300                                  # MakerLiveCfg.cross_pause_ms
HONEST_CLEAR_WAIT_MS = 300                                   # the book is read this long after a print at our price (was the level cleared?)


def sample_q(vals, u, qs=HONEST_Q):
    """The value at quantile u of a distribution given by its quantiles (piecewise linear; flat beyond the last one)."""
    if u <= qs[0]:
        return vals[0] * (0.5 + 0.5 * u / qs[0])
    for i in range(1, len(qs)):
        if u <= qs[i]:
            w = (u - qs[i - 1]) / (qs[i] - qs[i - 1])
            return vals[i - 1] + w * (vals[i] - vals[i - 1])
    return float(vals[-1])


class HonestPaperBroker(PaperBroker):
    """PaperBroker with the five things of the list above. `stress(key)` = |Binance move| of the last 2 s in bp, `level(token, price)` =
    the size displayed at that price now (None = no book), `ask(token)` = the best ask now; the bot calls `pump(now_ms)` every pass.
    A `place` / `cancel` call takes as long as the exchange would (it sleeps), `cancel` returns the ids that were matched before it
    took effect (as the live broker does), `is_resting(id)` is what the BOT believes. The random draws are seeded (`seed`)."""
    honest = True

    def __init__(self, on_fill=None, journal=None, stress=None, level=None, ask=None, seed=None, sleep=asyncio.sleep, clock=None,
                 latency="old"):
        super().__init__(0, 0, on_fill=self._matched, journal=journal, queue=True)
        self.place_ms, self.cancel_ms = HONEST_TABLES[latency]        # reports/155: "old" engine or "nex"
        self._bot_fill = on_fill
        self.stress = stress or (lambda key: 0.0)
        self.level = level or (lambda token, price: None)
        self.ask = ask or (lambda token: None)
        self.rng = random.Random(seed)
        self.sleep = sleep
        self.clock = clock or (lambda: int(time.time() * 1000))
        self.believed = set()          # ids the bot believes resting
        self.pending = []              # (known at ms, n, fill): matched, the bot does not know yet
        self._n = itertools.count()
        self.pause = {}                # token -> ms: no new order before (a post-only refusal)
        self.stats = {"placed": 0, "crossed": 0, "cancels": 0, "cancel_late": 0, "fills": 0, "cleared": 0,
                      "place_ms": None, "cancel_ms": None}

    # ---------------------------------------------------------------- time
    def latency(self, table, key):
        i = bisect.bisect_right(HONEST_STRESS_BP, abs(self.stress(key) or 0.0))
        return sample_q(table[i], self.rng.random())

    # ---------------------------------------------------------------- orders
    def is_resting(self, oid):
        return oid in self.believed

    async def place(self, token, key, side, price, size, now_ms, expiration_s=None, queue_ahead=None, end_s=None):
        now = self.clock()                           # the request leaves NOW: the pass's own `now_ms` is older by the calls before it
        if now < self.pause.get(token, 0):
            return None
        lat = self.latency(self.place_ms, key)
        oid = f"h{next(self._ids)}"
        o = PaperOrder(oid, token, key, side, price, size, size, int(now + max(20, lat - HONEST_NET_MS)),
                       q_ahead=float(queue_ahead or 0.0))
        self.orders[oid] = o
        self.stats["placed"] += 1
        self.stats["place_ms"] = round(lat)
        await self.sleep(lat / 1000.0)
        self._arrive(o)
        if o.dead:                                   # the answer: refused, nothing rests
            self.orders.pop(oid, None)
            self.pause[token] = self.clock() + HONEST_CROSS_PAUSE_MS
            return None
        self.believed.add(oid)
        return oid

    async def place_many(self, orders, now_ms):
        """ONE request for several bids (the exchange takes up to 15 a call): one answer time for all of them. orders = [(token, key,
        side, price, size, queue_ahead)]; returns their ids in the same order (None = refused, as `place` does)."""
        if not 1 <= len(orders) <= 15:
            raise ValueError("place_many: 1 to 15 orders a call")
        now = self.clock()
        lat = self.latency(self.place_ms, orders[0][1])
        made = []
        for token, key, side, price, size, q in orders:
            if now < self.pause.get(token, 0):
                made.append(None)
                continue
            o = PaperOrder(f"h{next(self._ids)}", token, key, side, price, size, size, int(now + max(20, lat - HONEST_NET_MS)),
                           q_ahead=float(q or 0.0))
            self.orders[o.id] = o
            made.append(o)
            self.stats["placed"] += 1
        self.stats["place_ms"] = round(lat)
        await self.sleep(lat / 1000.0)
        out = []
        for o in made:
            if o is None:
                out.append(None)
                continue
            self._arrive(o)
            if o.dead:
                self.orders.pop(o.id, None)
                self.pause[o.token] = self.clock() + HONEST_CROSS_PAUSE_MS
                out.append(None)
            else:
                self.believed.add(o.id)
                out.append(o.id)
        return out

    def _arrive(self, o):
        """The post-only check at arrival (once): a bid at or over the ask of that moment is refused."""
        if o.checked:
            return
        o.checked = True
        a = self.ask(o.token)
        if a is not None and o.price >= a - 1e-9 and o.remaining > 1e-9 and abs(o.remaining - o.size) < 1e-9:
            o.dead = True
            o.remaining = 0.0
            self.stats["crossed"] += 1

    async def cancel(self, oids, now_ms):
        oids = [i for i in oids if i in self.believed]
        if not oids:
            return set()
        now = self.clock()
        o0 = self.orders.get(oids[0])
        lat = self.latency(self.cancel_ms, o0.key if o0 else "")
        eff = int(now + max(20, lat - HONEST_NET_MS))
        for oid in oids:
            o = self.orders.get(oid)
            if o is not None and o.cancel_at is None:
                o.cancel_at = eff
        self.stats["cancel_ms"] = round(lat)
        await self.sleep(lat / 1000.0)
        late = set()
        for oid in oids:
            o = self.orders.get(oid)
            self.believed.discard(oid)
            if o is None or o.remaining <= 1e-9:     # matched before the cancel took effect: the answer says so
                late.add(oid)
        self.stats["cancels"] += len(oids) - len(late)
        self.stats["cancel_late"] += len(late)
        if late:                                     # ... and the bot counts that fill now (live: the stream had it by then)
            self._deliver(lambda f: f["order_id"] in late)
        return late

    async def cancel_all(self, now_ms=None):
        await self.cancel(list(self.believed), now_ms)

    def gc(self, now_ms):
        keep = self.believed | {f["order_id"] for _, _, f in self.pending}
        for oid in [k for k, o in self.orders.items() if k not in keep
                    and (o.remaining <= 1e-9 or (o.cancel_at is not None and o.cancel_at < now_ms - 10_000))]:
            self.orders.pop(oid, None)

    # ---------------------------------------------------------------- fills
    def _matched(self, fill):
        """A match at the exchange: the bot learns of it later (pump), or with the answer of a cancel that came too late."""
        self.stats["fills"] += 1
        heapq.heappush(self.pending, (fill["ts"] + sample_q(HONEST_KNOWN_MS, self.rng.random()), next(self._n), fill))

    def _deliver(self, due):
        keep, out = [], []
        for item in self.pending:
            (out if due(item[2]) else keep).append(item)
        if not out:
            return
        self.pending = keep
        heapq.heapify(self.pending)
        for _, _, fill in sorted(out):
            o = self.orders.get(fill["order_id"])
            if o is not None and o.remaining <= 1e-9:
                self.believed.discard(fill["order_id"])
            if self._bot_fill:
                self._bot_fill(fill)

    def _shorten(self, o, add=0.0):
        """The makers ahead of us cancel: the queue in front of our bid is never longer than the size displayed at its price."""
        if o.q_ahead is None:
            return
        lv = self.level(o.token, o.price)
        if lv is not None:
            o.q_ahead = min(o.q_ahead, max(0.0, lv) + add)

    def on_public_trade(self, token, complement_of, side, price, size, ts_ms):
        other = complement_of(token)
        at_price = []
        for o in self.orders.values():
            if o.dead or not o.live_at(ts_ms):
                continue
            if o.token == token and side == "SELL":
                px = price
            elif o.token == other and side == "BUY":
                px = 1 - price
            else:
                continue
            self._arrive(o)
            if o.dead:
                continue
            same = abs(px - o.price) < 1e-6
            self._shorten(o, size if same else 0.0)   # the book may or may not hold this print yet: allow for it
            if same:
                at_price.append(o)
        super().on_public_trade(token, complement_of, side, price, size, ts_ms)
        for o in at_price:
            if o.remaining > 1e-9:
                o.touched = ts_ms                      # pump: if this print emptied the level, it took us too

    def pump(self, now_ms):
        """Every decision pass: arrivals, the queue, levels cleared by a print at our price, fills the bot may know by now."""
        for o in list(self.orders.values()):
            if o.dead or o.remaining <= 1e-9:
                continue
            if now_ms >= o.live_from:
                self._arrive(o)
                if o.dead:
                    continue
                self._shorten(o)
            if o.touched is not None and now_ms >= o.touched + HONEST_CLEAR_WAIT_MS:
                ts, o.touched = o.touched, None
                lv = self.level(o.token, o.price)
                if lv is not None and lv <= 1e-9 and o.live_at(ts):
                    q, o.remaining = o.remaining, 0.0
                    self.stats["cleared"] += 1
                    fill = {"order_id": o.id, "token": o.token, "key": o.key, "side": o.side, "price": o.price, "size": q,
                            "fee_eq": fee_per_share(o.price) * q, "ts": ts}
                    if self.journal:
                        self.journal.log("fill", mode="paper", **fill)
                    self._matched(fill)
        while self.pending and self.pending[0][0] <= now_ms:
            _, _, fill = heapq.heappop(self.pending)
            o = self.orders.get(fill["order_id"])
            if o is not None and o.remaining <= 1e-9:
                self.believed.discard(fill["order_id"])
            if self._bot_fill:
                self._bot_fill(fill)
