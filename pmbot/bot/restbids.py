"""Resting bids on nearly decided daily markets ("Заявки заранее", reports/168). REAL MONEY test at the exchange minimum, and its paper mode.

Markets: "<coin> above K on <date>" and "<coin> price on <date>" (range buckets), decided by the Binance 1-minute candle that closes at 12:00 New
York time. From 8 h to 2 min before that moment every market has an honest chance from four years of Binance minutes (config/restbids_table.npz).
On the side that is nearly decided a post-only bid of 5 shares waits UNDER that chance:
  rung 0: chance 98.5 - 99.8 %, bid = chance - 3 c;   rung 1: chance 97 - 99.95 %, bid = chance - 8 c   (0.01 grid).
Somebody sells through a thin book, the bid is filled, the position is held to the end. No taker orders, no sales.

What the public trades say (24-25 Dec research, fills only where a real maker was filled at least one tick below our price, Binance 5 s old):
  rung 0: 1 Jun - 31 Oct 1.6 bets a day, 4 lost, +2.3 c a share; 1 Nov - 24 Dec 2.2 a day, 1 lost, +3.4 c;
  rung 1: 0.6 / 0.7 bets a day, 0 lost, +9.6 / +10.0 c; on the stock markets (not in this bot) the same frozen rule 358 bets, 9 lost, +6.9 c.
With at most 8 bids of 5 shares at once that is about $0.3 - 0.4 a day: the test shows whether real orders get those fills.

Money: bids and open positions together never exceed `rest.max_usd` ($40, the test budget the owner approved for the daily markets on 24 Dec),
the test stops buying after `rest.test_stop` ($15) of realized loss and can never lose more than `rest.test_limit` ($40) in all.
One bet a price level and losing direction per rung, never both sides of a market.

Safety: a bid is pulled the moment the chance (at the worst price of the last 3 s) no longer carries it; every bid is pulled when the Binance
stream is silent, the account stream or the heartbeat is down, on the kill file STOP, at the end of the zone and on a stop. The order path is
MakerLiveBroker (reports/94): post-only, short GTD, heartbeat as the dead-man switch, cancels by id, NEVER cancel-all (shared wallet).
"""
import asyncio
import collections
import datetime
import json
import logging
import math
import os
import time
from dataclasses import dataclass, field, fields
from zoneinfo import ZoneInfo

import numpy as np

from ..config import BINANCE_SYMBOL, WS_BINANCE, WS_CLOB_MARKET
from ..gamma import fetch_event
from .daily import KINDS, all_levels, day_key, fetch_minutes, levels_of
from .maker_live import LiveOrder, MakerLiveBroker, MakerLiveCfg

log = logging.getLogger("pmbot.restbids")

NY = ZoneInfo("America/New_York")
NEAR_S = 7200              # the last 2 h: the "near" rows and sigma
WEEK_MIN = 10080
LEAD_S = 300               # markets, minutes and streams are loaded this long before the zone
STEP_S = 0.05              # at most 20 passes a second
SETTLE_AFTER_S = 180       # the first look at the result
GONE_WAIT_S = 3.0          # an order that vanished may have been filled: wait for the account stream before a new one


# ------------------------------------------------------------------------------------------------ config
@dataclass
class RestCfg:
    """[rest] of config/restbids_live.toml."""
    coins: list = field(default_factory=lambda: ["btc", "eth", "sol", "xrp"])
    table: str = "config/restbids_table.npz"
    rungs: list = field(default_factory=lambda: [[0.985, 0.998, 0.03], [0.97, 0.9995, 0.08]])   # [chance from, chance below, $ under it]
    shares: float = 5.0
    start_s: float = 28800.0        # the zone: from 8 h
    stop_s: float = 120.0           # to 2 minutes before the end
    max_orders: int = 8
    max_usd: float = 40.0           # bids + open positions at cost
    test_since: str = "2026-12-25"  # a new date = a new test: a human decision
    test_stop: float = 15.0         # no new bid after this realized loss
    test_limit: float = 40.0        # the most the whole test can lose, everything in the market included
    raise_wait_s: float = 10.0      # a bid is raised only when the higher price has held this long
    worst_s: float = 3.0            # the chance is taken at the worst price of these seconds
    px_max_age_s: float = 3.0       # Binance silent for longer: every bid is pulled
    keep: float = 0.003             # a standing bid keeps its place against a chance lower by this


@dataclass
class Config:
    rest: RestCfg
    live: MakerLiveCfg
    mode: str
    journal_dir: str
    state_file: str
    kill_file: str = "STOP"


# what a live config may ask for at most: a test, not a scaled bot
CAPS = {"shares": 5.0, "max_orders": 8, "max_usd": 40.0, "test_stop": 15.0, "test_limit": 40.0, "raise_wait_s": 600.0, "worst_s": 60.0,
        "px_max_age_s": 5.0, "start_s": 28800.0, "keep": 0.01}


