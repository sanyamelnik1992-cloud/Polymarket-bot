"""Bids of 5 and 10 cents in games that are being played ("Ловушки: в игре", reports/177; `what = "play"`). Paper mode on real books, and the same code with real orders.

The rule (written down on 25 Dec 2026 after the games of 8 - 14 Dec, then passed on two weeks nobody had looked at: 10 - 16 Nov and 13 - 19 Oct):
  1. every market of a match from its official start (the exchange empties the books at that moment) for `after_h` hours: on each side $2 at 10 cents while the best bid of
     the side is 30 cents or more, and $2 at 5 cents while it is 20 cents or more; pulled at once when it falls under that;
  2. somebody sells more than the book holds, a bid is filled: the other bids of that market are pulled, what was bought is offered at the best bid that stood before the fall;
  3. what nobody buys back is held to the payout (after 72 hours: the best bid). One position a market, `max_event_positions` a match.
The places go to the markets that brought most dollars an hour in the study (pmbot/traps_play.py). "Ловушки: спорт" (reports/175) is the other half: it stands before the games and is gone ten minutes before the start.

Everything about money, orders and restarts is the machinery of "Ловушки" (pmbot/bot/traps.py): one balance stands behind all the bids, every order is cancelled by its id,
the bids expire by themselves, the test stops for good at `test_stop`. This bot has its own state file, journal and limits."""
import asyncio
import collections
import math
from dataclasses import dataclass, field, fields

from .. import traps as T
from .. import traps_play as G
from .maker_live import MakerLiveCfg
from .traps import DUST, FRESH, PART_S, SETTLE_S, Config, PaperTraps, Side, TrapBroker, Traps, log

RANK_S = 5.0               # the places are given out again so often
AHEAD_S = 120.0            # the book of a market is read from so long before the start
KEEP = 60                  # changes of the best prices kept for each market
LIVE_BIDS = 60             # paper: every bid also gets the place it would have in a live list with at most so many bids of one match


@dataclass
class PlayCfg:
    """[traps] of config/traps_play*.toml. The names shared with TrapCfg mean the same."""
    rungs: list = field(default_factory=lambda: [[0.10, 3.0], [0.05, 4.0]])      # [price of the bid, it rests while the best bid of the side is at least so many times higher]
    usd: float = 2.0                 # dollars a bid
    start_s: float = 1.0             # the first bids so long after the official start
    after_h: float = 3.0
    hi: float = 0.98                 # best bid of the side at most
    look_s: float = 2.0              # offered at the highest best bid of so many seconds before the purchase
    min_yield: float = 0.0           # markets the table of pmbot/traps_play.py gives less get no bid
    max_bids: int = 1000
    max_event: int = 60              # bids of one match at the same time
    max_event_positions: int = 3
    hold_h: float = 72.0
    max_positions_usd: float = 40.0
    test_since: str = "2026-12-25"   # a new date = a new test: a human decision
    test_stop: float = 15.0
    test_limit: float = 40.0
    feed_max_age_s: float = 20.0
    universe_every_s: float = 300.0
    ramp_from: int = 100000
    ramp_per_min: float = 0.0
    parallel: int = 2                # paper: orders on their way at the same time
    orders_file: bool = False        # live: placed and cancelled bids go into files of their own, not into the journal
    what: str = "play"
    shares: float = 0.0              # not used here (the base class asks for it)


# what a live config may ask for at most. Every number is a human decision (CLAUDE.md: no [risk] limit is raised without the owner's word)
CAPS = {"usd": 2.0, "max_bids": 1000, "max_event": 60, "max_event_positions": 3, "max_positions_usd": 40.0, "test_stop": 15.0, "test_limit": 40.0}


def shares_of(usd, price):
    """Whole shares for `usd`, never under the exchange's minimum of 5."""
    return float(max(5, math.floor(usd / price + 1e-9)))


