"""The hourly ladders "Bitcoin / Ethereum above K at <hour> New York time" priced by history ("Часовой порог", reports/164): PAPER only.
lock.zone = "hour", scripts/run_lock.py -> HourBot.

Every hour Polymarket opens, per coin, 16-20 markets "Bitcoin above 48,800 on December 23, 3PM ET?" (BTC strikes $200 apart, ETH $10; listed 110 min
before the end): Yes iff the Binance candle that closes at that full hour closes ABOVE K (73 080 of 73 080 markets of 29 Sep - 22 Dec agree with the
last Binance price before the end). Fee rate 0.01, not neg-risk, at least 5 shares. A taker order is held 150 ms (`itode`, as on the 5m / 15m
markets, where our live orders took ~230 ms: paper_exec_ms 300). No Chainlink price is needed.

Rule: the chance of "Yes" by three years of Binance history (config/hourly_tables.npz, reports/164_tools/build_hour_table.py: the distribution of the
move until the full hour in units of sigma * sqrt(seconds left), by minutes left and by kind of hour). Buy the side whose ask stands at least
lock.fair_edge (3 c) after the fee below its chance, asks between a_min and a_max (0.20-0.79) only, and hold it to the end; up to `shares` a market in
at most max_entries_per_window orders, never the other side of a strike already held.

Evidence (public taker trades of 19 Mar - 23 Dec 2026, none of them in the table; the first such buy of every market side, so an upper bound: somebody
else took it): 0.20-0.80 at >= 3 c: 4453 buys of 193 days +5.3 c a share (t 6.9) and 3029 buys of the last 86 days +3.5 c (t 3.9), the same with a Binance price
38 or 68 s old (+3.3 c): a better valuation, not a faster price. What a tape cannot show: whether such an ask still stands when our order comes. The
paper bot measures it (quote_trace: the book 0.1 / 0.3 / 0.8 s after the decision) and what the market says later (hour_mark: 10 s .. 15 min).

Keys "btc@48800-<start>", start = end - 3600; U = Yes, D = No."""
import asyncio
import logging
import math
import time
from bisect import bisect_right
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np

from ..gamma import fetch_event
from . import quote_trace
from .above import (AboveBot, AboveWindow, COIN_NAME, EVENT_REFRESH_S, FEE_RATE, GAMMA_POLL_S, MONTHS, SETTLE_GIVE_UP_S, SLOW_MAX_AGE_S, above_key,
                    fetch_minute_closes, fetch_resolution_close, parse_above_event, parse_key)
from .daily import table_sigma
from .state import now_ms

log = logging.getLogger("pmbot.hours")

HOUR = 3600
HOUR_ASSETS = ("btc", "eth")          # the coins with hourly ladders (series 11372, 11373)
US_HOURS = (8, 9, 10)                 # hours starting then in New York move 1.5-2 times as far (US data, the stock market's open)
MIN_SHARES = 5                        # the exchange's minimum order
MARK_S = (10, 60, 300, 900)           # hour_mark: our side's book this long after a fill
_NY = ZoneInfo("America/New_York")


# ------------------------------------------------------------------------------------------------ markets
def hour_slug(asset, end):
    """'bitcoin-above-on-december-23-2026-3pm-et' = the ladder that ends at 15:00 New York time."""
    t = datetime.fromtimestamp(int(end), _NY)
    return (f"{COIN_NAME[asset]}-above-on-{MONTHS[t.month - 1]}-{t.day}-{t.year}-{t.hour % 12 or 12}"
            f"{'am' if t.hour < 12 else 'pm'}-et")


def us_hour(end):
    return datetime.fromtimestamp(int(end) - HOUR, _NY).hour in US_HOURS


# ------------------------------------------------------------------------------------------------ the chance by history
class HourTable:
    """P(standardised move until the full hour <= z) by minutes left and kind of hour, linear in z and in the logarithm of the time left."""

    def __init__(self, path):
        with np.load(path) as d:
            x, nodes, cdf = d["x"].astype(float), d["nodes"].astype(float), d["cdf"].astype(float)
        if cdf.shape != (2, len(nodes), len(x)) or (np.diff(cdf, axis=2) < 0).any() or (np.diff(x) <= 0).any() or (np.diff(nodes) >= 0).any() or \
                nodes[-1] <= 0 or not (0 <= cdf).all() or not (cdf <= 1).all():
            raise ValueError(f"damaged probability table: {path}")
        self.x0, self.dx, self.n = float(x[0]), float(x[1] - x[0]), len(x)
        if np.abs(np.diff(x) - self.dx).max() > 1e-6:
            raise ValueError(f"the table needs an even grid: {path}")
        self.logs = [math.log(60 * m) for m in nodes[::-1]]                       # ascending
        self.rows = [[cdf[u, i].tolist() for i in range(len(nodes) - 1, -1, -1)] for u in (0, 1)]

    def _at(self, row, z):
        k = (z - self.x0) / self.dx
        if k <= 0:
            return row[0]
        if k >= self.n - 1:
            return row[-1]
        i = int(k)
        return row[i] + (row[i + 1] - row[i]) * (k - i)

    def cdf(self, z, tau, us):
        lt, rows = math.log(max(tau, 1.0)), self.rows[1 if us else 0]
        if lt <= self.logs[0]:
            return self._at(rows[0], z)
        if lt >= self.logs[-1]:
            return self._at(rows[-1], z)
        j = bisect_right(self.logs, lt) - 1
        w = (lt - self.logs[j]) / (self.logs[j + 1] - self.logs[j])
        return self._at(rows[j], z) * (1 - w) + self._at(rows[j + 1], z) * w

    def p_yes(self, K, S, sigma, tau, us):
        """The chance that the hour closes above K, with S = the price now and tau = seconds left."""
        return 1.0 - self.cdf(math.log(K / S) / (sigma * math.sqrt(tau)), tau, us)