def load_config(path, live_flag=False):
    """The config, or ValueError. A live config needs --live and a paper one refuses it; every limit is capped (CAPS)."""
    import tomllib
    with open(path, "rb") as f:
        d = tomllib.load(f)
    known = {"journal_dir", "rest", "live", "risk", "execution"}
    if set(d) - known:
        raise ValueError(f"unknown keys {sorted(set(d) - known)}")
    out = []
    for name, cls in (("rest", RestCfg), ("live", MakerLiveCfg)):
        extra = set(d.get(name) or {}) - {f.name for f in fields(cls)}
        if extra:
            raise ValueError(f"unknown keys in [{name}]: {sorted(extra)}")
        out.append(cls(**(d.get(name) or {})))
    r, lc = out
    mode, risk = (d.get("execution") or {}).get("mode"), d.get("risk") or {}
    if mode not in ("live", "paper") or (mode == "live") != bool(live_flag):
        raise ValueError(f"execution.mode = {mode!r} does not go with --live = {bool(live_flag)}")
    if not risk.get("state_file") or not risk.get("kill_file") or not d.get("journal_dir"):
        raise ValueError("journal_dir, risk.state_file and risk.kill_file are required")
    for k, cap in CAPS.items():
        v = getattr(r, k)
        if not 0 <= v <= cap:
            raise ValueError(f"rest.{k} = {v} is outside 0 .. {cap}")
    if r.shares != 5 or not r.coins or set(r.coins) - set(BINANCE_SYMBOL) or not 60 <= r.stop_s < r.start_s or r.max_orders < 1:
        raise ValueError("rest: shares must be 5 (the exchange minimum), known coins, 60 <= stop_s < start_s")
    if not r.rungs or any(len(x) != 3 or not 0.95 <= x[0] < x[1] <= 1.0 or not 0.02 <= x[2] <= 0.15 for x in r.rungs):
        raise ValueError(f"rest.rungs {r.rungs}: [chance from >= 0.95, chance below <= 1, 0.02 .. 0.15 under the chance]")
    if lc.max_shares != r.shares or lc.max_resting_usd > r.max_usd or lc.reserve_usd < 60 or lc.ttl_s > 300 or lc.max_orders_hour > 4000:
        raise ValueError("live: max_shares = rest.shares, max_resting_usd <= rest.max_usd, reserve_usd >= 60, ttl_s <= 300")
    return Config(r, lc, mode, d["journal_dir"], risk["state_file"], risk["kill_file"])


# ------------------------------------------------------------------------------------------------ the chance by history
class Table:
    """P(standardised move until the end <= z): rows by minutes left, linear between them. The "near" rows (the last 2 h) and the "far" ones go
    with the two sigmas of sigma_of. The very numbers of the research (dailymaker, 24 Dec 2026)."""

    def __init__(self, path):
        with np.load(path) as d:
            self.x = d["x"].astype(float)
            self.rows = {n: (d[m].astype(float)[::-1], d[c].astype(float)[::-1]) for n, m, c in (("near", "ms", "cs"), ("far", "ml", "cl"))}
        for mids, r in self.rows.values():
            if r.shape != (len(mids), len(self.x)) or (np.diff(r, axis=1) < 0).any() or (np.diff(mids) <= 0).any() or r.min() < 0 or r.max() > 1:
                raise ValueError(f"damaged probability table: {path}")

    def cdf(self, z, tau):
        z = np.asarray(z, float)
        mids, r = self.rows["near" if tau <= NEAR_S else "far"]
        m = min(max(tau / 60.0, mids[0]), mids[-1])
        j = int(np.clip(np.searchsorted(mids, m) - 1, 0, len(mids) - 2))
        w = (m - mids[j]) / (mids[j + 1] - mids[j])
        v = np.interp(z, self.x, r[j]) * (1 - w) + np.interp(z, self.x, r[j + 1]) * w
        return np.where(z == np.inf, 1.0, np.where(z == -np.inf, 0.0, v))

    def p_yes(self, lo, hi, S, sigma, tau):
        """The chance of a close in [lo, hi) for arrays of edges (lo = 0 / hi = inf: open), S = the price now, tau = seconds to the end."""
        d = sigma * math.sqrt(tau)
        with np.errstate(divide="ignore"):
            a, b = np.log(np.asarray(lo, float) / S) / d, np.log(np.asarray(hi, float) / S) / d
        return np.clip(self.cdf(b, tau) - self.cdf(a, tau), 0.0, 1.0)


def sigma_of(closes, near):
    """Per second, from closed 1-minute closes (oldest first, NaN = missing). near: the larger of 6 h and 0.87 x the last hour; far: the geometric
    mean of 1 h, 6 h, 24 h and 7 days."""
    r = np.diff(np.log(closes[-(WEEK_MIN + 1):]))

    def v(w):
        q = r[-w:]
        q = q[np.isfinite(q)]
        return float((q * q).sum() / max(len(q), 1) / 60)
    if near:
        return max(math.sqrt(v(360)), 0.87 * math.sqrt(v(60)))
    return (v(60) * v(360) * v(1440) * v(WEEK_MIN)) ** 0.125


def bid_of(p, under):
    """The bid for a chance p: `under` below it, down to the 0.01 grid (valid under both tick sizes of these markets), never above 0.97."""
    return min(math.floor((p - under) * 100 + 1e-6), 97) / 100


