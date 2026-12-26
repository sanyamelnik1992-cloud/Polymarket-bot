"""Two-sided bids in the markets of games that are being played ("Пары", reports/194). Paper mode on real books, and the same code with real orders.

The model is a stranger's wallet (0x0a20f9, every one of its purchases of 28 Nov - 26 Dec 2026 against the official results): outside the NBA, tennis and fights $157 000 turned over with some hundred
dollars at work, +$4 343, 29 of 29 days in plus. Its way:
  1. a market of a game being played: a small post-only bid on EACH of the two outcomes, a little under the best bid of its side. Who sells more than the best bid takes comes down to it; mostly the
     price is back a moment later;
  2. one of the two is filled: from now on only the way out, at the best price of the other side: an order that waits, not one that pays the spread. It buys the other outcome and lets the exchange
     change the pair into a dollar; we SELL what we bought at the best ask, which is the same trade (changing pairs needs a key of its own);
  3. never more than one lot in a market, and again from 1.

What protects such a bid: the exchange holds every taker's order for one second in every sport but the NBA (`hold`, docs.polymarket.com/concepts/order-lifecycle). When something happens on the field the
other bids go within that second, and ours goes 0.05 s after them. So the NBA is not for this bot.

Money: at most one lot a market, `max_positions_usd` in all markets together, the test ends at -`test_stop`. What was not sold when the market ends is worth its result.
The bot "Ловушки: во время игры" has bids in the same markets at fixed low prices (`foreign`): no order of this bot stands at one of them, so neither takes the other's orders for its own, and each reads the
shares of the other from its state file (`neighbours`)."""
import asyncio
import collections
import json
import logging
import math
import os
import time
from dataclasses import dataclass, field, fields

from .. import traps as T
from ..config import GAMMA
from ..gamma import get_json
from .bookfeed import BookFeed
from .maker_live import MakerLiveBroker, MakerLiveCfg
from .traps import DUST, PaperTraps, TrapBroker

log = logging.getLogger("pmbot.pairs")
EPS = 1e-6
LOG = 300                  # so many changes of a book are kept to be put on top of an older answer over REST
ALONE_S = 0.4              # an order of ours needs so long to be seen in the stream: before that its level is not judged


@dataclass
class PairCfg:
    """[pairs] of config/pairs*.toml. Prices in dollars, times in seconds."""
    shares: float = 10.0             # one bid
    max_markets: int = 60            # quoted at the same time
    max_event: int = 6               # of one game
    max_event_positions: int = 4     # purchases of one game that are open at the same time: then no new bid in it
    behind: float = 0.01             # a bid rests so far under the best bid of its side
    edge: float = 0.015              # and at least so far under the middle of the market
    far: float = 0.02                # further away than behind + far
    calm_s: float = 3.0              # for so long: it is raised
    settle_s: float = 5.0            # no new bid on a side whose best bid fell less than so long ago
    min_spread: float = 0.01
    max_spread: float = 0.10
    lo: float = 0.14                 # price of a bid
    hi: float = 0.86
    follow_s: float = 1.0            # somebody offers cheaper than our sale for so long: it follows
    sale_s: float = 3.0              # a fresh purchase can be sold only when it has settled on chain
    part_s: float = 90.0             # fewer shares than the exchange's minimum lot wait so long for the rest of their order, then they go to the best bid
    first_s: float = 60.0            # begins so long after the listed start (until then the bids of "Ловушки: спорт" may be there)
    play_h: float = 2.1              # ends so long after it; purchases are still sold
    min_volume: float = 100.0        # dollars traded so far
    max_volume: float = 1000000.0
    tags: list = field(default_factory=lambda: ["games"])
    skip_sports: list = field(default_factory=lambda: ["nba", "tennis", "esports"])       # T.sport_of
    skip_types: list = field(default_factory=list)
    weights: dict = field(default_factory=dict)         # kind of market (T.market_of: typ) -> its rank is multiplied by so much (the model earned three times as much a share in first-half totals as in winners)
    max_positions_usd: float = 40.0
    test_since: str = "2026-12-26"   # a new date = a new test: a human decision
    test_stop: float = 15.0
    neighbours: list = field(default_factory=list)      # state files of the live bots that can have shares in the same markets
    foreign: list = field(default_factory=lambda: [0.12, 0.06, 0.03])      # prices of their bids: none of ours stands there
    gap_s: float = 0.12              # between two orders of this bot: the exchange takes 40 a second from a wallet, 34 of them belong to the "Ловушки"
    feed_max_age_s: float = 20.0
    universe_every_s: float = 60.0


@dataclass
class Config:
    pairs: PairCfg
    live: MakerLiveCfg
    mode: str
    journal_dir: str
    state_file: str
    kill_file: str = "STOP"


# what a live config may ask for at most (CLAUDE.md: no limit is raised without the owner's word). 26 Dec 2026, the owner before going to sleep: "возьми и обойди их, что бы мы были лучше их ... возможно надйешь
# еще что то новое и еще запустишь", "я даю тебе все возможности так что думай и делай и зарабтывай!"
CAPS = {"shares": 10.0, "max_markets": 120, "max_event": 12, "max_event_positions": 6, "max_positions_usd": 40.0, "test_stop": 15.0}