def load_config(path, live_flag=False):
    """The config, or ValueError. A live config needs --live, a paper one refuses it; the limits of a live one are capped (CAPS)."""
    import tomllib
    with open(path, "rb") as f:
        d = tomllib.load(f)
    if set(d) - {"journal_dir", "traps", "live", "risk", "execution"}:
        raise ValueError(f"unknown keys {sorted(set(d) - {'journal_dir', 'traps', 'live', 'risk', 'execution'})}")
    out = []
    for name, cls in (("traps", PlayCfg), ("live", MakerLiveCfg)):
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
                raise ValueError(f"traps.{k} = {getattr(c, k)} is outside 0 .. {cap}")
    if not c.rungs or any(len(r) != 2 or not 0.01 <= r[0] <= 0.10 or abs(r[0] * 100 - round(r[0] * 100)) > 1e-6 or r[1] < 3 or r[0] * r[1] >= 0.9 for r in c.rungs) or len({r[0] for r in c.rungs}) != len(c.rungs):
        raise ValueError("traps.rungs: [price 0.01 - 0.10 in whole cents, at least 3 times lower than the best bid], every price once")
    if c.what != "play" or not 1 <= c.parallel <= 40 or not 0 < c.after_h <= 6 or c.start_s < 0 or c.look_s <= 0 or not 0.5 <= c.hi < 1 or c.hold_h <= 0 or not c.max_bids or not c.max_event or c.usd <= 0:
        raise ValueError("traps: what = play, parallel 1 - 40, after_h 0 - 6, hi 0.5 - 1, usd, look_s, hold_h, max_bids and max_event above 0")
    if lc.max_shares != max(shares_of(c.usd, r[0]) for r in c.rungs) or lc.ttl_s < 600 or lc.ttl_s > 7200 or (mode == "live" and lc.reserve_usd < 100):
        raise ValueError("live: max_shares = the shares of the cheapest bid, ttl_s 600 - 7200, reserve_usd >= 100")
    return Config(c, lc, mode, d["journal_dir"], risk["state_file"], risk["kill_file"])


class PlayBroker(TrapBroker):
    PRICE_LO, PRICE_HI = 0.01, 0.10
    MAX_PER_TOKEN = 4


