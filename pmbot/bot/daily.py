"""The daily 12:00 New York markets priced by history ("Дневные рынки", reports/161, reports/162): the live-capable sibling of the paper bots
"Дневной порог" (above.py) and "Диапазоны" (buckets.py). lock.zone = "daily", scripts/run_lock.py -> DailyBot.

Both families resolve by ONE Binance 1-minute candle, the one that closes at 12:00 New York time (17:00 UTC in winter): "above K" is Yes iff
the close is > K, a range bucket is Yes iff lo <= close < hi (4224 of 4224 markets of 5 Nov - 22 Dec, reports/161). No Chainlink price is
needed. In the last 2 hours (until 60 s before the end) the bot buys the side that is already nearly decided:
  1. the paper rule: the price is at least day_z sigma * sqrt(seconds left) away from every edge the side can lose on, asks 0.95-0.99, the
     Binance guards of decide_range;
  2. AND the ask is at least day_edge (0.5 c) after the fee below the chance that history gives: config/daily_tables.npz, the empirical
     distribution of the move to 12:00 ET in units of sigma * sqrt(time) by minutes left (every day of 2023-01 .. 2026-10, 4 coins,
     reports/162_tools/build_table.py). Never a normal distribution: it promises 0.13 % at z 3 where history lost 0.6-1.5 %;
  3. AND that chance itself is at least day_p_min (99.5 %, reports/163): on 201 days of public trades the first offers from there on lost 1 in 1 105
     (+1.3 c a share), those below it 30 in 1 256: little more money for eight times the losses.
One bet a price level: the same level with the same losing direction is bought once a day over both families (18 Dec: ETH closed at 1,500.xx and
the "above 1,500" and the "1,500-1,600" market lost together). One entry a market, held to resolution.

Paper experiment (reports/163, lock.day_fav_min, refused in live): the cheaper favourites too, asks from 0.70 at least 8 c below the chance by history.

Money (live): its own budget, apart from the six 5m-1d lock units: risk.peer_state_files = [] with peer_budget = "enforce", at most
peer_open_limit in the market at once and never more than capital_limit below the best day close since capital_since (day_budget.py). The state
file lives in its own directory: the reservation lock of day_budget is per directory, and this bot must never make a 15m bot wait in its
closing minute. Expected (reports/163, 10 shares, $40 in the market): ~80 trades a month and a loss every 3-7 months, about +$8 a month,
a loss ~-$9.8, a win ~+$0.13: a test of the method on real fills, not a source of income at this size.

Keys: "btc@95000-<start>" (above K) and "btc#94000_96000-<start>" (range), start = end - 86400; U = Yes, D = No."""
import asyncio
import json
import logging
import math
import os
import time
from dataclasses import dataclass, replace

import numpy as np

from ..fees import fee_per_share
from ..gamma import fetch_event
from ..http import get_json
from .above import (AboveBot, BINANCE_REST, BINANCE_SYMBOL, DAY, EVENT_REFRESH_S, FEE_RATE, GAMMA_POLL_S, SETTLE_GIVE_UP_S, SLOW_MAX_AGE_S,
                    above_key, above_slug, fetch_minute_closes, fetch_resolution_close, minute_sigma, parse_above_event, parse_key)
from .buckets import decide_range, in_bucket, parse_range_event, parse_range_key, range_key, range_slug
from .lock import LiveTaker, LockBot, fine_tick_ok, tick_floor, updown_start
from .state import Window, now_ms

log = logging.getLogger("pmbot.daily")

MARKETS = ("above", "range")
LAST_HOUR_K = 0.87        # the 60 s returns of the last hour count at 0.87: the sigma the table was built with (reports/161)
STOP_WAIT_S = 15          # a stop waits this long for the answer of an order in flight


# ------------------------------------------------------------------------------------------------ markets
def above_markets(e):
    """parse_above_event with the bucket form of the strike: Yes iff close > K, i.e. lo = K, hi = inf."""
    return [{**m, "lo": m["k"], "hi": math.inf} for m in parse_above_event(e)]


KINDS = {"above": (above_slug, above_markets), "range": (range_slug, parse_range_event)}


def day_key(market, asset, lo, hi, start):
    return above_key(asset, lo, start) if market == "above" else range_key(asset, lo, hi, start)