def load_config(path, live_flag=False):
    """The config, or ValueError. A live config needs --live, a paper one refuses it; the limits of a live one are capped (CAPS)."""
    import tomllib
    with open(path, "rb") as f:
        d = tomllib.load(f)
    if set(d) - {"journal_dir", "pairs", "live", "risk", "execution"}:
        raise ValueError(f"unknown keys {sorted(set(d) - {'journal_dir', 'pairs', 'live', 'risk', 'execution'})}")
    out = []
    for name, cls in (("pairs", PairCfg), ("live", MakerLiveCfg)):
        extra = set(d.get(name) or {}) - {f.name for f in fields(cls)}
        if extra:
            raise ValueError(f"unknown keys in [{name}]: {sorted(extra)}")
        out.append(cls(**(d.get(name) or {})))
    c, lc = out
    mode, risk = (d.get("execution") or {}).get("mode"), d.get("risk") or {}
    if mode not in ("live", "paper") or (mode == "live") != bool(live_flag):
        raise ValueError(f"execution.mode = {mode!r} does not go with --live = {bool(live_flag)}")
    if not risk.get("state_file") or not risk.get("kill_file") or not d.get("journal_dir"):
        raise ValueError("journal_dir, risk.state_file and risk.kill_file are required")
    if mode == "live":
        for k, cap in CAPS.items():
            if not 0 < getattr(c, k) <= cap:
                raise ValueError(f"pairs.{k} = {getattr(c, k)} is outside 0 .. {cap}")
        if not c.neighbours or lc.reserve_usd < 100:
            raise ValueError("pairs: a live bot needs `neighbours` and live.reserve_usd >= 100 (the bids of the other bots stand on the same wallet)")
        if "nba" not in c.skip_sports:
            raise ValueError("pairs.skip_sports: the exchange does not hold takers' orders in the NBA, no real money there")
    if c.shares < 5 or c.shares != int(c.shares) or lc.max_shares != c.shares:
        raise ValueError("pairs.shares: whole shares >= 5, live.max_shares the same")
    if not 0 <= c.behind <= 0.05 or not 0.005 <= c.edge <= 0.10 or not 0 < c.far <= 0.10 or not 0 <= c.min_spread < c.max_spread <= 0.30:
        raise ValueError("pairs: behind 0 - 0.05, edge 0.005 - 0.10, far 0 - 0.10, min_spread < max_spread <= 0.30")
    if not max(c.foreign, default=0.0) + 0.005 < c.lo < c.hi <= 0.95:
        raise ValueError("pairs.lo: above every price of `foreign`, lo < hi <= 0.95")
    if min(c.calm_s, c.settle_s, c.follow_s, c.sale_s, c.part_s) < 0 or not 0 < c.play_h <= 12 or c.first_s < 0 or not 0.03 <= c.gap_s <= 2:
        raise ValueError("pairs: times >= 0, play_h 0 - 12, gap_s 0.03 - 2")
    if any(not 0 < float(w) <= 10 for w in c.weights.values()):
        raise ValueError("pairs.weights: 0 - 10")
    if not 600 <= lc.ttl_s <= 7200:
        raise ValueError("live.ttl_s 600 - 7200")
    return Config(c, lc, mode, d["journal_dir"], risk["state_file"], risk["kill_file"])


# ------------------------------------------------------------------------------------------------ the books
def post_levels(tokens):
    """The whole books of up to 100 tokens as they stand now -> [(token, exchange time in ms, {price: shares} of the bids, of the asks)]; prices in 1/1000 dollar."""
    import requests
    from ..config import CLOB
    r = requests.post(CLOB + "/books", json=[{"token_id": t} for t in tokens], timeout=30, headers={"User-Agent": "research-client/1.0"})
    r.raise_for_status()
    return [(b["asset_id"], int(b.get("timestamp") or 0), side(b.get("bids")), side(b.get("asks"))) for b in r.json()]


def mill(p):
    return int(round(float(p) * 1000))


def side(xs):
    return {mill(x["price"]): float(x["size"]) for x in xs or [] if float(x["size"]) > 0}


class LevelFeed(BookFeed):
    """BookFeed for some hundred markets that keeps every level of the YES book: who stands at the best price beside us can only be told by the sizes. on_book(id) after every message that changed it."""

    def __init__(self, on_book, on_trade, levels=post_levels, connect=None, mono=time.monotonic):
        super().__init__(None, on_trade, connect=connect, mono=mono)
        self.on_book, self._levels = on_book, levels
        self.book, self.hist, self.whole = {}, {}, {}          # id -> ({price: shares} bids, asks); -> its last changes (exchange time, side, price, shares); -> when the stream sent the whole book

    def want(self, ids):
        for i in [i for i in self.ids if i not in ids]:
            for d in (self.book, self.hist, self.whole):
                d.pop(i, None)
        super().want(ids)

    def message(self, raw, c=None):
        if raw[:1] not in "[{":
            return
        d = json.loads(raw)
        for e in d if isinstance(d, list) else [d]:
            if "price_changes" in e:
                self.stats["changes"] += 1
                ts, hit = int(e.get("timestamp") or 0), {}
                if c is not None and ts:
                    c.lag, c.lag_at = time.time() - ts / 1000, c.heard
                for x in e["price_changes"]:
                    t = self.tok.get(x.get("asset_id"))
                    if t is None or t[1] != 0:
                        continue
                    k, p, z = 0 if x["side"] == "BUY" else 1, mill(x["price"]), float(x["size"])
                    self.hist.setdefault(t[0], collections.deque(maxlen=LOG)).append((ts, k, p, z))
                    b = self.book.get(t[0])
                    if b is not None:
                        self.put(b, k, p, z)
                        hit[t[0]] = 1
                for i in hit:
                    self.on_book(i)
                continue
            t, kind = self.tok.get(e.get("asset_id")), e.get("event_type")
            if t is None:
                continue
            if kind == "book" and t[1] == 0:
                self.book[t[0]], self.whole[t[0]] = (side(e.get("bids")), side(e.get("asks"))), self.mono()
                self.on_book(t[0])
            elif kind == "last_trade_price":
                self.stats["trades"] += 1
                self.on_trade(t[0], t[1], e.get("side"), float(e["price"]), float(e["size"]), int(e.get("timestamp") or 0))

    @staticmethod
    def put(b, k, p, z):
        if z > 0:
            b[k][p] = z
        else:
            b[k].pop(p, None)

    async def snapshot(self):
        """REST books of the markets just added, or after a lost connection: what the stream said since then goes on top."""
        J = [i for i in list(self.need) if i in self.ids]
        self.need -= set(J)
        for n in range(0, len(J), 100):
            part, asked = J[n:n + 100], self.mono()
            try:
                got = await asyncio.to_thread(self._levels, [self.ids[i][0] for i in part if i in self.ids])
            except Exception as e:  # noqa: BLE001
                self.stats["snapshot_error"] += 1
                log.info("books: %s", repr(e)[:120])
                self.need |= {i for i in part if i in self.ids and i not in self.book}
                continue
            for t, ts, bids, asks in got:
                x = self.tok.get(t)
                if x is None or self.whole.get(x[0], -1e18) >= asked:
                    continue
                b = (bids, asks)
                for at, k, p, z in self.hist.get(x[0], ()):
                    if at > ts:
                        self.put(b, k, p, z)
                self.book[x[0]] = b
                self.on_book(x[0])