class PlayTraps(Traps):
    """Keys of a bid: (condition id, 0 / 1, number of the rung)."""
    NAME, RESULT_S = "«Ловушек в игре»", 120.0

    def __init__(self, cfg, journal, broker=None, table=None, **kw):
        c = cfg.traps
        broker = broker or (PlayBroker if cfg.mode == "live" else PaperTraps)(cfg.live, max_bids=c.max_bids, need_usd=c.max_positions_usd, journal=journal)
        self.table = table or G.load_yield()
        self.size = [shares_of(c.usd, p) for p, _ in c.rungs]
        self.hist, self.since = {}, {}         # condition id -> last changes of (time, best bid, best ask); key of a bid -> since when the best bid is high enough for it
        super().__init__(cfg, journal, broker=broker, **kw)

    # ---------------------------------------------------------------- the book
    def on_best(self, cid, b, a):
        now = self.clock()
        self.hist.setdefault(cid, collections.deque(maxlen=KEEP)).append((now, b, a))
        for s, v in ((0, b), (1, 1 - a)):
            for r, (p, k) in enumerate(self.c.rungs):
                key = (cid, s, r)
                if v < k * p - 1e-9:
                    self.since.pop(key, None)
                    x = self.sides.get(key)
                    if x is not None:
                        self.dirty.add(key)
                        if x.oid and not x.busy:
                            self.wake.set()
                else:
                    self.since.setdefault(key, now)

    def on_trade(self, cid, s, taker, price, size, ms):
        self.stats["trades"] += 1
        m = self.M.get(cid)
        if m is None:
            return
        sold, q = (s, price) if taker == "SELL" else (1 - s, round(1 - price, 4))
        for r in range(len(self.c.rungs)):
            x = self.sides.get((cid, sold, r))
            if x is not None and x.oid and q < x.price - 5e-4:
                self.stats["through"] += 1
                self.journal.log("trap_through", slug=m["slug"], side=sold, ours=x.price, trade=q, size=size, best=self.best(cid, sold), stood_s=round(self.clock() - x.t, 1), late_ms=round(self.clock() * 1000 - ms) if ms else None)
        if self.cfg.mode == "paper":
            self.broker.tape(m["tok"][sold], q, m["tok"][1 - sold], size)

    # ---------------------------------------------------------------- which bids
    def rule(self):
        return {"rungs": self.c.rungs, "usd": self.c.usd, "after_h": self.c.after_h}

    def playing(self, m, now, ahead=0.0):
        """Is the match on? A market that left the exchange's list (closed) or is known only from an old position is not."""
        t = m.get("start")
        return t is not None and not m.get("gone") and t + self.c.start_s - ahead <= now < t + self.c.after_h * 3600

    def rank(self):
        """The bids that may rest now, the best markets first. A bid that stands keeps its place against a slightly better one."""
        now, cands, self.score = self.clock(), [], {}
        held, crowded = {p["cid"] for p in self.pos.values()}, collections.Counter(p["ev"] for p in self.pos.values())
        for cid, m in self.M.items():
            if not self.playing(m, now) or cid in held or crowded[m["ev"]] >= self.c.max_event_positions or m["min"] > 5:
                continue
            sc = G.score(self.table, m, now)
            if sc < self.c.min_yield:
                continue
            for s in (0, 1):
                for r in range(len(self.c.rungs)):
                    k = (cid, s, r)
                    rests = k in self.sides and self.sides[k].oid
                    if rests or k in self.since:
                        self.score[k] = sc
                        cands.append((sc * (1.25 if rests else 1.0), m["ev"], k))
        self.order = T.choose(cands, self.c.max_bids, self.c.max_event)
        self.place = {k: i for i, k in enumerate(self.order if self.c.max_event <= LIVE_BIDS else T.choose(cands, len(cands), LIVE_BIDS))}
        self.expect = sum(self.score[k] for k in self.order)
        for k in self.order:
            if k not in self.sides:
                self.sides[k] = Side(k[0], k[1], self.M[k[0]]["tok"][k[1]])
        self.idx = {k: i for i, k in enumerate(self.order)}
        self.todo = {k for k in self.order if not self.sides[k].oid and not self.sides[k].busy}
        self.dirty |= set(self.sides)                          # what lost its place is pulled and forgotten
        self.follow()
        self.wake.set()
        return len(cands)

    def follow(self):
        now = self.clock()
        ids = {cid for cid, m in self.M.items() if self.playing(m, now, AHEAD_S)} | {p["cid"] for p in self.pos.values()}
        for cid in [c for c in self.hist if c not in ids]:
            del self.hist[cid]
        for k in [k for k in self.since if k[0] not in ids]:
            del self.since[k]
        self.feed.want({cid: tuple(self.M[cid]["tok"]) for cid in ids if cid in self.M})

    def want(self, k, now):
        x, m, (p, mult) = self.sides[k], self.M.get(k[0]), self.c.rungs[k[2]]
        if k not in self._chosen or self.why or m is None or not self.playing(m, now):
            return None
        for q in self.pos.values():
            if q["cid"] == x.cid:                              # bought: the other bids go. A purchase under the minimum lot waits for the rest of its order
                return x.price if q["s"] == x.s and x.oid and q["n"] < 5 - DUST and now - q["t"] < PART_S else None
        if x.oid and self.broker.orders[x.oid].remaining < self.size[k[2]] - DUST:
            return None                                        # a part of it is sold already
        b = self.best(k[0], k[1])
        if b is None or not mult * p - 1e-9 <= b <= self.c.hi + 1e-9:
            return None
        return p if x.oid or now - self.since.get(k, now) >= SETTLE_S else None

    def gate(self, now):
        return super().gate(now) or ("positions_full" if self.room() < self.c.usd else "")

    async def _place(self, k, price):
        x, oid = self.sides[k], None
        try:
            async with self._sem:
                self.broker.note_market(x.tok, k[0])
                oid = await self.broker.place_bid(x.tok, self.key(k[0]), "UD"[k[1]], price, self.size[k[2]])
        except Exception as e:  # noqa: BLE001
            self.journal.log("trap_error", where="place", error=repr(e)[:200])
        x.busy = False
        if oid:
            x.oid, x.price, x.t, x.no = oid, price, self.clock(), 0
            self.stats["placed"] += 1
        else:                                                  # refused: 20 s, 40 s ... 10 minutes
            x.retry_at, x.no = self.clock() + min(600.0, 20.0 * 2 ** min(x.no, 5)), x.no + 1
            self.todo.add(k)
        self.dirty.add(k)
        self.wake.set()

    # ---------------------------------------------------------------- fills
    def on_fill(self, f):
        """Called by the broker once for every fill of ours, bids and asks."""
        if f["order_id"] in self.broker.sells:
            return super().on_fill(f)
        k = self.tok.get(f["token"])
        if k is None:
            self.journal.log("trap_error", where="fill", error=f"unknown token {f['token'][:12]}")
            return
        cid, s = k
        m, now, pid = self.M.get(cid), self.clock(), f"{cid}|{s}"
        p = self.pos.get(pid)
        first = p is None
        if first:
            m = m or {"slug": f["key"], "ev": G.game_of(f["key"]), "title": f["key"], "names": ["Yes", "No"], "fee": 0.05, "end": now + 86400, "tok": ["", ""], "fam": "other", "start": now, "what": ""}
            r = min(range(len(self.c.rungs)), key=lambda i: abs(self.c.rungs[i][0] - f["price"]))
            before = max(G.highest(self.hist.get(cid) or (), s, now - self.c.look_s), self.c.rungs[r][0] * self.c.rungs[r][1])
            p = self.pos[pid] = {"cid": cid, "s": s, "tok": f["token"], "other": m["tok"][1 - s], "slug": m["slug"], "ev": m["ev"], "title": m["title"], "name": m["names"][s], "fee": m["fee"],
                                 "end": m["end"], "n": 0.0, "price": f["price"], "t": round(now, 1), "target": min(0.99, math.floor(before * 100 + 1e-6) / 100), "best": self.best(cid, s),
                                 "score": round(self.score.get((cid, s, r), 0.0), 3), "rank": self.place.get((cid, s, r)), "fam": m["fam"], "what": m["what"], "play_min": round((now - m["start"]) / 60, 1),
                                 "bought": 0.0, "paid": 0.0, "got": 0.0, "ask": None, "busy": False, **FRESH}
            self.bets += 1
        p["price"] = round((p["n"] * p["price"] + f["size"] * f["price"]) / (p["n"] + f["size"]), 6)
        p["n"], p["bought"], p["paid"] = round(p["n"] + f["size"], 6), round(p["bought"] + f["size"], 6), round(p["paid"] + f["size"] * f["price"], 6)
        self.save()
        self.journal.log("fill", mode=self.cfg.mode, key=p["slug"], side="UD"[s], price=f["price"], size=f["size"], order_id=f["order_id"], n=p["n"], target=p["target"], best=p["best"], score=p["score"],
                         rank=p["rank"], fam=p["fam"], what=p["what"], play_min=p["play_min"], first=first)
        if first and self.cfg.mode == "live":
            self.journal.log("probe", mode="live", text=f"сработала ловушка в игре: {p['n']:g} шт «{p['name']}» по {p['price']:.2f}, продаём по {p['target']:.2f} · {p['title'][:90]}")
        self.dirty |= {k for k in self.sides if k[0] == cid}
        self.wake.set()

    # ---------------------------------------------------------------- the lists
    async def universe_loop(self):
        read = saved = 0.0
        while not self._stop:
            now = self.clock()
            try:
                if now - read >= self.c.universe_every_s:
                    U = await asyncio.to_thread(G.fetch_games, self._get, now, self.c.universe_every_s * 2 + AHEAD_S, self.c.after_h * 3600)
                    read, held = now, {p["cid"] for p in self.pos.values()}
                    new = {m["cid"]: m for m in U}             # a market that is over stays known for a while: a fill may be told late
                    self.M = {**{c: {**m, "gone": True} for c, m in self.M.items() if c not in new and (c in held or now < m.get("start", 0) + self.c.after_h * 3600 + 7200)}, **new}
                    self.tok = {t: (m["cid"], s) for m in self.M.values() for s, t in enumerate(m["tok"])}
                    if self.sellable is None and U:
                        self.sellable = await self.broker.can_sell(U[0]["tok"][0])
                        if not self.sellable:
                            self.journal.log("mm_live_error", mode=self.cfg.mode, where="allowance", error="the exchange may not move the shares of this wallet: no bid is placed")
                    n = self.rank()
                    self.journal.log("trap_rank", markets=len(U), playing=sum(self.playing(m, now) for m in U), sides=n, chosen=len(self.order), expect=round(self.expect, 1),
                                     sports=dict(collections.Counter(self.M[k[0]]["sport"] for k in self.order)))
                else:
                    self.rank()
                if now - saved >= 60:
                    saved = now
                    self.save()
            except Exception as e:  # noqa: BLE001
                self.stats["universe_error"] += 1
                self.journal.log("feed_error", feed="universe", error=repr(e)[:200])
                read = max(read, now - self.c.universe_every_s + 60)       # the list again in a minute; the places meanwhile as they are
            await self.nap(RANK_S)


__all__ = ["CAPS", "PlayBroker", "PlayCfg", "PlayTraps", "load_config", "log", "shares_of"]