def cap_of(fair, edge, lo, hi, rate=FEE_RATE):
    """The highest price on the 0.01 grid in [lo, hi] at which a share still costs `edge` less than its chance after the fee; 0 = none."""
    k = min(round(hi * 100), math.floor((fair - edge) * 100 + 1e-9))
    while k >= round(lo * 100):
        p = k / 100
        if fair - p - rate * p * (1 - p) >= edge - 1e-12:
            return p
        k -= 1
    return 0.0


def decide_hour(c, table, end, K, us, now_ms_, S, sigma, ask_yes, ask_no, held=None):
    """The rule for one strike. held = the side already bought there ("U" / "D"), the other one is never bought. Returns (signal or None, ctx,
    {"U": cap, "D": cap}): the caps are the prices up to which each side would be bought now (a cheaper ask wakes the decision loop)."""
    now_s = now_ms_ / 1000.0
    rel = now_s - (end - 300)
    ctx = {"rel": round(rel, 2), "K": K}
    if not c.rel_lo <= rel <= c.rel_hi:
        return None, {**ctx, "why": "time"}, {}
    if not sigma:
        return None, {**ctx, "why": "no_sigma"}, {}
    if not S:
        return None, {**ctx, "why": "no_binance"}, {}
    tau = max(end - now_s, 1.0)
    py = table.p_yes(K, S, sigma, tau, us)
    ctx.update(S=S, z=round(math.log(S / K) / (sigma * math.sqrt(tau)), 3), tau=round(tau, 1), sigma_bp=round(sigma * 1e4, 4), us=us)
    caps, best = {}, None
    for side, ask, fair in (("U", ask_yes, py), ("D", ask_no, 1.0 - py)):
        if held and side != held:
            continue
        caps[side] = cap = cap_of(fair, c.fair_edge, c.a_min, c.a_max)
        if not ask:
            continue
        a = ask[0]
        e = fair - a - FEE_RATE * a * (1 - a)
        if best is None or e > best[0]:
            best = (e, side, ask, fair, cap)
    if best is None:
        return None, {**ctx, "why": "no_ask"}, caps
    e, side, ask, fair, cap = best
    ctx.update(side=side, ask=ask[0], ask_sz=ask[1], fair=round(fair, 5), edge=round(e, 5), limit=cap)
    if e < c.fair_edge - 1e-12:
        return None, {**ctx, "why": "edge"}, caps
    if not c.a_min - 1e-9 <= ask[0] <= c.a_max + 1e-9:
        return None, {**ctx, "why": "price"}, caps
    if ask[0] > cap + 1e-9:                                           # an ask off the 0.01 grid just above the cap
        return None, {**ctx, "why": "edge"}, caps
    return {"side": side, "p": round(fair, 6), "ask": ask[0], "z": ctx["z"], "limit": cap}, ctx, caps


# ------------------------------------------------------------------------------------------------ bot
class HourWindow(AboveWindow):
    """One strike of one hour (key and sides as AboveWindow)."""