# ------------------------------------------------------------------------------------------------ orders
class PairBroker(TrapBroker):
    """TrapBroker for bids and sales close to the market. An order of the wallet at one of the prices `foreign` belongs to another bot."""
    PRICE_LO, PRICE_HI = 0.01, 0.95
    foreign = ()
    ASK_PAUSE_S = 1.5          # a refused sale: mostly the purchase has not settled yet

    def at_rung(self, price):
        return not any(abs(float(price or 0) - q) < 5e-4 for q in self.foreign)

    def adopts(self, token, price, mo=None):
        return self.at_rung(price) and self.mine(token, price)

    async def place_ask(self, token, key, side, price, size, ttl_s=None):
        oid = await super().place_ask(token, key, side, price, size, ttl_s or self.lc.ttl_s)
        if oid is None and ("ask", token) in self.pause:
            self.pause[("ask", token)] = min(self.pause[("ask", token)], self.mono() + self.ASK_PAUSE_S)
        return oid

    async def reconcile(self, again=False):
        """A hundred orders: each is asked for by its number once a round (TrapBroker reads the list of the whole wallet, thousands of orders of the other bots)."""
        tot, now = 0.0, self.clock()
        for oid in [k for k, o in self.orders.items() if now - o.t > 20]:
            tot += await MakerLiveBroker.account(self, oid)
            await self._sleep(0.05)
        return tot

    async def resolve_suspect(self):
        """An order without an answer may rest: the open orders of that market at a price of ours that we do not know are taken off. The other bots' stay."""
        for tok in list(self.suspect):
            ids = []
            async for o in self.client.list_open_orders(asset_id=tok, market=self.markets[tok]).iter_items() if tok in self.markets else self.client.list_open_orders().iter_items():
                if str(getattr(o, "asset_id", "") or "") == tok and o.id not in self.orders and self.at_rung(getattr(o, "price", None)):
                    ids.append(o.id)
            await self.cancel_ids(ids)
            if not ids:
                self.suspect.discard(tok)
                self.log("mm_suspect_cleared", tokens=1)


class PaperPairs(PaperTraps):
    """No exchange: an order waits behind everything that stood at its price when it came, and is filled by what was really traded. Our orders are not in the real book."""
    foreign = ()

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.ahead, self.level = {}, lambda token, sell, price: 0.0        # order id -> shares before it; the size of a level now (set by the bot)

    async def _place(self, token, key, side, price, size, ttl_s, sell):
        oid = await super()._place(token, key, side, price, size, ttl_s, sell)
        self.ahead[oid] = self.level(token, sell, price)
        return oid

    def _drop(self, oid):
        super()._drop(oid)
        self.ahead.pop(oid, None)

    def tape(self, sold, q, bought, size):
        """One traded level: somebody sold `sold` at q (= bought the other token at 1 - q)."""
        for tok, sell, px in ((sold, False, q), (bought, True, round(1 - q, 4))):
            for oid in list(self.by_tok.get(tok, ())):
                o = self.orders[oid]
                if (oid in self.sells) != sell:
                    continue
                d = (o.price - px) * (-1 if sell else 1)       # > 0: the trade went on past our price
                n = size if d > 5e-4 else max(0.0, size - self.ahead.get(oid, 0.0)) if d > -5e-4 else 0.0
                if abs(d) <= 5e-4:
                    self.ahead[oid] = max(0.0, self.ahead.get(oid, 0.0) - size)
                n = min(n, o.remaining)
                if n <= EPS:
                    continue
                o.remaining -= n
                if o.remaining <= EPS:
                    self._drop(oid)
                self.stats["fills"] += 1
                self.on_fill({"order_id": oid, "token": tok, "key": o.key, "side": o.side, "price": o.price, "size": n, "ts": int(self.clock() * 1000)})


# ------------------------------------------------------------------------------------------------ the bot
class Slot:
    """One place for an order: the bid for an outcome (`sell` False) or the sale of its shares."""
    __slots__ = ("cid", "s", "sell", "tok", "oid", "price", "size", "t", "busy", "nx", "pt", "far_t", "retry_at", "no")

    def __init__(self, cid, s, sell, tok):
        self.cid, self.s, self.sell, self.tok = cid, s, sell, tok
        self.oid = self.price = self.nx = self.pt = self.far_t = None
        self.size = self.t = self.retry_at = 0.0
        self.busy, self.no = False, 0