def parse_day_key(key):
    """'btc@95000-1764694800' -> ("above", "btc", 95000.0, inf, start); 'btc#94000_96000-1764694800' -> ("range", "btc", lo, hi, start)."""
    if "#" in key:
        a, lo, hi, start = parse_range_key(key)
        return "range", a, lo, hi, start
    a, k, start = parse_key(key)
    return "above", a, k, math.inf, start


def is_yes(market, close, lo, hi):
    """The resolution rule: strictly above K; a close on a boundary belongs to the higher bucket."""
    return close > lo if market == "above" else in_bucket(close, lo, hi)


@dataclass
class DayWindow(Window):
    market: str = "range"
    lo: float = 0.0
    hi: float = math.inf

    @property
    def key(self):
        return day_key(self.market, self.asset, self.lo, self.hi, self.start)


# ------------------------------------------------------------------------------------------------ the chance by history
class DayTable:
    """P(standardised move until the end <= z) by minutes left: the empirical distribution, linear between the time buckets."""

    def __init__(self, path):
        with np.load(path) as d:
            self.x, self.mids, self.rows = d["x"].astype(float), d["mids"].astype(float), d["cdf"].astype(float)
            self.sigma_kind = str(d["sigma"][0]) if "sigma" in d else ""         # which sigma the moves were divided by (lock.day_sigma)
        if self.rows.shape != (len(self.mids), len(self.x)) or (np.diff(self.rows, axis=1) < 0).any() or \
                (np.diff(self.x) <= 0).any() or not (0 <= self.rows).all() or not (self.rows <= 1).all():
            raise ValueError(f"damaged probability table: {path}")

    def cdf(self, z, tau):
        if math.isinf(z):
            return 1.0 if z > 0 else 0.0
        return float(np.interp(120.0 - tau / 60.0, self.mids, [np.interp(z, self.x, r) for r in self.rows]))

    def p_yes(self, lo, hi, S, sigma, tau):
        """The chance that the close ends in (lo, hi), with S = the price now and tau = seconds to the end."""
        d = sigma * math.sqrt(tau)
        a = math.log(lo / S) / d if lo > 0 else -math.inf
        b = math.log(hi / S) / d if math.isfinite(hi) else math.inf
        return min(1.0, max(0.0, self.cdf(b, tau) - self.cdf(a, tau)))


def table_sigma(closes):
    """The per-second sigma both history tables were built with: the larger of the 60 s returns of 6 h and 0.87 x those of the last hour, from the last
    361 minute closes (oldest first). None without enough of them."""
    s6, s1 = minute_sigma(closes), minute_sigma(closes[-61:], min_returns=50)
    return max(s6, LAST_HOUR_K * s1) if s6 and s1 else None


GEO_MIN = (60, 360, 1440, 10080)          # minutes: 1 h, 6 h, 24 h, 7 days


def geo_sigma(closes):
    """reports/166: the per-second sigma of config/daily_long_tables.npz, the geometric mean of the 60 s returns of the last 1 h, 6 h, 24 h and 7 days;
    closes = {open of the minute (unix s): close}, a missing minute is left out. None when a tenth of a window is missing."""
    last, out = max(closes, default=None), 1.0
    for n in GEO_MIN if closes else ():
        r = [math.log(closes[t] / closes[t - 60]) for t in range(last - 60 * (n - 1), last + 1, 60) if t in closes and t - 60 in closes]
        if len(r) < 0.9 * n:
            return None
        out *= sum(x * x for x in r) / len(r) / 60.0
    return out ** 0.125 if closes and out > 0 else None