def noon_end(t):
    """The first 12:00 New York time after t (unix s)."""
    d = datetime.datetime.fromtimestamp(t, NY).date()
    for k in range(3):
        x = d + datetime.timedelta(days=k)
        e = int(datetime.datetime(x.year, x.month, x.day, 12, tzinfo=NY).timestamp())
        if e > t:
            return e


# ------------------------------------------------------------------------------------------------ markets
@dataclass
class Mkt:
    key: str
    coin: str
    kind: str
    lo: float
    hi: float
    yes: str
    no: str
    cid: str
    slug: str
    end: int

    def token(self, side):
        return self.yes if side == "U" else self.no


def fetch_markets(coins, end, fetch=fetch_event):
    """Every open market of the two families that ends at `end`: [Mkt]. An event whose own end differs is left out."""
    out = []
    for coin in coins:
        for kind, (slug_of, parse) in KINDS.items():
            for m in parse(fetch(slug_of(coin, end))):
                if m["closed"] or not m["accepting"] or not m["condition_id"] or m["min_size"] > 5 or abs(m["end"] - end) > 1:
                    continue
                out.append(Mkt(day_key(kind, coin, m["lo"], m["hi"], end - 86400), coin, kind, m["lo"], m["hi"], m["token_yes"], m["token_no"],
                               m["condition_id"], m["slug"], int(end)))
    return out


def fetch_winner(slug, cid, kind, fetch=fetch_event):
    """ "U" / "D" once Gamma shows the market closed with 1 / 0, else None."""
    for m in KINDS[kind][1](fetch(slug)):
        if m["condition_id"] == cid and m["winner"]:
            return "U" if m["winner"] == "Yes" else "D"
    return None


# ------------------------------------------------------------------------------------------------ brokers
class RestBroker(MakerLiveBroker):
    """MakerLiveBroker with the limits of this bot: 0.85 - 0.97, up to 2 bids a token (one a rung) and 8 in all, a short GTD. Several orders may be
    on their way at once here, so the money in flight counts too. `room()` = the dollars that may rest now (the bot: budget minus positions),
    `alive()` False stops the heartbeat: the exchange then cancels every bid by itself."""
    PRICE_LO, PRICE_HI = 0.85, 0.97
    MAX_PER_TOKEN, MAX_ORDERS = 2, 8
    room = alive = None

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.flying = {}

    def expiry(self, wall, end):
        return int(wall + self.lc.ttl_s)

    def adopts(self, token, price, mo=None):
        """The cheap bids of "Ловушки: остальные рынки" (3 - 12 cents, reports/183) stand in the same markets."""
        return price > self.PRICE_LO - 0.02

    async def place(self, token, key, side, price, size, now_ms, **kw):
        usd, cap = price * size, self.lc.max_resting_usd
        if self.room is not None:
            cap = min(cap, self.room())
        if self.open_usd() + sum(self.flying.values()) + usd > cap + 1e-9 or len(self.orders) + len(self.flying) >= self.MAX_ORDERS:
            return self.refuse("limit", token, key=key, add=round(usd, 2), cap=round(cap, 2), n=len(self.orders) + len(self.flying))
        tag = object()
        self.flying[tag] = usd
        try:
            return await super().place(token, key, side, price, size, now_ms, **kw)
        finally:
            del self.flying[tag]

    async def send(self, **order):
        """Signed and posted in two steps, like the FAK orders (live.py): place_limit_order answers "allowance is not enough" with an on-chain
        approval of the wallet, and an approval belongs to the wallet's owner. The SDK picks the neg-risk contract of a range market by itself."""
        return await self.client.post_order(await self.client.create_limit_order(**order))

    async def clear_leftovers(self, tokens):
        """Before the first bid of a day: cancel, by id, what an earlier run that died without its goodbye may have left on these tokens."""
        ids = []
        async for o in self.client.list_open_orders().iter_items():
            if str(getattr(o, "asset_id", None) or getattr(o, "token_id", None) or "") in tokens and self.adopts(None, float(getattr(o, "price", None) or 1.0)):
                ids.append(o.id)
        if ids:
            await self.client.cancel_orders(order_ids=ids)
            self.log("rb_leftovers", order_ids=ids)
        return len(ids)

    async def _heartbeat_once(self):
        if self.alive is not None and not self.alive():
            raise RuntimeError("the quote loop stands still: no heartbeat, the exchange cancels our bids")
        await super()._heartbeat_once()