class Pairs:
    PLACES = 3                 # orders on their way at the same time

    def __init__(self, cfg, journal, broker=None, clock=time.time, get=get_json, feed=None):
        self.cfg, self.c, self.journal, self.clock, self._get = cfg, cfg.pairs, journal, clock, get
        c = self.c
        n = 4 * c.max_markets + 100
        self.broker = broker or (PairBroker if cfg.mode == "live" else PaperPairs)(cfg.live, max_bids=n, need_usd=c.max_positions_usd, per_token=2, journal=journal)
        b = self.broker
        b.on_fill, b.on_unfill, b.quote, b.held, b.mine, b.foreign = self.on_fill, self.on_unfill, self.best_of_token, self.shares_held, self.is_mine, tuple(c.foreign)
        b.others, b.urgent, b.yields = self.shares_of_others, True, False
        b.level = self.level_of
        self.feed = feed or LevelFeed(self.look, self.on_trade)
        self.M, self.tok, self.order = {}, {}, []              # condition id -> market; token -> (condition id, 0 / 1); the chosen ones, best first
        self.sl = {}                                           # condition id -> its four places
        self.top, self.bad = {}, {}                            # condition id -> best bid and ask of the others; (condition id, 0 / 1) -> when the best bid of that outcome fell last
        self.pos, self.by_day, self.realized, self.bets, self.lost, self.stopped = {}, {}, 0.0, 0, 0, ""
        self.over, self.left = {}, []                          # shares whose market is decided and that still lie in the wallet: "condition id|side" -> [shares, until]; tokens of an earlier run
        self.why, self.stats, self.wake, self.dirty = "", collections.Counter(), asyncio.Event(), set()
        self._stop, self._kill, self._bg, self._theirs = False, (0.0, False), set(), {}
        self._sem, self._free_at, self._waits = asyncio.Semaphore(self.PLACES), 0.0, {}
        self.pulls, self.trips = collections.deque(maxlen=5000), collections.deque(maxlen=5000)
        self.sellable = None
        self.load_state()

    # ---------------------------------------------------------------- state
    def load_state(self):
        try:
            with open(self.cfg.state_file) as f:
                d = json.load(f)
        except FileNotFoundError:
            return
        self.pos, self.by_day, self.over, self.left = d["positions"], d["realized_by_day"], d.get("over") or {}, d.get("tokens") or []       # a damaged file raises: a human looks
        for p in self.pos.values():
            p.update(busy=False, next=0.0, no=0)
        if d["test_since"] == self.c.test_since:
            self.realized, self.bets, self.lost, self.stopped = d["realized"], d["bets"], d["lost"], d["stopped"]

    def save(self):
        f = self.cfg.state_file
        os.makedirs(os.path.dirname(f) or ".", exist_ok=True)
        with open(f + ".tmp", "w") as h:
            json.dump({"test_since": self.c.test_since, "realized": round(self.realized, 6), "bets": self.bets, "lost": self.lost, "stopped": self.stopped, "positions": self.pos,
                       "over": self.over, "realized_by_day": self.by_day, "tokens": sorted({t for c in self.sl for t in self.M[c]["tok"]} | {p["tok"] for p in self.pos.values()}),
                       "killed_day": self._day() if self.stopped else None, "kill_reason": self.stopped}, h)
        os.replace(f + ".tmp", f)

    def _day(self):
        return time.strftime("%Y-%m-%d", time.gmtime(self.clock()))

    def is_mine(self, token, price=None):
        """Can an order of the wallet that we do not know be ours? Before our first minute the bids of "Ловушки: спорт" are there."""
        m = self.M.get((self.tok.get(token) or ("",))[0])
        return m is not None and self.clock() >= m["start"] + self.c.first_s - 1.0

    def shares_held(self, token):
        k = self.tok.get(token)
        return sum(p["n"] for p in self.pos.values() if p["tok"] == token) + (self.over.get(f"{k[0]}|{k[1]}", (0.0,))[0] if k else 0.0)

    def shares_of_others(self, token):
        """Shares of the token that belong to another live bot, from its state file (read again only when it has changed)."""
        k, n = self.tok.get(token), 0.0
        for f in self.c.neighbours if k else ():
            try:
                at = os.stat(f)
                at = (at.st_mtime_ns, at.st_ino, at.st_size)   # as in traps.py: the time alone stands still for some milliseconds
                if self._theirs.get(f, (None,))[0] != at:
                    with open(f) as h:
                        self._theirs[f] = (at, [(p["cid"], p["s"] if "s" in p else "UD".index(p["side"]), float(p.get("n") or 0.0)) for p in (json.load(h).get("positions") or {}).values() if p.get("cid")])
            except (OSError, ValueError):
                continue
            n += sum(x for cid, s, x in self._theirs[f][1] if (cid, s) == k)
        return n

    def open_cost(self):
        return sum(p["n"] * p["price"] for p in self.pos.values())

    def room(self):
        """Dollars of new purchases allowed now."""
        return self.c.max_positions_usd - self.open_cost()

    # ---------------------------------------------------------------- the book
    def own(self, cid):
        """{(0 bid / 1 ask, price in 1/1000)} of the YES book -> our own shares there: resting, on their way in or on their way out."""
        out = collections.Counter()
        if self.cfg.mode != "live":
            return out
        for x in self.sl.get(cid, ()):
            px, o = x.price if x.oid else x.nx, self.broker.orders.get(x.oid)
            if px is not None:
                p = mill(px)
                out[(int(x.sell) ^ x.s, p if x.s == 0 else 1000 - p)] += o.remaining if o is not None else x.size if x.nx is not None else 0.0
        return out

    def outside(self, cid):
        """Best bid and ask of the YES token among the orders of the others; (0, 1) = nobody there."""
        bk = self.feed.book.get(cid)
        if bk is None:
            return None
        own = self.own(cid)
        return (max((p for p, z in bk[0].items() if z - own[(0, p)] > DUST), default=0) / 1000, min((p for p, z in bk[1].items() if z - own[(1, p)] > DUST), default=1000) / 1000)

    def view(self, cid, s):
        """Best bid and ask of one outcome."""
        b, a = self.top.get(cid) or (0.0, 1.0)
        return (b, a) if s == 0 else (round(1 - a, 4), round(1 - b, 4))

    def best_of_token(self, token):
        k = self.tok.get(token)
        return (self.view(*k)[0] or None) if k else None

    def level_of(self, token, sell, price):
        """Paper: the shares that stand at a price of the real book."""
        k = self.tok.get(token)
        bk = self.feed.book.get(k[0]) if k else None
        if bk is None:
            return 0.0
        p = mill(price)
        return bk[int(sell) ^ k[1]].get(p if k[1] == 0 else 1000 - p, 0.0)

    def look(self, cid):
        """Every change of a book: what has to go goes now."""
        t = self.outside(cid)
        if t is None:
            return
        now, was = self.clock(), self.top.get(cid)
        if t != was:
            self.top[cid] = t
            if was is not None:
                if t[0] <= was[0] - 0.01 + EPS:
                    self.bad[(cid, 0)] = now
                if t[1] >= was[1] + 0.01 - EPS:
                    self.bad[(cid, 1)] = now
        self.pull([x for x in self.sl.get(cid, ()) if x.oid and not x.busy and self.must_go(x, now)])
        self.dirty.add(cid)
        self.wake.set()

    def on_trade(self, cid, s, taker, price, size, ms):
        self.stats["trades"] += 1
        m = self.M.get(cid)
        if m is not None and self.cfg.mode == "paper":
            sold, q = (s, price) if taker == "SELL" else (1 - s, round(1 - price, 4))
            self.broker.tape(m["tok"][sold], q, m["tok"][1 - sold], size)

    # ---------------------------------------------------------------- what may rest
    def bid_at(self, cid, s):
        """The price of a new bid for outcome `s`, None = none."""
        b, a = self.view(cid, s)
        q = math.floor(100 * min(b - self.c.behind, (a + b) / 2 - self.c.edge) + EPS) / 100
        return round(q, 2) if self.c.lo - EPS <= q <= self.c.hi + EPS else None

    def quiet(self, cid):
        """Does the market look like one to quote? Two sides, not too far apart."""
        b, a = self.top.get(cid) or (0.0, 1.0)
        return b > 0 and a < 1 and self.c.min_spread - EPS <= a - b <= self.c.max_spread + EPS

    def may_open(self, cid, s, now):
        m = self.M.get(cid)
        if self.why or m is None or cid not in self._chosen or not m["start"] + self.c.first_s <= now <= m["start"] + 3600 * self.c.play_h or not self.quiet(cid):
            return False
        if any(f"{cid}|{z}" in self.pos for z in (0, 1)):
            return False
        return sum(p["ev"] == m["ev"] for p in self.pos.values()) < self.c.max_event_positions

    _chosen = frozenset()

    def must_go(self, x, now):
        """Has an order that rests to be taken off now?"""
        b, a = self.view(x.cid, x.s)
        o = self.broker.orders.get(x.oid)
        if o is None:
            return False                                       # gone already: `step` frees the place
        if now - x.t > self.cfg.live.ttl_s * 0.6:
            return True
        if x.sell:
            p = self.pos.get(f"{x.cid}|{x.s}")
            if p is None or self.why in ("stop", "feed_silent", "feed_late"):
                return True
            w = self.ask_at(x.cid, x.s)
            if w is None:
                return False
            if w > x.price + 0.005:                            # nobody beside us any more, the next one asks more: the price is going up
                return now - x.t >= ALONE_S
            if w < x.price - 0.005:
                x.far_t = x.far_t or now
                return now - x.far_t >= self.c.follow_s
            x.far_t = None
            return p["n"] - o.remaining >= 1.0 and now - x.t > 2.0       # the bid went on filling after its first part was offered
        p = self.pos.get(f"{x.cid}|{x.s}")
        if p is not None and p["n"] < 5 - DUST and o.remaining < o.size - DUST and not self.why and now - p["last"] < self.c.part_s:
            pass                                               # the rest of a purchase that is too small to be sold
        elif not self.may_open(x.cid, x.s, now):
            return True
        mid = (a + b) / 2
        if b - x.price < self.c.behind - EPS or mid - x.price < self.c.edge - EPS:
            return True
        if b - x.price > self.c.behind + self.c.far + EPS and mid - x.price > self.c.edge + self.c.far + EPS:
            x.far_t = x.far_t or now
            return now - x.far_t >= self.c.calm_s
        x.far_t = None
        return False

    def ask_at(self, cid, s):
        """The price of our sale: the best one of the others; in an empty or very wide book half of `max_spread` over the middle."""
        b, a = self.view(cid, s)
        if a - b > self.c.max_spread + EPS:
            a = min(a, (a + b) / 2 + self.c.max_spread / 2)
        q = min(0.99, max(math.ceil(100 * a - EPS) / 100, math.floor(100 * b + EPS) / 100 + 0.01))
        while not self.clean(q):
            q += 0.01
        return round(q, 2)

    def clean(self, q):
        """A price no other bot uses."""
        return not any(abs(q - f) < 5e-4 for f in self.c.foreign)

    # ---------------------------------------------------------------- the loop
    def gate(self, now):
        """Why no bid may rest now, or ""."""
        if self._stop:
            return "stop"
        if self.stopped:
            return "test_stopped"
        if self.sellable is False:
            return "cannot_sell"
        if now - self._kill[0] >= 0.5 or now < self._kill[0]:
            self._kill = (now, os.path.exists(self.cfg.kill_file))
        if self._kill[1]:
            return "kill_file"
        if self.feed.age() > self.c.feed_max_age_s:
            return "feed_silent"
        if self.feed.lag() > 2.0:
            return "feed_late"
        if self.room() < self.c.shares * (0.9 if self.why == "positions_full" else 0.5):
            return "positions_full"
        why, b = self.broker.health()[1], self.broker.balance_usd
        if why in ("broker_fatal", "low_balance", "user_stream_down"):
            return why
        return "low_balance" if self.why == "low_balance" and b is not None and b < self.cfg.live.reserve_usd + 0.25 * self.c.max_positions_usd else ""

    def step(self):
        now, why = self.clock(), self.why
        self.why = self.gate(now)
        if self.why != why:
            self.journal.log("pair_gate", why=self.why, before=why)
            self.dirty |= set(self.sl)
        gone, sales, bids = [], [], []
        for cid in list(self.dirty):
            for x in self.sl.get(cid, ()):
                if x.busy:
                    continue
                if x.oid and not self.broker.is_resting(x.oid):        # filled, expired, or taken off by the exchange
                    x.oid = x.price = x.far_t = None
                if x.oid:
                    if self.must_go(x, now):
                        gone.append(x)
                elif now >= x.retry_at:
                    if x.sell:
                        if self.may_sell(x, now):
                            sales.append(x)
                    elif now - self.bad.get((cid, x.s), -1e18) >= self.c.settle_s and self.may_open(cid, x.s, now) and self.bid_at(cid, x.s) is not None:
                        bids.append(x)
        self.dirty.clear()
        self.pull(gone)
        if self.broker.hot() or not self.broker.health()[0]:
            return
        rank = {c: i for i, c in enumerate(self.order)}
        for x in sales + sorted(bids, key=lambda x: rank.get(x.cid, 1 << 20)):
            if len(self._bg) > 40:
                break
            x.busy = True
            self.spawn(self._place(x))

    def may_sell(self, x, now):
        p = self.pos.get(f"{x.cid}|{x.s}")
        return p is not None and p["n"] >= 5 - EPS and now - p["last"] >= self.c.sale_s and self.why not in ("stop", "feed_silent", "feed_late") and self.top.get(x.cid) is not None

    def spawn(self, coro):
        t = asyncio.get_running_loop().create_task(coro)
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)

    async def _place(self, x):
        now, oid = self.clock(), None
        try:
            async with self._sem:
                if self.cfg.mode == "live":
                    t = max(time.monotonic(), self._free_at)
                    self._free_at = t + self.c.gap_s
                    await asyncio.sleep(max(0.0, t - time.monotonic()))
                now = self.clock()                             # the book did not wait for its turn
                if x.sell:
                    p = self.pos.get(f"{x.cid}|{x.s}")
                    x.nx, x.size = (self.ask_at(x.cid, x.s), math.floor(100 * p["n"] + EPS) / 100) if p is not None and self.may_sell(x, now) else (None, 0.0)
                else:
                    ok = self.may_open(x.cid, x.s, now) and now - self.bad.get((x.cid, x.s), -1e18) >= self.c.settle_s
                    x.nx, x.size = self.bid_at(x.cid, x.s) if ok else None, self.c.shares
                    if x.nx is not None and not self.clean(x.nx):
                        x.nx = None
                if x.nx is not None:
                    self.broker.note_market(x.tok, x.cid)
                    key, sd = self.key(x.cid), "UD"[x.s]
                    oid = await (self.broker.place_ask(x.tok, key, sd, x.nx, x.size) if x.sell else self.broker.place_bid(x.tok, key, sd, x.nx, x.size))
        except Exception as e:  # noqa: BLE001
            self.journal.log("trap_error", where="place", error=repr(e)[:200])
        asked, x.nx, x.busy = x.nx, None, False
        if oid:
            x.oid, x.price, x.t, x.far_t, x.no = oid, asked, self.clock(), None, 0
            self.stats["sales" if x.sell else "placed"] += 1
        elif asked is not None:                                # refused
            x.no += 1
            x.retry_at = self.clock() + (min(20.0, 1.5 * x.no) if x.sell else min(300.0, 5.0 * 2 ** min(x.no, 6)))
        else:
            x.retry_at = self.clock() + 0.5
        self.dirty.add(x.cid)
        self.wake.set()

    def pull(self, xs):
        if not xs:
            return
        now = self.clock()
        for x in xs:
            x.busy, x.pt = True, now
        for sell in (False, True):
            g = [x for x in xs if x.sell == sell]
            if g:
                self.spawn(self._pull(g, sell))

    async def _pull(self, xs, sell):
        """A sale that was gone before we took it off is asked for by its number at once, a bid is looked for in the wallet (TrapBroker.look_late)."""
        ids = {x.oid: x for x in xs}
        try:
            await self.broker.cancel(list(ids), count=sell)
        except Exception as e:  # noqa: BLE001  (journalled by the broker; the orders are still believed resting)
            self.stats["cancel_error"] += 1
            log.warning("cancel: %s", str(e)[:200])
            await asyncio.sleep(1.0)
        for oid, x in ids.items():
            if oid in self.broker.late:
                self._waits[oid] = x
            else:
                self._free(oid, x, True)
        self.wake.set()

    def _free(self, oid, x, pulled=False):
        if x.oid != oid:
            return
        x.busy = False
        if not self.broker.is_resting(oid):
            if pulled and x.pt is not None:
                self.pulls.append(max(0.0, self.clock() - x.pt))
            x.oid = x.price = x.far_t = None
        self.dirty.add(x.cid)

    async def late_loop(self):
        while not self._stop:
            try:
                for oid in await self.broker.look_late():
                    x = self._waits.pop(oid, None)
                    if x is not None:
                        self._free(oid, x)
                        self.wake.set()
            except Exception as e:  # noqa: BLE001
                self.journal.log("trap_error", where="late_loop", error=repr(e)[:300])
                await asyncio.sleep(1.0)
            await asyncio.sleep(0.2)

    # ---------------------------------------------------------------- fills
    def key(self, cid):
        return self.M[cid]["slug"] if cid in self.M else cid

    def on_fill(self, f):
        """Called by the broker once for every fill of ours, bids and sales."""
        k, now = self.tok.get(f["token"]), self.clock()
        if k is None:
            self.journal.log("trap_error", where="fill", error=f"unknown token {f['token'][:12]}")
            return
        cid, s = k
        pid, m, (b, a) = f"{cid}|{s}", self.M.get(cid), self.view(cid, s)
        x = next((x for x in self.sl.get(cid, ()) if x.oid == f["order_id"]), None)
        late = round(1000 * (now - x.pt)) if x is not None and x.busy and x.pt else None
        sale = f["order_id"] in self.broker.sells
        self.journal.log("pair_fill", mode=self.cfg.mode, key=f["key"], side="UD"[s], what="sale" if sale else "bid", price=f["price"], size=f["size"], order_id=f["order_id"], best=b, ask=a,
                         stood_s=round(now - x.t, 2) if x is not None and x.oid else None, pull_ms=late)
        p = self.pos.get(pid)
        if sale:
            if p is not None:
                self.sold(p, f["size"], f["price"], 0.0, "sale")
        else:
            if p is None:
                m = m or {"slug": f["key"], "ev": f["key"], "title": f["key"], "names": ["Up", "Down"], "end": now + 86400, "tok": ["", ""], "fee": 0.0, "fam": "", "typ": "", "start": now}
                p = self.pos[pid] = {"cid": cid, "s": s, "tok": f["token"], "slug": m["slug"], "ev": m["ev"], "title": m["title"], "name": m["names"][s], "end": m["end"], "n": 0.0, "price": 0.0,
                                     "t": round(now, 2), "last": now, "bought": 0.0, "paid": 0.0, "got": 0.0, "fee": m["fee"], "fam": m["fam"], "typ": m["typ"], "best": b, "ask": a, "busy": False, "next": 0.0, "no": 0}
                self.bets += 1
            p["price"] = round((p["n"] * p["price"] + f["size"] * f["price"]) / (p["n"] + f["size"]), 6)
            p["n"], p["bought"], p["paid"], p["last"] = round(p["n"] + f["size"], 6), round(p["bought"] + f["size"], 6), round(p["paid"] + f["size"] * f["price"], 6), now
        self.save()
        self.dirty.add(cid)
        self.pull([y for y in self.sl.get(cid, ()) if y.oid and not y.busy and self.must_go(y, now)])      # the bid for the other outcome
        self.wake.set()

    def on_unfill(self, f):
        """A trade that failed on chain after it was counted."""
        for pid, p in list(self.pos.items()):
            if p["slug"] == f["key"] and "UD"[p["s"]] == f["side"]:
                if f["order_id"] in self.broker.sells:
                    p["n"], p["got"] = round(p["n"] + f["size"], 6), round(p["got"] - f["size"] * f["price"], 6)
                else:
                    p["n"], p["bought"], p["paid"] = (round(p[a] - b, 6) for a, b in (("n", f["size"]), ("bought", f["size"]), ("paid", f["size"] * f["price"])))
                    if p["n"] <= DUST and p["got"] == 0:
                        del self.pos[pid]
                self.save()
                return

    def sold(self, p, n, price, fee, how):
        p["n"], p["got"] = round(p["n"] - n, 6), round(p["got"] + n * price - fee, 6)
        if p["n"] <= DUST:
            self.close(p, how)
        self.save()

    def close(self, p, how):
        self.pos.pop(f"{p['cid']}|{p['s']}", None)
        pnl, day, now = p["got"] - p["paid"], self._day(), self.clock()
        self.realized += pnl
        self.lost += pnl < 0
        self.by_day[day] = round(self.by_day.get(day, 0.0) + pnl, 6)
        self.trips.append((now, pnl))
        self.journal.log("settle", mode=self.cfg.mode, key=p["slug"], winner=p["name"], side="UD"[p["s"]], shares=p["bought"], cost=round(p["paid"], 4), got=round(p["got"], 4), pnl=round(pnl, 4), how=how, held_s=round(now - p["t"], 1),
                         fam=p["fam"], typ=p["typ"], best=p["best"], ask=p["ask"], total=round(self.realized, 4), day=self.by_day[day])
        if not self.stopped and self.realized <= -self.c.test_stop + 1e-9:
            self.stopped = f"тест «Пар» потерял {-self.realized:.2f}$ (предел {self.c.test_stop:g}$)"
            self.journal.log("kill", mode=self.cfg.mode, reason=self.stopped)
        self.save()

    # ---------------------------------------------------------------- what a waiting sale cannot do
    async def tend(self, p):
        """A purchase smaller than the exchange's minimum lot cannot be offered: when the rest of its order did not come it goes to the best bid. A sale that is refused again and again: are the
        shares there at all?"""
        now, b = self.clock(), self.view(p["cid"], p["s"])[0]
        x = next((x for x in self.sl.get(p["cid"], ()) if x.s == p["s"] and x.sell), None)
        if x is not None and x.no >= 10 and now - p["last"] > 120:
            x.no = 0
            n = await self.broker.shares_of(p["tok"])
            if n is not None and n - self.shares_of_others(p["tok"]) < p["n"] - 0.01:
                self.sold(p, round(p["n"] - max(0.0, n - self.shares_of_others(p["tok"])), 6), b, 0.0, "recount")
            return
        if p["n"] >= 5 - EPS or now - p["last"] < self.c.part_s or now < p["next"] or self.why in ("stop", "feed_silent", "feed_late") or not b:
            return
        if any(y.s == p["s"] and not y.sell and (y.oid or y.busy) for y in self.sl.get(p["cid"], ())):
            return                                             # the rest of its bid is still there: `step` takes it off first
        if p["n"] < 1 or b * int(p["n"]) < 1.0:                # the exchange takes no market order under a dollar: held to the end
            return
        p["next"] = now + 30
        r = await self.broker.fak_sell(p["tok"], p["slug"], "UD"[p["s"]], max(0.01, math.floor(100 * b - 1 + EPS) / 100), p["n"])
        if r:
            self.sold(p, r["size"], r["price"], p["fee"] * r["price"] * (1 - r["price"]) * r["size"], "bids")

    async def position_loop(self):
        while not self._stop:
            for p in list(self.pos.values()):
                if p.get("busy"):
                    continue
                p["busy"] = True
                try:
                    await self.tend(p)
                except Exception as e:  # noqa: BLE001
                    self.stats["sale_error"] += 1
                    self.journal.log("trap_error", where="sale", key=p["slug"], error=repr(e)[:200])
                    p["next"] = self.clock() + 300
                finally:
                    p["busy"] = False
            await self.nap(1.0)

    def resolved(self, m):
        try:
            pr = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
        except ValueError:
            return None
        return pr if m.get("closed") and len(pr) == 2 and abs(sum(pr) - 1) < 1e-6 and (str(m.get("umaResolutionStatus") or "").lower() == "resolved" or max(pr) > 0.999) else None

    async def result_loop(self):
        while not self._stop:
            now = self.clock()
            for k in [k for k, (_, until) in self.over.items() if now > until]:
                del self.over[k]
            for p in [p for p in self.pos.values() if now - p["last"] > 600]:
                try:
                    r = await asyncio.to_thread(self._get, GAMMA + "/markets", {"condition_ids": p["cid"], "closed": "true"})
                    ms = r if isinstance(r, list) else r.get("data") or r.get("markets") or []
                    pay = self.resolved(ms[0]) if ms else None
                except Exception as e:  # noqa: BLE001
                    log.warning("result of %s: %s", p["slug"], str(e)[:120])
                    continue
                pid = f"{p['cid']}|{p['s']}"
                if pay is not None and pid in self.pos:
                    x = next((x for x in self.sl.get(p["cid"], ()) if x.s == p["s"] and x.sell and x.oid and not x.busy), None)
                    if x is not None:
                        self.pull([x])
                        await asyncio.sleep(1.0)
                    if pid in self.pos:
                        self.over[pid] = [p["n"], now + 6 * 3600]      # they lie in the wallet until the exchange pays them out: not a purchase of another bot
                        self.sold(p, p["n"], pay[p["s"]], 0.0, "result")
            await self.nap(120)

    # ---------------------------------------------------------------- the list
    def score(self, m, now):
        """How much is traded an hour, in small and middle markets the same dollar counts more."""
        h = max(0.25, (now - m["start"]) / 3600 + 0.25)
        return math.sqrt(m["vol"] / h) * self.c.weights.get(m["typ"], 1.0)

    def fit(self, m, now):
        c = self.c
        if m["fam"] in c.skip_sports or m["typ"] in c.skip_types or m.get("hold", 0.0) < 1.0 or m["min"] > 5 + EPS or m["tick"] > 0.01 + EPS:
            return False
        if not c.min_volume <= m["vol"] <= c.max_volume or not m["start"] + c.first_s - 30 <= now <= m["start"] + 3600 * c.play_h:
            return False
        b, a = self.top.get(m["cid"]) or (m["bid"], m["ask"])
        return c.lo - 0.02 <= (a + b) / 2 <= c.hi + 0.02 and a - b <= 2 * c.max_spread

    def choose(self, now):
        """The markets to quote: the busiest that fit, at most `max_event` of one game; who is in stays in against a slightly better one."""
        n, out = collections.Counter(), []
        for m in sorted((m for m in self.M.values() if self.fit(m, now)), key=lambda m: -self.score(m, now) * (1.3 if m["cid"] in self._chosen else 1.0)):
            if n[m["ev"]] < self.c.max_event and len(out) < self.c.max_markets:
                n[m["ev"]] += 1
                out.append(m["cid"])
        self.order, self._chosen = out, frozenset(out)
        keep = self._chosen | {p["cid"] for p in self.pos.values()} | {c for c, xs in self.sl.items() if any(x.oid or x.busy for x in xs)}
        for cid in [c for c in self.sl if c not in keep]:
            del self.sl[cid]
            self.top.pop(cid, None)
        for cid in keep:
            if cid not in self.sl and cid in self.M:
                self.sl[cid] = [Slot(cid, s, sell, self.M[cid]["tok"][s]) for s in (0, 1) for sell in (False, True)]
        self.dirty |= set(self.sl)
        self.feed.want({c: tuple(self.M[c]["tok"]) for c in self.sl if c in self.M})
        self.wake.set()

    async def universe_loop(self):
        while not self._stop:
            try:
                now = self.clock()
                U = await asyncio.to_thread(T.fetch_ingame, self._get, now, self.c.play_h + 0.1, self.c.max_volume, self.c.tags)
                keep = {p["cid"] for p in self.pos.values()} | set(self.sl)
                self.M = {**{c: m for c, m in self.M.items() if c in keep}, **{m["cid"]: m for m in U}}
                self.tok.update({t: (m["cid"], s) for m in U for s, t in enumerate(m["tok"])})
                if self.sellable is None and U:
                    self.sellable = await self.broker.can_sell(U[0]["tok"][0])
                    if not self.sellable:
                        self.journal.log("mm_live_error", mode=self.cfg.mode, where="allowance", error="the exchange may not move the shares of this wallet: no bid is placed")
                self.choose(now)
                self.save()
                fits = [m for m in self.M.values() if self.fit(m, now)]
                self.journal.log("pair_rank", markets=len(U), fit=len(fits), chosen=len(self.order), games=len({m["ev"] for m in fits}), sports=dict(collections.Counter(m["fam"] for m in fits)),
                                 top=[self.key(c)[:60] for c in self.order[:6]])
            except Exception as e:  # noqa: BLE001
                self.stats["universe_error"] += 1
                self.journal.log("feed_error", feed="universe", error=repr(e)[:200])
            await self.nap(self.c.universe_every_s)

    def log_status(self):
        now, v = self.clock(), sorted(self.pulls)
        self.pulls.clear()
        hour = [x for t, x in self.trips if now - t < 3600]
        marks = sum(p["n"] * (self.view(p["cid"], p["s"])[0] or 0.0) + p["got"] - p["paid"] for p in self.pos.values())
        self.journal.log("status", resting=len(self.broker.orders), resting_usd=round(self.broker.open_usd(), 2), chosen=len(self.order), why=self.why, positions=len(self.pos), open_worst=round(self.open_cost(), 2),
                         marks=round(marks, 2), total=round(self.realized, 4), bets=self.bets, lost=self.lost, room=round(self.room(), 2), hour=[len(hour), round(sum(hour), 2)], stats=dict(self.stats),
                         broker=dict(self.broker.stats), latency=self.broker.latency_report(), feed=dict(self.feed.stats), feed_age=round(self.feed.age(), 1), lag=round(self.feed.lag(), 3),
                         pull_ms=[round(1000 * v[min(len(v) - 1, int(len(v) * q))], 1) for q in (0.5, 0.95, 1.0)] if v else None)

    async def nap(self, s):
        t = time.monotonic() + s
        while not self._stop and time.monotonic() < t:
            await asyncio.sleep(min(1.0, max(0.01, t - time.monotonic())))

    async def run(self):
        if self.stopped and not self.pos:
            self.journal.log("trap_refused", reason=self.stopped)
            log.warning("the test is over: %s", self.stopped)
            return
        self.broker.need_usd, self.broker.holding = 0.25 * self.c.max_positions_usd, bool(self.pos)
        await self.broker.start()
        await self.broker.clear_leftovers(self.left)
        self.journal.log("start", mode=self.cfg.mode, shares=self.c.shares, max_markets=self.c.max_markets, behind=self.c.behind, edge=self.c.edge, max_positions_usd=self.c.max_positions_usd,
                         test_stop=self.c.test_stop, open=len(self.pos), total=round(self.realized, 4))
        loops = [self.feed.run(), self.universe_loop(), self.position_loop(), self.result_loop(), self.late_loop()]
        tasks, scan, status = [asyncio.create_task(x) for x in loops], 0.0, time.monotonic()
        try:
            while not self._stop:
                for x in tasks:
                    if x.done() and not self._stop:
                        raise RuntimeError(f"a loop ended: {x.exception()!r}" if not x.cancelled() else "a loop was cancelled")
                try:
                    await asyncio.wait_for(self.wake.wait(), 0.25)
                except asyncio.TimeoutError:
                    pass
                self.wake.clear()
                t = time.monotonic()
                if t - scan >= 0.5:                            # what waits for the clock, not for the book
                    scan = t
                    self.dirty |= set(self.sl)
                    self.broker.gc()
                try:
                    self.step()
                except Exception as e:  # noqa: BLE001
                    self.stats["step_error"] += 1
                    if self.stats["step_error"] <= 5:
                        self.journal.log("trap_error", where="step", error=repr(e)[:300])
                    await asyncio.sleep(1.0)
                if t - status >= 600:
                    status = t
                    self.log_status()
                await asyncio.sleep(0.02)
        finally:
            self._stop = self.feed.stop = self.broker._stopping = True
            await asyncio.gather(*self._bg, return_exceptions=True)
            try:
                await self.broker.stop()
            finally:
                for x in tasks:
                    x.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            self.save()
            self.log_status()
            self.journal.log("stopped", mode=self.cfg.mode, open=len(self.pos), total=round(self.realized, 4))