def fetch_minutes(asset, since, now):
    """The CLOSED 1-minute Binance closes from the minute `since` (unix s) on: {open: close}, 1000 a request."""
    out, t = {}, int(since)
    while t + 60 <= now:
        rows = get_json(f"{BINANCE_REST}/klines", {"symbol": BINANCE_SYMBOL[asset], "interval": "1m", "startTime": t * 1000, "limit": 1000}, 2, 10)
        rows = [r for r in rows or [] if int(r[6]) < now * 1000]
        if not rows:
            break
        out.update({int(r[0]) // 1000: float(r[4]) for r in rows})
        t = int(rows[-1][0]) // 1000 + 60
    return out


def price_cap(fair, edge, a_min, a_max, rate=FEE_RATE):
    """The highest price on the 0.001 grid in [a_min, a_max] at which a share still costs `edge` less than its chance after the fee; 0 = none."""
    for k in range(int(round(a_max * 1000)), int(round(a_min * 1000)) - 1, -1):
        p = k / 1000
        if fair - p - rate * p * (1 - p) >= edge - 1e-12:
            return p
    return 0.0


def levels_of(lo, hi, side, S):
    """The price levels that make this side lose: [[level, +1 (a rise through it) / -1 (a fall)], ...]."""
    if side == "D" and lo <= S < hi and lo > 0 and math.isfinite(hi):
        return all_levels(lo, hi)                             # No on the bucket the price is in now: it needs a move, either way
    if side == "U":
        return ([[lo, -1]] if lo > 0 else []) + ([[hi, 1]] if math.isfinite(hi) else [])
    return [[lo, 1]] if lo > 0 and S < lo else [[hi, -1]]


def all_levels(lo, hi):
    """Every edge in both directions: what a position counts for when its own levels are not known (a crash right after a fill)."""
    return [[x, d] for x in (lo, hi) if x > 0 and math.isfinite(x) for d in (-1, 1)]


def bad_way(lo, hi, side, S):
    """The direction (+1 up, -1 down) of a move that hurts this side first."""
    to_lo = math.log(S / lo) if lo > 0 else math.inf
    to_hi = math.log(hi / S) if math.isfinite(hi) else math.inf
    if to_lo >= 0 and to_hi > 0:                              # inside the bucket: out through the nearer edge
        out = -1 if to_lo < to_hi else 1
        return out if side == "U" else -out
    back = 1 if to_lo < 0 else -1                             # outside: back towards it
    return back if side == "D" else -back


def favourite(c, py, lo, hi, S, ask_yes, ask_no, tick, ctx):
    """reports/163, paper: the cheaper favourites. Any side offered in [day_fav_min, ask_lo) at least day_fav_edge after the fee below its
    chance by history; no z rule, the Binance guards of decide_range on its own losing direction. (signal, ctx) or None."""
    if abs(ctx["mv1"]) > c.jump_bp:
        return None
    for side, ask, fair in (("U", ask_yes, py), ("D", ask_no, 1.0 - py)):
        if not ask or not c.day_fav_min - 1e-9 <= ask[0] < c.ask_lo - 1e-9:
            continue
        cap = price_cap(fair, c.day_fav_edge, c.day_fav_min, c.ask_lo - 0.001)
        send = round(tick_floor(cap, 0.001 if fine_tick_ok(ask[0], tick) else 0.01), 3) if cap else 0.0
        if ask[0] > send + 1e-9:
            continue
        bad = bad_way(lo, hi, side, S)
        if bad * ctx["mv1"] > c.adv1_bp or bad * ctx["mv3"] > c.adv3_bp:
            continue
        a, lv = ask[0], levels_of(lo, hi, side, S)
        return ({"side": side, "p": round(fair, 6), "ask": a, "z": ctx["z"], "limit": cap, "send": send, "fine": True, "levels": lv},
                {**{k: v for k, v in ctx.items() if k != "why"}, "side": side, "ask": a, "ask_sz": ask[1], "fair": round(fair, 5), "limit": cap,
                 "edge": round(fair - a - FEE_RATE * a * (1 - a), 5), "fav": True})
    return None


def decide_day(c, table, end, lo, hi, now_ms_, S, sigma, bn_1s, bn_3s, ask_yes, ask_no, tick):
    """decide_range (c.z_min = the family's day_z) plus the chance by history. Returns (signal or None, ctx). signal["limit"] is the highest
    price that keeps day_edge on the 0.001 grid; "send" is the cap an order really carries (0.01 grid below 0.96)."""
    sig, ctx = decide_range(c, end, lo, hi, now_ms_, S, sigma, bn_1s, bn_3s, ask_yes, ask_no)
    if S:
        ctx["S"] = S
    if not sig and not (c.day_fav_min and "mv1" in ctx):
        return None, ctx
    tau = max(end - now_ms_ / 1000.0, 1.0)
    py = table.p_yes(lo, hi, S, sigma, tau)
    fav = favourite(c, py, lo, hi, S, ask_yes, ask_no, tick, ctx) if c.day_fav_min else None
    if fav or not sig:
        return fav if fav else (None, ctx)
    fair = py if sig["side"] == "U" else 1.0 - py
    ask = sig["ask"]
    cap = price_cap(fair, c.day_edge, c.a_min, c.a_max)
    send = round(tick_floor(cap, 0.001 if fine_tick_ok(ask, tick) else 0.01), 3) if cap else 0.0
    ctx.update(fair=round(fair, 5), limit=cap, edge=round(fair - ask - FEE_RATE * ask * (1 - ask), 5))
    if fair < c.day_p_min:
        return None, {**ctx, "why": "p_min"}
    if ask > send + 1e-9:
        return None, {**ctx, "why": "edge"}
    return {**sig, "p": round(fair, 6), "limit": cap, "send": send, "fine": True, "levels": levels_of(lo, hi, sig["side"], S)}, ctx


# ------------------------------------------------------------------------------------------------ live broker
class DailyLiveTaker(LiveTaker):
    """The live FAK taker with the fee of these markets (rate 0.01, not the 0.07 of the 5m / 15m ones). The SDK picks the neg-risk contract of a
    range market by itself."""
    nr_ok = True                                 # False: the range family is off (start)

    async def start(self):
        ok = await super().start()
        self.nr_ok = await self.neg_risk_allowed()
        return ok

    async def neg_risk_allowed(self):
        """Read-only, once at the start. The range markets are paid through the exchange's second (neg-risk) contract, "above K" through the first, the
        one every other live bot uses. If the wallet never let the second one take its dollars, each range order would be refused and each refusal, an
        unknown answer, would keep its $10 of the budget reserved to the end of the day: the family is left out then. False only when the exchange
        itself reports a zero for that contract; giving the approval belongs to the wallet owner."""
        try:
            from polymarket.environments import PRODUCTION
            bal = await self.b.client.get_balance_allowance(asset_type="COLLATERAL")
            have = {str(k).lower(): int(v) for k, v in (bal.allowances or {}).items()}
            got = have.get(PRODUCTION._config.neg_risk_exchange.lower())
        except Exception as e:  # noqa: BLE001
            self.b.log("nr_allowance", state="unknown", err=type(e).__name__)
            return True
        state = "unknown" if got is None else "ok" if got > 0 else "none"
        self.b.log("nr_allowance", state=state, contracts=len(have))
        if state == "none":
            self.b.log("nr_off")
        return state != "none"

    async def buy(self, token, key, side, limit, shares, *, before_post=None):
        px, got, _ = await super().buy(token, key, side, limit, shares, before_post=before_post)
        return px, got, got * fee_per_share(px, FEE_RATE) if got else 0.0


# ------------------------------------------------------------------------------------------------ bot
class DailyBot(AboveBot):
    """lock.zone = "daily" (module doc). Paper and, with the strict caps of load_lock_config, live."""

    def __init__(self, cfg, journal, broker=None):
        live = cfg.execution.mode == "live"
        if broker is None and live:
            broker = DailyLiveTaker(cfg.risk.max_usd_per_entry, journal)
        super().__init__(cfg, journal, broker=broker)          # paper (broker None): AboveBot takes AbovePaperTaker, fee 0.01
        self.table = DayTable(cfg.lock.day_table)
        if self.table.sigma_kind != cfg.lock.day_sigma:
            raise ValueError(f"{cfg.lock.day_table} was built with sigma '{self.table.sigma_kind}', the config says '{cfg.lock.day_sigma}'")
        self.rules = {m: replace(cfg.lock, z_min=float(z)) for m, z in cfg.lock.day_z.items()}
        self.minutes = {}          # day_sigma "geo": asset -> {open of a minute: close}, the last 7 days
        self.flying = {}           # window key -> the levels of an order in flight or of one whose answer is unknown

    # ---------------------------------------------------------------- sigma
    async def slow_sigma_loop(self):
        """The sigma of the table: max(60 s returns of 6 h, 0.87 x those of the last hour). AboveBot.sigma adds the bot's own 1 s returns.
        day_sigma "geo": the geometric mean over 1 h .. 7 days instead, from the minutes kept in self.minutes."""
        while self.alive():
            for a in self.cfg.lock.assets:
                try:
                    if self.cfg.lock.day_sigma:
                        s = await asyncio.to_thread(self._geo_now, a)
                    else:
                        s = table_sigma(await asyncio.to_thread(fetch_minute_closes, a, 361))
                    if s:
                        self.slow[a] = (s, time.time())
                except Exception as e:  # noqa: BLE001
                    log.warning("minute klines %s: %s", a, e)
            await asyncio.sleep(60)

    def _geo_now(self, a):
        """In a thread: the missing closed minutes, then the sigma. None when the newest closed minute is more than 4 minutes old."""
        h, now = self.minutes.setdefault(a, {}), time.time()
        first = int(now) // 60 * 60 - 60 * (GEO_MIN[-1] + 2)
        h.update(fetch_minutes(a, max(max(h) + 60, first) if h else first, now))
        for t in [t for t in h if t < first]:
            del h[t]
        return geo_sigma(h) if h and now - max(h) <= 300 else None

    def sigma(self, asset, now=None):
        """day_sigma "geo": exactly the table's sigma, without the 1 s returns of the last hour (they are not in the table)."""
        if not self.cfg.lock.day_sigma:
            return super().sigma(asset, now)
        s = self.slow.get(asset)
        return s[0] if s and (now or time.time()) - s[1] <= SLOW_MAX_AGE_S else None

    # ---------------------------------------------------------------- state
    def _save_state(self):
        p = self._state_path()
        if not p:
            return
        d = self._risk_snapshot()                    # with "duration" and the unconfirmed orders (AboveBot, paper only, leaves them out)
        d["hsigma"] = {a: {**o.to_dict(), "saved": time.time()} for a, o in self.hsig.items() if o.last_sec is not None}
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w") as f:
            f.write(json.dumps(d))
        os.replace(tmp, p)

    def _check_history(self):
        """Live: the limits count from the state file, so a lost file must not start a fresh allowance. The first start of all leaves a marker
        next to it; a missing file with the marker present refuses to start (a human looks)."""
        p = self._state_path()
        mark = p + ".born"
        if os.path.isfile(p):
            if not os.path.exists(mark):
                with open(mark, "w") as f:
                    f.write(self.today() + "\n")
            return
        if os.path.exists(mark):
            raise RuntimeError("missing live risk history; refusing to reset the cumulative allowance")
        self._save_state()
        with open(mark, "w") as f:
            f.write(self.today() + "\n")

    # ---------------------------------------------------------------- discovery
    def _tradable(self, m):
        """The end must be 12:00 New York time and the fee the one the rule counts with (live: known)."""
        fee = m["fee_rate"]
        if fee is None:
            fee_ok = self.cfg.execution.mode != "live"
        else:
            try:
                fee_ok = float(fee) <= FEE_RATE + 1e-9
            except (TypeError, ValueError):
                fee_ok = False
        return fee_ok and updown_start(m["end"], DAY) == m["end"]

    def _add_markets(self, asset, markets, market="range"):
        if market == "range" and not getattr(self.broker, "nr_ok", True):
            return
        for m in markets:
            if m["closed"] or not m["accepting"] or not m["end"] or not self._tradable(m):
                continue
            self.meta[day_key(market, asset, m["lo"], m["hi"], m["end"] - DAY)] = {**m, "market": market}

    async def _discover_event(self, market, asset, slug, now):
        parse = KINDS[market][1]
        ms = [m for m in parse(await asyncio.to_thread(fetch_event, slug)) if m["end"] and m["end"] > now]
        if not ms:
            return
        self._add_markets(asset, ms, market)
        seen = [sorted([m["lo"], None if math.isinf(m["hi"]) else m["hi"]] for m in ms), sum(1 for m in ms if not self._tradable(m))]
        if self.event_ks.get(slug) != seen:                 # journalled when the list changes
            self.event_ks[slug] = seen
            self.j.log("day_event", slug=slug, market=market, end=ms[0]["end"], buckets=seen[0], fee_rate=ms[0]["fee_rate"],
                       tick=ms[0]["tick"], refused=seen[1])

    async def discover_loop(self):
        c = self.cfg.lock
        while self.alive():
            now = time.time()
            for a in c.assets:
                for market in self.rules:
                    for d in (0, 1):                        # the events of today and tomorrow (UTC dates)
                        slug = KINDS[market][0](a, now + d * DAY)
                        if now - self.events_t.get(slug, -1e18) < EVENT_REFRESH_S:
                            continue
                        self.events_t[slug] = now
                        try:
                            await self._discover_event(market, a, slug, now)
                        except Exception as ex:  # noqa: BLE001
                            log.warning("discover %s: %s", slug, ex)
                            self.events_t[slug] = now - EVENT_REFRESH_S + 60      # try again in a minute
            self._sync_windows(now)
            for f in self.feeds.values():
                await f.sync()
            await asyncio.sleep(5)

    def _sync_windows(self, now):
        """Books only from a minute before the zone to the end (of the zone, when that comes long before the end of the market)."""
        c = self.cfg.lock
        until = min(305, c.rel_hi + 120)
        for key, m in list(self.meta.items()):
            rel = now - (m["end"] - 300)
            if c.rel_lo - 60 <= rel < until and key not in self.st.windows:
                asset = parse_day_key(key)[1]
                self.st.add_window(DayWindow(asset=asset, start=m["end"] - DAY, slug=m["slug"], condition_id=m["condition_id"],
                                             token_up=m["token_yes"], token_down=m["token_no"], end=m["end"], tick=m["tick"],
                                             min_size=m["min_size"], market=m["market"], lo=m["lo"], hi=m["hi"]))
            if rel >= until and key in self.st.windows:
                self.st.drop_window(key)
            if rel > 900 and key not in self.entries and key not in self._unconfirmed:
                self.meta.pop(key, None)
                self.next_try.pop(key, None)
                self.last_why.pop(key, None)
        for s in [s for s, t in self.events_t.items() if now - t > 2 * DAY]:
            del self.events_t[s]
            self.event_ks.pop(s, None)

    # ---------------------------------------------------------------- decisions
    def _signal(self, w, now):
        px = self.st.prices[w.asset]
        age = now - px.bn_last_rx
        if age > self.cfg.lock.bn_max_age_ms:
            return None, {"why": "bn_stale", "market": w.market}
        sig, ctx = decide_day(self.rules[w.market], self.table, w.end, w.lo, w.hi, now, px.bn_mid(), self.sigma(w.asset, now / 1000),
                              px.bn_mid_at(now - 1000), px.bn_mid_at(now - 3000), self._book_ask(w.token_up), self._book_ask(w.token_down),
                              w.tick)
        ctx.update(market=w.market, bn_age_ms=age)
        return sig, ctx

    def used_levels(self):
        """{(start, asset, level, losing direction)} of every open position, order in flight and order whose answer is unknown."""
        out = set()

        def add(key, levels):
            _, a, lo, hi, start = parse_day_key(key)
            out.update((start, a, float(x), int(d)) for x, d in levels or all_levels(lo, hi))
        for key, es in self.entries.items():
            for e in es:
                add(key, e.get("levels"))
        for key in set(self.flying) | set(self._unconfirmed) | set(self.pending):
            add(key, self.flying.get(key))
        return out

    async def decide_once(self, now):
        c, r = self.cfg.lock, self.cfg.risk
        for k in [k for k in self.pending if k not in self.busy and self.end_of(k) * 1000 <= now]:
            self.pending.pop(k, None)
        for k in tuple(self._unconfirmed):
            if k not in self.busy and not self._keep_reserve(k, now / 1000):
                self._unconfirmed.pop(k, None)
        ok, why_risk = self.can_enter()
        cands = []
        for key, w in list(self.st.windows.items()):
            rel = now / 1000 - self.anchor(w.start)
            if not (c.rel_lo <= rel <= c.rel_hi) or w.market not in self.rules:
                continue
            if key in self.busy or self.entries.get(key) or now < self.next_try.get(key, 0):
                continue
            sig, ctx = self._signal(w, now)
            if not sig:
                self._why(key, ctx.get("why"), ctx)
                continue
            self.stats["signals"] += 1
            if not ok:
                self._why(key, "risk:" + why_risk, ctx)
                continue
            cands.append((ctx["edge"], w, sig, ctx))
        if not cands:
            return
        used = self.used_levels()
        for _, w, sig, ctx in sorted(cands, key=lambda x: -x[0]):              # the best price against its chance first
            mine = {(w.start, w.asset, float(x), int(d)) for x, d in sig["levels"]}
            if mine & used:
                self._why(w.key, "level", ctx)                                 # the same bet is already held (one bet a price level)
                continue
            shares = min(c.shares, math.floor(r.max_usd_per_entry / sig["send"]))
            need = shares * sig["send"]
            if shares < 5 or (r.max_open_entries and self.open_windows() + len(self.pending) >= r.max_open_entries) or \
                    self.open_cost() + sum(self.pending.values()) + need > r.max_open_usd + 1e-9:
                self.stats["skipped_risk"] += 1
                self._why(w.key, "risk:max_open", ctx)
                continue
            used |= mine
            self.busy.add(w.key)
            self.pending[w.key] = need
            self.flying[w.key] = sig["levels"]
            t = asyncio.get_running_loop().create_task(self._execute(w, sig, shares, {**ctx, "t_dec": now}))
            self._bg.add(t)
            t.add_done_callback(self._bg.discard)

    def _recheck_buy(self, w, sig, limit, ctx):
        """Live, right before the order is posted: the same rule on the newest prices. It can only stop the order, never widen its cap."""
        if self.st.windows.get(w.key) is not w:
            return "signal:window_gone"
        fresh, info = self._signal(w, now_ms())
        if not fresh:
            return "signal:" + str(info.get("why"))
        ctx.update(verified_p=fresh["p"], verified_ask=fresh["ask"], verified_limit=fresh["limit"])
        if fresh["side"] != sig["side"]:
            return "signal:side"
        if limit > fresh["limit"] + 1e-9 or fresh["ask"] > limit + 1e-9:
            return "signal:limit"
        return None

    async def _execute(self, w, sig, shares, ctx, *, verify_signal=True):
        key, n0 = w.key, len(self.entries.get(w.key, []))
        try:
            await LockBot._execute(self, w, sig, shares, ctx, verify_signal=verify_signal)
            es = self.entries.get(key, [])
            if len(es) > n0:
                es[-1]["levels"] = sig["levels"]
                self._save_state()
        finally:
            if key not in self._unconfirmed:
                self.flying.pop(key, None)            # an order whose answer never came keeps its levels (and its money) reserved

    # ---------------------------------------------------------------- settlement
    def _provisional_close(self, key, close):
        """Our result from the resolving Binance close, minutes before Gamma: a loss counts at once and the entry stops counting as open risk."""
        if key in self.risk["provisional"] or key in self.risk["settled"]:
            return
        market, _, lo, hi, _ = parse_day_key(key)
        yes = is_yes(market, close, lo, hi)
        pnl = sum(((e["shares"] if (e["side"] == "U") == yes else 0.0) - e["cost"] - e["fee"]) for e in self.entries.get(key, []))
        self.risk["provisional"][key] = round(pnl, 6)
        self.j.log("provisional", key=key, winner="Up" if yes else "Down", pnl=round(pnl, 4), close=close, lo=lo,
                   hi=None if math.isinf(hi) else hi)
        self._save_state()

    def _settle_markets(self, keys, markets):
        def same(a, b):
            return a == b or abs(a - b) <= 1e-9 * max(1.0, abs(b))
        for key in keys:
            _, _, lo, hi, _ = parse_day_key(key)
            m = next((m for m in markets if same(m["lo"], lo) and same(m["hi"], hi)), None)
            if m and m["winner"] and key in self.entries:
                self._settle(key, "Up" if m["winner"] == "Yes" else "Down")         # U = Yes, D = No

    async def settle_loop(self):
        while self.alive():
            now = time.time()
            by_event = {}
            for key in list(self.entries):
                market, a, _, _, start = parse_day_key(key)
                end = start + DAY
                if now < end + 3:
                    continue
                if key not in self.risk["provisional"] and now - self.prov_t.get(key, 0) >= 20:
                    self.prov_t[key] = now
                    try:
                        close = await asyncio.to_thread(fetch_resolution_close, a, end)
                        if close is not None:
                            self._provisional_close(key, close)
                    except Exception as ex:  # noqa: BLE001
                        log.warning("resolution close %s: %s", key, ex)
                if now < end + 60:
                    continue
                if now > end + SETTLE_GIVE_UP_S and key not in self.timeouts:
                    self.timeouts.add(key)
                    self.j.log("settle_timeout", key=key)
                by_event.setdefault((market, KINDS[market][0](a, end)), []).append(key)
            for (market, slug), keys in by_event.items():
                if now - self.gamma_t.get(slug, -1e18) < GAMMA_POLL_S:
                    continue
                self.gamma_t[slug] = now
                try:
                    self._settle_markets(keys, KINDS[market][1](await asyncio.to_thread(fetch_event, slug)))
                except Exception as ex:  # noqa: BLE001
                    log.warning("settle %s: %s", slug, ex)
            await asyncio.sleep(10)

    # ---------------------------------------------------------------- run
    async def run(self):
        if self.cfg.execution.mode == "live":
            self._check_history()
            self._accept_restart()
        try:
            await super().run()
        finally:
            t0 = time.time()
            while self.busy and time.time() - t0 < STOP_WAIT_S:      # the answer of an order in flight belongs into the state file
                await asyncio.sleep(0.1)
            self._save_state()