class PaperRest:
    """The same interface without an exchange: a bid is filled by a public trade strictly BELOW it, `delay_s` after it was placed."""
    mode = "paper"
    room = alive = None

    def __init__(self, lc, on_fill=None, on_unfill=None, journal=None, delay_s=0.15, clock=time.time):
        self.lc, self.on_fill, self.journal, self.delay_s, self.clock = lc, on_fill, journal, delay_s, clock
        self.orders, self.n = {}, 0
        self.stats = {"placed": 0, "cancels": 0, "fills": 0}

    async def start(self):
        return True

    async def stop(self):
        self.orders.clear()

    def note_market(self, token, cid):
        pass

    async def clear_leftovers(self, tokens):
        return 0

    def health(self):
        return True, ""

    def is_resting(self, oid):
        return oid in self.orders

    def open_usd(self):
        return sum(o.price * o.remaining for o in self.orders.values())

    def latency_report(self, reset=True):
        return {}

    def gc(self, now_ms):
        for k in [k for k, o in self.orders.items() if self.clock() >= o.exp - 60]:
            del self.orders[k]

    async def place(self, token, key, side, price, size, now_ms, end_s=None):
        await asyncio.sleep(self.delay_s)
        self.n += 1
        self.stats["placed"] += 1
        oid, t = f"p{self.n}", self.clock()
        self.orders[oid] = LiveOrder(token, key, side, price, size, t, t + self.lc.ttl_s)
        self.journal.log("order_placed", order_id=oid, key=key, side=side, price=price, size=size)
        return oid

    async def cancel(self, oids, now_ms):
        await asyncio.sleep(self.delay_s)
        done = [o for o in oids if self.orders.pop(o, None)]
        self.stats["cancels"] += len(done)
        self.journal.log("order_cancelled", order_ids=done)
        return set(oids) - set(done)

    def tape(self, token, q, size):
        for oid, o in list(self.orders.items()):
            if o.token == token and q < o.price - 5e-4 and size > 1e-9:
                n = min(o.remaining, size)
                o.remaining -= n
                size -= n
                if o.remaining <= 1e-9:
                    del self.orders[oid]
                self.stats["fills"] += 1
                self.on_fill({"order_id": oid, "token": token, "key": o.key, "side": o.side, "price": o.price, "size": n})


# ------------------------------------------------------------------------------------------------ bot
class Slot:
    """One possible bid: (market key, side, rung)."""
    __slots__ = ("oid", "price", "busy", "done", "higher", "retry_at")

    def __init__(self):
        self.oid = self.price = self.higher = None       # higher: since when the wanted price is above the standing one
        self.busy = self.done = False
        self.retry_at = 0.0