class HourBot(AboveBot):
    """lock.zone = "hour" (module doc). Paper only (load_lock_config refuses live). From AboveBot: the 6 h sigma, the paper taker with the 0.01 fee,
    the pause between two orders of a market, results (Yes iff close > K), status and run."""

    def __init__(self, cfg, journal, broker=None):
        super().__init__(cfg, journal, broker=broker)
        self.table = HourTable(cfg.lock.day_table)
        self._wake = asyncio.Event()                                     # a cheap ask wakes the decision loop at once (LockBot._on_book, _caps)
        self.st.on_book = self._on_book
        self.marks = {}                                                  # window key -> fills whose hour_mark tasks were started

    def sigma(self, asset, now=None):
        """Only the sigma the table was built with (60 s returns of 6 h, 0.87 x those of the last hour); None when it is older than 10 min."""
        s = self.slow.get(asset)
        return s[0] if s and (now or time.time()) - s[1] <= SLOW_MAX_AGE_S else None

    async def slow_sigma_loop(self):
        while self.alive():
            for a in self.cfg.lock.assets:
                try:
                    s = table_sigma(await asyncio.to_thread(fetch_minute_closes, a, 361))
                    if s:
                        self.slow[a] = (s, time.time())
                except Exception as e:  # noqa: BLE001
                    log.warning("minute klines %s: %s", a, e)
            await asyncio.sleep(60)

    # ---------------------------------------------------------------- discovery
    @staticmethod
    def ends(now):
        """The ends of the ladders to know about: the running hour's and, in its last 15 min, the next one's."""
        e = (int(now) // HOUR + 1) * HOUR
        return [e, e + HOUR] if e - now < 900 else [e]

    def _tradable(self, m):
        try:
            return m["end"] % HOUR == 0 and (m["fee_rate"] is None or float(m["fee_rate"]) <= FEE_RATE + 1e-9)
        except (TypeError, ValueError):
            return False

    def _add_markets(self, asset, markets):
        for m in markets:
            if not m["closed"] and m["accepting"] and m["end"] and self._tradable(m):
                self.meta[above_key(asset, m["k"], m["end"] - HOUR)] = m

    async def _discover_event(self, asset, slug, now):
        ms = [m for m in parse_above_event(await asyncio.to_thread(fetch_event, slug)) if m["end"] and m["end"] > now]
        if not ms:
            return False
        self._add_markets(asset, ms)
        seen = [sorted(m["k"] for m in ms), sum(1 for m in ms if not self._tradable(m))]
        if self.event_ks.get(slug) != seen:
            self.event_ks[slug] = seen
            self.j.log("hour_event", slug=slug, end=ms[0]["end"], strikes=seen[0], fee_rate=ms[0]["fee_rate"], refused=seen[1])
        return True

    async def discover_loop(self):
        while self.alive():
            now = time.time()
            for a in self.cfg.lock.assets:
                for end in self.ends(now):
                    slug = hour_slug(a, end)
                    if now - self.events_t.get(slug, -1e18) < EVENT_REFRESH_S:
                        continue
                    self.events_t[slug] = now
                    try:
                        found = await self._discover_event(a, slug, now)
                    except Exception as ex:  # noqa: BLE001
                        log.warning("discover %s: %s", slug, ex)
                        found = False
                    if not found:
                        self.events_t[slug] = now - EVENT_REFRESH_S + 30             # try again in half a minute
            self._sync_windows(now)
            for f in self.feeds.values():
                await f.sync()
            await asyncio.sleep(5)

    def _sync_windows(self, now):
        """Books only from a minute before the zone to the end."""
        c = self.cfg.lock
        for key, m in list(self.meta.items()):
            rel = now - (m["end"] - 300)
            if c.rel_lo - 60 <= rel < 305 and key not in self.st.windows:
                self.st.add_window(HourWindow(asset=parse_key(key)[0], start=m["end"] - HOUR, slug=m["slug"], condition_id=m["condition_id"],
                                              token_up=m["token_yes"], token_down=m["token_no"], end=m["end"], tick=m["tick"],
                                              min_size=m["min_size"], k=m["k"]))
            if rel >= 305 and key in self.st.windows:
                w = self.st.windows[key]
                self._caps.pop(w.token_up, None)
                self._caps.pop(w.token_down, None)
                self.st.drop_window(key)
            if rel > 900 and key not in self.entries:
                for d in (self.meta, self.next_try, self.last_why, self.marks):
                    d.pop(key, None)
        for s in [s for s, t in self.events_t.items() if now - t > 6 * HOUR]:
            del self.events_t[s]
            self.event_ks.pop(s, None)

    # ---------------------------------------------------------------- decisions
    def _signal(self, w, now, held=None):
        px = self.st.prices[w.asset]
        age = now - px.bn_last_rx
        if age > self.cfg.lock.bn_max_age_ms:
            return None, {"why": "bn_stale"}, {}
        us = getattr(w, "us", None)
        if us is None:
            us = w.us = us_hour(w.end)
        sig, ctx, caps = decide_hour(self.cfg.lock, self.table, w.end, w.k, us, now, px.bn_mid(), self.sigma(w.asset, now / 1000),
                                     self._book_ask(w.token_up), self._book_ask(w.token_down), held)
        ctx["bn_age_ms"] = age
        return sig, ctx, caps

    async def decide_once(self, now):
        c, r = self.cfg.lock, self.cfg.risk
        ok, why_risk = self.can_enter()
        cands = []
        for key, w in list(self.st.windows.items()):
            self._caps.pop(w.token_up, None)
            self._caps.pop(w.token_down, None)
            rel = now / 1000 - self.anchor(w.start)
            if not c.rel_lo <= rel <= c.rel_hi or key in self.busy or now < self.next_try.get(key, 0):
                continue
            es = self.entries.get(key) or []
            left = math.floor(c.shares - sum(e["shares"] for e in es) + 1e-6)
            if left < MIN_SHARES or len(es) >= c.max_entries_per_window:
                continue
            sig, ctx, caps = self._signal(w, now, es[0]["side"] if es else None)
            if ok:
                for side, tok in (("U", w.token_up), ("D", w.token_down)):
                    if caps.get(side):
                        self._caps[tok] = caps[side]
            if not sig:
                self._why(key, ctx.get("why"), ctx if ctx.get("why") != "edge" else None)      # "edge" is the normal state: not journalled
                continue
            self.stats["signals"] += 1
            b = self.st.books.get(w.token_up if sig["side"] == "U" else w.token_down)
            ctx["bid"] = max(b.bids) if b and b.bids else None         # how wide the book is: the exam compares narrow and wide ones
            if not ok:
                self._why(key, "risk:" + why_risk, ctx)
                continue
            cands.append((ctx["edge"], w, sig, left, ctx))
        for _, w, sig, left, ctx in sorted(cands, key=lambda x: -x[0]):                          # the largest margin first
            shares = min(left, math.floor(r.max_usd_per_entry / sig["limit"] + 1e-9))
            need = shares * sig["limit"]
            if shares < MIN_SHARES or self.open_cost() + sum(self.pending.values()) + need > r.max_open_usd + 1e-9:
                self.stats["skipped_risk"] += 1
                self._why(w.key, "risk:max_open", ctx)
                continue
            self.busy.add(w.key)
            self.pending[w.key] = need
            quote_trace.watch(self.st, self.j, w, sig["side"], now)
            t = asyncio.get_running_loop().create_task(self._execute(w, sig, shares, {**ctx, "t_dec": now, "wake": self._cause}))
            self._bg.add(t)
            t.add_done_callback(self._bg.discard)

    async def _execute(self, w, sig, shares, ctx):
        n0 = len(self.entries.get(w.key, []))
        await super()._execute(w, sig, shares, ctx)
        es = self.entries.get(w.key, [])
        if len(es) > n0:
            t = asyncio.get_running_loop().create_task(self._mark(w, sig["side"], es[-1]["price"], es[-1]["shares"]))
            self._bg.add(t)
            t.add_done_callback(self._bg.discard)

    async def _mark(self, w, side, price, shares):
        """What the market pays for our side later (hour_mark): a verdict on the price long before hundreds of outcomes are in."""
        t0, token = time.time(), w.token_up if side == "U" else w.token_down
        for off in MARK_S:
            if t0 + off > w.end - 5:
                return
            await asyncio.sleep(max(0.0, t0 + off - time.time()))
            b, now = self.st.books.get(token), now_ms()
            px, sg = self.st.prices[w.asset].bn_mid(), self.sigma(w.asset)
            if not b or not b.bids or not b.asks or not px or not sg:
                continue
            py = self.table.p_yes(w.k, px, sg, max(w.end - now / 1000, 1.0), us_hour(w.end))
            self.j.log("hour_mark", key=w.key, side=side, off=off, price=price, shares=shares, bid=max(b.bids), ask=min(b.asks),
                       fair=round(py if side == "U" else 1 - py, 5))

    # ---------------------------------------------------------------- settlement
    async def settle_loop(self):
        while self.alive():
            now = time.time()
            by_slug = {}
            for key in list(self.entries):
                a, _, start = parse_key(key)
                end = start + HOUR
                if now < end + 3:
                    continue
                if key not in self.risk["provisional"] and now - self.prov_t.get(key, 0) >= 20:
                    self.prov_t[key] = now
                    try:
                        close = await asyncio.to_thread(fetch_resolution_close, a, end)
                        if close is not None:
                            self._provisional_close(key, close)                                 # Yes iff close > K
                    except Exception as ex:  # noqa: BLE001
                        log.warning("resolution close %s: %s", key, ex)
                if now < end + 60:
                    continue
                if now > end + SETTLE_GIVE_UP_S and key not in self.timeouts:
                    self.timeouts.add(key)
                    self.j.log("settle_timeout", key=key)
                by_slug.setdefault(hour_slug(a, end), []).append(key)
            for slug, keys in by_slug.items():
                if now - self.gamma_t.get(slug, -1e18) < GAMMA_POLL_S:
                    continue
                self.gamma_t[slug] = now
                try:
                    self._settle_markets(keys, parse_above_event(await asyncio.to_thread(fetch_event, slug)))
                except Exception as ex:  # noqa: BLE001
                    log.warning("settle %s: %s", slug, ex)
            await asyncio.sleep(5)