class RestBids:
    def __init__(self, cfg, journal, broker=None, clock=time.time, fetch=fetch_event, minutes=fetch_minutes):
        self.cfg, self.c, self.journal, self.clock = cfg, cfg.rest, journal, clock
        self._fetch, self._fetch_minutes = fetch, minutes
        self.table = Table(self.c.table)
        cls = RestBroker if cfg.mode == "live" else PaperRest
        self.broker = broker or cls(cfg.live, journal=journal)
        self.broker.on_fill, self.broker.on_unfill = self.on_fill, self.on_unfill
        self.broker.room, self.broker.alive = self.room, self.quoting_alive
        self.E, self.M, self.groups, self.tok = None, {}, {}, {}      # the day: end, key -> Mkt, coin -> (keys, lo, hi), token -> (key, side)
        self.old = {}                                                  # markets of earlier days: a late fill still finds its market
        self.slots, self.placing = {}, {}
        self.ticks, self.px_t = {}, {}
        self.minutes, self._sg = {}, {}
        self.pos, self.by_day, self.realized, self.bets, self.lost, self.stopped = {}, {}, 0.0, 0, 0, ""
        self.why = ""
        self.stats = collections.Counter()
        self.wake = asyncio.Event()
        self.beat = time.monotonic()
        self._stop = False
        self._kill = (0.0, False)
        self._gc_at = 0.0
        self._bg = set()
        self.load_state()

    # ---------------------------------------------------------------- state
    def load_state(self):
        try:
            with open(self.cfg.state_file) as f:
                d = json.load(f)
        except FileNotFoundError:
            return
        self.pos = d["positions"]                                      # a damaged file raises: a human looks
        self.by_day = d["realized_by_day"]
        if d["test_since"] == self.c.test_since:
            self.realized, self.bets, self.lost, self.stopped = d["realized"], d["bets"], d["lost"], d["stopped"]

    def save(self):
        p = self.cfg.state_file
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p + ".tmp", "w") as f:
            json.dump({"test_since": self.c.test_since, "realized": round(self.realized, 6), "bets": self.bets, "lost": self.lost,
                       "stopped": self.stopped, "positions": self.pos, "realized_by_day": self.by_day,
                       "killed_day": self._day() if self.stopped else None, "kill_reason": self.stopped}, f)
        os.replace(p + ".tmp", p)

    def _day(self):
        return time.strftime("%Y-%m-%d", time.gmtime(self.clock()))

    def open_cost(self):
        return sum(x["n"] * x["price"] for x in self.pos.values())

    def room(self):
        """Dollars that may rest now: never more in the market than max_usd, never more to lose in the whole test than test_limit."""
        return min(self.c.max_usd, self.c.test_limit + min(self.realized, 0.0)) - self.open_cost()

    # ---------------------------------------------------------------- prices
    def on_price(self, coin, px, t):
        """A Binance print (t = the exchange's time, s)."""
        if t < self.px_t.get(coin, 0.0) - 1e-9:
            return
        self.px_t[coin] = t
        q = self.ticks.setdefault(coin, collections.deque())
        if not q or q[-1][1] != px:
            q.append((t, px))
            while len(q) > 1 and q[1][0] <= t - self.c.worst_s:
                q.popleft()
            self.wake.set()

    def worst_prices(self, coin, now):
        """(lowest, highest, last) price of the last worst_s seconds, the one in force at their start included; None without a price."""
        q = self.ticks.get(coin)
        if not q:
            return None
        while len(q) > 1 and q[1][0] <= now - self.c.worst_s:
            q.popleft()
        return min(p for _, p in q), max(p for _, p in q), q[-1][1]

    def sigma(self, coin, now):
        h, near = self.minutes.get(coin) or {}, self.E - now <= NEAR_S
        last = int(now) // 60 * 60 - 60                                # the last closed minute; its candle arrives a few seconds late
        k = next((t for t in range(last, last - 240, -60) if t in h), None)
        if k is None:
            return None
        got = self._sg.get((coin, near))
        if not got or got[0] != k:
            a = np.array([h.get(t, np.nan) for t in range(k - 60 * WEEK_MIN, k + 1, 60)])
            s = sigma_of(a, near) if np.isfinite(a).mean() > 0.98 else 0.0
            got = self._sg[(coin, near)] = (k, s)
        return got[1] or None

    # ---------------------------------------------------------------- what should rest
    def gate(self, now):
        """Why nothing may rest now, or ""."""
        if self._stop:
            return "stop"
        if self.stopped:
            return "test_stopped"
        if now - self._kill[0] >= 0.5 or now < self._kill[0]:
            self._kill = (now, os.path.exists(self.cfg.kill_file))
        if self._kill[1]:
            return "kill_file"
        if self.E is None or not self.E - self.c.start_s <= now <= self.E - self.c.stop_s:
            return "time"
        if now - max(self.px_t.values(), default=0.0) > self.c.px_max_age_s:
            return "binance_stale"
        ok, why = self.broker.health()
        return "" if ok else why

    def held(self, key, side):
        return any(x["key"] == key and x["side"] == side for x in self.pos.values())

    def blocked(self, rung):
        """(coin, level, direction) of every open bet of this rung on the day's end: one bet a level and losing direction."""
        return {(x["coin"], lv, d) for x in self.pos.values() if x["rung"] == rung and x["end"] == self.E for lv, d in x["levels"]}

    def plan(self, now):
        """{slot: (price, chance)}: the bids that should rest now, the lowest chances first (they are hit most often), inside every limit."""
        self.why = self.gate(now)
        if self.why:
            return {}
        c, tau, cand = self.c, self.E - now, []
        block = [self.blocked(r) for r in range(len(c.rungs))]
        floor = min(r[0] for r in c.rungs)
        for coin, (keys, lo, hi) in self.groups.items():
            px, sg = self.worst_prices(coin, now), self.sigma(coin, now)
            if not px or not sg or now - self.px_t[coin] > 20:
                continue
            a, b = self.table.p_yes(lo, hi, px[0], sg, tau), self.table.p_yes(lo, hi, px[1], sg, tau)
            for side, p in (("U", np.minimum(a, b)), ("D", np.minimum(1 - a, 1 - b))):
                for j in np.nonzero(p >= floor)[0]:
                    key, q = keys[j], float(p[j])
                    if self.held(key, "D" if side == "U" else "U"):
                        continue
                    lv = {(coin, x, d) for x, d in levels_of(float(lo[j]), float(hi[j]), side, px[2])}
                    for r, (p0, p1, under) in enumerate(c.rungs):
                        k = (key, side, r)
                        s = self.slots.get(k)
                        # a standing bid is not pulled because its side got even safer (no cancel / place loop around the upper edge)
                        if not p0 <= q < (1.01 if s and s.oid else p1) or (s and s.done) or (f"{key}|{side}|{r}" not in self.pos and lv & block[r]):
                            continue
                        cand.append((q - (c.keep if s and s.oid else 0.0), k, bid_of(q, under), q))
        want, usd, room = {}, 0.0, self.room()
        for _, k, b, q in sorted(cand):
            if len(want) >= c.max_orders or usd + b * c.shares > room + 1e-9:
                break
            want[k] = (b, q)
            usd += b * c.shares
        return want

    # ---------------------------------------------------------------- orders
    def sync(self, now, want):
        """Move the exchange towards `want`: cancels first and at once, raises late, new bids only for money that is really free."""
        b, out = self.broker, []
        for k, s in self.slots.items():
            if s.oid and not b.is_resting(s.oid) and not s.busy:      # filled, expired or removed by the exchange
                s.oid, s.higher, s.retry_at = None, None, now + GONE_WAIT_S
                s.done = "|".join(map(str, k)) in self.pos
            if not s.oid or s.busy or now < s.retry_at:
                continue
            w = want.get(k)
            if w is None or w[0] < s.price - 1e-9:
                out.append(k)
            elif w[0] > s.price + 1e-9:
                s.higher = now if s.higher is None else s.higher
                if now - s.higher >= self.c.raise_wait_s:
                    out.append(k)
            else:
                s.higher = None
        if out:
            for k in out:
                self.slots[k].busy = True
            self.spawn(self._cancel(out))
        usd, n = b.open_usd() + sum(self.placing.values()), len(b.orders) + len(self.placing)
        room = self.room()
        for k, (price, p) in want.items():
            s = self.slots.setdefault(k, Slot())
            if s.oid or s.busy or s.done or now < s.retry_at:
                continue
            if n >= self.c.max_orders or usd + price * self.c.shares > room + 1e-9:
                break
            s.busy, s.price, s.higher = True, price, None
            self.placing[k] = price * self.c.shares
            usd, n = usd + self.placing[k], n + 1
            self.spawn(self._place(k, price))

    def spawn(self, coro):
        t = asyncio.get_running_loop().create_task(coro)
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)

    async def _cancel(self, ks):
        oids = {self.slots[k].oid: k for k in ks}
        try:
            await self.broker.cancel(list(oids), int(self.clock() * 1000))
        except Exception as e:  # noqa: BLE001  (the broker journalled it; the order is still believed resting)
            self.stats["cancel_error"] += 1
            log.warning("cancel: %s", str(e)[:200])
            for k in ks:
                self.slots[k].retry_at = self.clock() + 0.5
        for oid, k in oids.items():
            s = self.slots[k]
            s.busy = False
            if not self.broker.is_resting(oid):
                s.oid, s.higher = None, None
                s.done = "|".join(map(str, k)) in self.pos
        self.wake.set()

    async def _place(self, k, price):
        key, side, _ = k
        s, oid = self.slots[k], None
        try:
            oid = await self.broker.place(self.M[key].token(side), key, side, price, self.c.shares, int(self.clock() * 1000), end_s=self.E)
        except Exception as e:  # noqa: BLE001
            self.journal.log("rb_error", where="place", error=repr(e)[:200])
        finally:
            self.placing.pop(k, None)
            s.busy = False
        if oid:
            s.oid = oid
        else:
            s.retry_at = self.clock() + 2.0
        self.wake.set()

    # ---------------------------------------------------------------- fills
    def on_fill(self, f):
        """Called by the broker for every fill of ours, once. The rung = the bid of this market side whose price is nearest."""
        key, side, now = f["key"], f["side"], self.clock()
        m = self.M.get(key) or self.old.get(key)
        near = {r: abs(s.price - f["price"]) for (a, sd, r), s in self.slots.items() if a == key and sd == side and s.price}
        rung = min(near, key=near.get) if near else 0
        pid = f"{key}|{side}|{rung}"
        px = self.ticks[m.coin][-1][1] if m and self.ticks.get(m.coin) else None
        x = self.pos.get(pid)
        first = x is None
        if first:
            if m is None:                                              # cannot happen for a token we quoted; never lose a fill
                self.journal.log("rb_error", where="fill", error=f"unknown market {key}")
                return
            lv = levels_of(m.lo, m.hi, side, px) if px else all_levels(m.lo, m.hi)
            x = self.pos[pid] = {"key": key, "side": side, "rung": rung, "n": 0.0, "price": f["price"], "levels": lv, "coin": m.coin,
                                 "kind": m.kind, "slug": m.slug, "cid": m.cid, "end": m.end, "t": round(now, 1), "p": self.chance(m, side, now)}
            self.bets += 1
        x["price"] = round((x["n"] * x["price"] + f["size"] * f["price"]) / (x["n"] + f["size"]), 6)
        x["n"] = round(x["n"] + f["size"], 6)
        self.save()
        self.journal.log("fill", mode=self.cfg.mode, key=key, side=side, price=f["price"], size=f["size"], order_id=f.get("order_id"), rung=rung,
                         chance=x["p"], spot=px, left_s=round(x["end"] - now), n=x["n"], first=first)
        if first:
            self.journal.log("probe", mode=self.cfg.mode, text=self.fill_text(x))
        self.wake.set()

    def chance(self, m, side, now):
        """The chance of this side at the last price, for the records."""
        try:
            p = float(self.table.p_yes([m.lo], [m.hi], self.ticks[m.coin][-1][1], self.sigma(m.coin, now), m.end - now)[0])
            return round(p if side == "U" else 1 - p, 5)
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def fill_text(x):
        from ..notify import side_name, window_name
        p = f" (шанс по истории {100 * x['p']:.1f} %)" if x["p"] else ""
        return f"куплено {x['n']:g} шт · {window_name(x['key'], 86400)} · «{side_name(x['key'], x['side'])}» по {x['price']:.2f}{p}. Держим до конца"

    def on_unfill(self, f):
        """A trade that failed on chain after it was counted."""
        for pid, x in list(self.pos.items()):
            if x["key"] == f["key"] and x["side"] == f["side"] and abs(x["price"] - f["price"]) < 0.02:
                x["n"] = round(x["n"] - f["size"], 6)
                if x["n"] <= 1e-6:
                    del self.pos[pid]
                self.save()
                return

    # ---------------------------------------------------------------- results
    def settle_market(self, key, winner):
        """Close every bet on one market: one `settle` record, the way /status and the digests read it."""
        ps = [pid for pid, x in self.pos.items() if x["key"] == key]
        xs = [self.pos.pop(pid) for pid in ps]
        n = {s: sum(x["n"] for x in xs if x["side"] == s) for s in "UD"}
        cost = sum(x["n"] * x["price"] for x in xs)
        pnl = n[winner] - cost
        day = self._day()
        self.realized += pnl
        self.lost += sum(x["side"] != winner for x in xs)
        self.by_day[day] = round(self.by_day.get(day, 0.0) + pnl, 6)
        if not self.stopped and self.realized <= -self.c.test_stop + 1e-9:
            self.stopped = f"тест заявок заранее потерял {-self.realized:.2f}$ (предел {self.c.test_stop:g}$)"
            self.save()
            self.journal.log("kill", mode=self.cfg.mode, reason=self.stopped)
        self.save()
        self.journal.log("settle", mode=self.cfg.mode, key=key, winner=winner, up=n["U"], down=n["D"], cost=round(cost, 4), pnl=round(pnl, 4),
                         duration=86400, bets=[{k: x[k] for k in ("side", "rung", "n", "price", "p", "t")} for x in xs], total=round(self.realized, 4))
        return pnl

    async def settle_loop(self):
        while not self._stop:
            now = self.clock()
            for key, x in {x["key"]: x for x in self.pos.values() if x["end"] + SETTLE_AFTER_S < now}.items():
                try:
                    w = await asyncio.to_thread(fetch_winner, x["slug"], x["cid"], x["kind"], self._fetch)
                except Exception as e:  # noqa: BLE001
                    log.warning("result of %s: %s", key, str(e)[:120])
                    continue
                if w:
                    self.settle_market(key, w)
            await self.nap(60)

    # ---------------------------------------------------------------- streams
    async def binance(self):
        import websockets
        back = {BINANCE_SYMBOL[c]: c for c in self.c.coins}
        url = f"{WS_BINANCE}?streams=" + "/".join(f"{s.lower()}@{k}" for s in back for k in ("aggTrade", "kline_1s"))
        while not self._stop:
            try:
                async with websockets.connect(url, open_timeout=15, compression=None) as ws:
                    while not self._stop:
                        d = json.loads(await asyncio.wait_for(ws.recv(), 10))["data"]
                        self.on_price(back[d["s"]], float(d["p"] if d["e"] == "aggTrade" else d["k"]["c"]), d["E"] / 1000.0)
            except Exception as e:  # noqa: BLE001
                self.stats["binance_error"] += 1
                self.journal.log("feed_error", feed="binance", error=type(e).__name__)
                await asyncio.sleep(1)

    async def tape(self):
        """The public trades: what a bid at our price should have been given (diagnostics in live, the fills in paper)."""
        import websockets
        while not self._stop:
            try:
                async with websockets.connect(WS_CLOB_MARKET, ping_interval=None, open_timeout=15, max_size=2 ** 24, compression=None) as ws:
                    await ws.send(json.dumps({"assets_ids": list(self.tok), "type": "market"}))
                    ping = heard = time.monotonic()
                    while not self._stop:
                        if time.monotonic() - ping > 9:
                            await ws.send("PING")
                            ping = time.monotonic()
                        try:
                            raw = await asyncio.wait_for(ws.recv(), 5)
                        except asyncio.TimeoutError:
                            if time.monotonic() - heard > 40:
                                raise
                            continue
                        heard = time.monotonic()
                        if raw[:1] in "[{" and "last_trade_price" in raw:
                            d = json.loads(raw)
                            for ev in d if isinstance(d, list) else [d]:
                                if ev.get("event_type") == "last_trade_price" and ev.get("asset_id") in self.tok:
                                    self.on_trade(ev["asset_id"], ev.get("side"), float(ev["price"]), float(ev["size"]))
            except Exception as e:  # noqa: BLE001
                self.stats["tape_error"] += 1
                self.journal.log("feed_error", feed="tape", error=type(e).__name__)
                await asyncio.sleep(2)

    def on_trade(self, token, taker, price, size):
        """A taker SELL hits the bids of its token; a taker BUY hits the bids of the other token at 1 - price."""
        key, side = self.tok[token]
        q = price
        if taker != "SELL":
            side, q = ("D" if side == "U" else "U"), round(1 - price, 4)
        token, now = self.M[key].token(side), self.clock()
        self.stats["trades"] += 1
        for o in self.broker.orders.values():
            if o.token == token and q < o.price - 5e-4 and now - o.t > 1.0:
                self.journal.log("rb_through", key=key, side=side, ours=o.price, trade=q, size=size, stood_s=round(now - o.t, 1))
        if self.cfg.mode == "paper":
            self.broker.tape(token, q, size)

    async def load_minutes(self):
        for c in self.c.coins:
            now = self.clock()
            first = int(now) // 60 * 60 - 60 * (WEEK_MIN + 3)
            h = self.minutes.setdefault(c, {})
            h.update(await asyncio.to_thread(self._fetch_minutes, c, max(max(h) + 60, first) if h else first, now))
            for t in [t for t in h if t < first]:
                del h[t]

    async def minute_loop(self):
        while not self._stop:
            try:
                await self.load_minutes()
            except Exception as e:  # noqa: BLE001
                self.stats["minute_error"] += 1
                self.journal.log("feed_error", feed="minutes", error=type(e).__name__)
            await asyncio.sleep(61.5 - self.clock() % 60)

    # ---------------------------------------------------------------- the day
    async def load_day(self, E):
        """The day's markets and the bets already open on them (after a restart)."""
        while not self._stop and self.clock() < E - self.c.stop_s:
            try:
                ms = await asyncio.to_thread(fetch_markets, self.c.coins, E, self._fetch)
            except Exception as e:  # noqa: BLE001
                ms = []
                self.journal.log("feed_error", feed="markets", error=str(e)[:200])
            if ms:
                self.set_day(E, ms)
                try:
                    await self.broker.clear_leftovers(set(self.tok))
                except Exception as e:  # noqa: BLE001  (no bid before the exchange has answered)
                    self.journal.log("rb_error", where="leftovers", error=repr(e)[:200])
                    await self.nap(5)
                    continue
                self.journal.log("rb_day", end=E, markets=len(ms), open=len(self.pos), room=round(self.room(), 2))
                return True
            await self.nap(30)
        return False

    def set_day(self, E, ms):
        self.old = {**self.old, **self.M}
        for k in [k for k, m in self.old.items() if m.end < E - 3 * 86400]:
            del self.old[k]
        self.E, self.M = E, {m.key: m for m in ms}
        self.tok = {t: (m.key, s) for m in ms for s, t in (("U", m.yes), ("D", m.no))}
        self.groups = {}
        for c in self.c.coins:
            g = [m for m in ms if m.coin == c]
            if g:
                self.groups[c] = ([m.key for m in g], np.array([m.lo for m in g], float), np.array([m.hi for m in g], float))
        for m in ms:
            self.broker.note_market(m.yes, m.cid)
            self.broker.note_market(m.no, m.cid)
        self.slots, self._sg = {}, {}
        for x in self.pos.values():                                    # a bet placed before a restart is not placed again
            if x["end"] == E:
                s = self.slots[(x["key"], x["side"], x["rung"])] = Slot()
                s.done, s.price = True, x["price"]

    def step(self):
        now = self.clock()
        if now >= self._gc_at:
            self._gc_at = now + 5
            self.broker.gc(int(now * 1000))
        try:
            want = self.plan(now)
        except Exception as e:  # noqa: BLE001
            self.stats["plan_error"] += 1
            if self.stats["plan_error"] <= 5:
                self.journal.log("rb_error", where="plan", error=repr(e)[:300])
            want, self.why = {}, "plan_error"
        self.sync(now, want)
        self.beat = time.monotonic()
        return want

    def quoting_alive(self):
        """The heartbeat's question: is somebody watching the bids? (True without bids.)"""
        return not self.broker.orders or time.monotonic() - self.beat < 5.0

    async def pull(self):
        """Every bid off the exchange, for up to 20 s; what is left dies with its GTD."""
        for _ in range(20):
            self.sync(self.clock(), {})
            self.beat = time.monotonic()
            if not self.broker.orders and not self.placing:
                return True
            await asyncio.sleep(1.0)
        self.journal.log("rb_error", where="pull", error=f"{len(self.broker.orders)} bids left")
        return False

    async def run_day(self, E):
        if not await self.load_day(E):
            return
        tasks = [asyncio.create_task(f()) for f in (self.binance, self.tape, self.minute_loop)]
        status = 0.0
        try:
            while not self._stop and self.clock() < E - self.c.stop_s + 1:
                try:
                    await asyncio.wait_for(self.wake.wait(), 0.25)
                except asyncio.TimeoutError:
                    pass
                self.wake.clear()
                t = time.monotonic()
                want = self.step()
                if t - status >= 600:
                    status = t
                    self.log_status(want)
                await asyncio.sleep(max(0.0, STEP_S - (time.monotonic() - t)))
        finally:
            await self.pull()
            for x in tasks:
                x.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self.log_status({})

    def log_status(self, want):
        now = self.clock()
        self.journal.log("status", open_worst=round(self.open_cost(), 2), resting=len(self.broker.orders), want=len(want), why=self.why,
                         bids=[f"{o.key}|{o.side}|{o.price:.2f}" for o in self.broker.orders.values()], total=round(self.realized, 4), bets=self.bets,
                         lost=self.lost, stats=dict(self.stats), broker=dict(self.broker.stats), latency=self.broker.latency_report(),
                         px_age=round(now - max(self.px_t.values(), default=0.0), 2), room=round(self.room(), 2))

    async def nap(self, s):
        t = time.monotonic() + s
        while not self._stop and time.monotonic() < t:
            await asyncio.sleep(min(1.0, max(0.01, t - time.monotonic())))

    async def run(self):
        if self.stopped and not self.pos:
            self.journal.log("rb_refused", reason=self.stopped)
            log.warning("the test is over: %s", self.stopped)
            return
        await self.broker.start()
        self.journal.log("start", mode=self.cfg.mode, rungs=self.c.rungs, shares=self.c.shares, max_usd=self.c.max_usd, test_stop=self.c.test_stop,
                         open=len(self.pos), total=round(self.realized, 4))
        settle = asyncio.create_task(self.settle_loop())
        try:
            while not self._stop and not (self.stopped and not self.pos):
                now = self.clock()
                E = noon_end(now + self.c.stop_s)
                if self.stopped or now < E - self.c.start_s - LEAD_S:
                    await self.nap(20)
                    continue
                await self.run_day(E)
        finally:
            self._stop = True
            await self.broker.stop()
            settle.cancel()
            await asyncio.gather(settle, *self._bg, return_exceptions=True)
            self.save()
            self.journal.log("stopped", mode=self.cfg.mode, open=len(self.pos), total=round(self.realized, 4))
