"""The hourly ladders "Bitcoin / Ethereum above K at <hour> New York time" priced by history ("Часовой порог", reports/164). lock.zone = "hour",
scripts/run_lock.py -> HourBot. Paper; real money only inside the caps of lock._check_hour (section 7), started on the owner's word alone.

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
import os
import time
from bisect import bisect_right
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np

from ..fees import fee_per_share
from ..gamma import fetch_event
from . import quote_trace
from .above import (AboveBot, AboveWindow, COIN_NAME, EVENT_REFRESH_S, FEE_RATE, GAMMA_POLL_S, MONTHS, SETTLE_GIVE_UP_S, SLOW_MAX_AGE_S, above_key,
                    fetch_minute_closes, fetch_resolution_close, parse_above_event, parse_key)
from .daily import STOP_WAIT_S, DailyBot, DailyLiveTaker, table_sigma
from .day_budget import buy_reserve
from .lock import LiveTaker, LockBot
from .state import now_ms

log = logging.getLogger("pmbot.hours")

HOUR = 3600
HOUR_ASSETS = ("btc", "eth")          # the coins with hourly ladders (series 11372, 11373)
US_HOURS = (8, 9, 10)                 # hours starting then in New York move 1.5-2 times as far (US data, the stock market's open)
MIN_SHARES = 5                        # the exchange's minimum order
MARK_S = (10, 60, 300, 900)           # hour_mark: our side's book this long after a fill
PREWARM_S = 601                       # live: the exchange client forgets a market after 600 s (live.py prewarm), an hourly ladder is open for 55 min
UNKNOWN_EVERY_S = 30                  # live: how often an order without an answer is looked up in the exchange's list of our trades ...
UNKNOWN_WAIT_S = 90                   # ... from this long after it on (a trade is listed at once, the taker hold is 0.15 s)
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


# ------------------------------------------------------------------------------------------------ live broker
class HourLiveTaker(DailyLiveTaker):
    """The live FAK taker with the 0.01 fee. These ladders are paid through the exchange's first contract, so nothing is asked about the second one."""

    async def start(self):
        return await LiveTaker.start(self)

    async def bought(self, token, condition_id):
        """Read-only: (shares, dollars) of `token` this wallet bought as a taker by the exchange's own list of its trades, failed ones left out. No other
        bot of the wallet trades these ladders. An empty list is believed only if the wallet holds none of these shares either."""
        c, shares, usd = self.b.client, 0.0, 0.0
        async for t in c.list_account_trades(asset_id=token, market=condition_id, maker_address=str(c.wallet)).iter_items():
            if str(t.asset_id) == str(token) and (t.side, t.trader_side) == ("BUY", "TAKER") and t.status != "FAILED":
                q = float(t.size)
                q = q / 1e6 if q >= 1e5 else q                           # the docs show raw units of 1e-6 shares; no order of this bot is near either way
                shares += q
                usd += q * float(t.price)
        if not shares and (await self.balance_of(token))[0] > 0.01:
            raise ValueError("the wallet holds shares the list does not show")
        return shares, usd


# ------------------------------------------------------------------------------------------------ bot
class HourWindow(AboveWindow):
    """One strike of one hour (key and sides as AboveWindow)."""


class HourBot(AboveBot):
    """lock.zone = "hour" (module doc). From AboveBot: the 6 h sigma, the paper taker with the 0.01 fee, results (Yes iff close > K), status and run;
    from LockBot and DailyBot the live order path: the money is reserved in the state file before an order leaves, and the rule is asked once more on
    the newest prices right before it does."""
    _save_state = DailyBot._save_state               # with the window length and the orders without an answer
    _check_history = DailyBot._check_history

    def __init__(self, cfg, journal, broker=None):
        self.live = cfg.execution.mode == "live"
        if broker is None and self.live:
            broker = HourLiveTaker(cfg.risk.max_usd_per_entry, journal)
        super().__init__(cfg, journal, broker=broker)                    # paper (broker None): AboveBot takes AbovePaperTaker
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
        """The end must be a full hour and the fee the one the rule counts with (live: known)."""
        try:
            return m["end"] % HOUR == 0 and (not self.live if m["fee_rate"] is None else float(m["fee_rate"]) <= FEE_RATE + 1e-9)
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
            if rel > 900 and key not in self.entries and key not in self._unconfirmed:
                for d in (self.meta, self.next_try, self.last_why, self.marks):
                    d.pop(key, None)
        for s in [s for s, t in self.events_t.items() if now - t > 6 * HOUR]:
            del self.events_t[s]
            self.event_ks.pop(s, None)

    # ---------------------------------------------------------------- decisions
    def can_enter(self):
        ok, why = super().can_enter()
        return (False, "test_over") if ok and self.live and self._test_over() else (ok, why)

    def _test_over(self):
        """Live: the test costs at most risk.peer_loss_limit below its START. (A limit that trails the best day ends a rule with this much swing in
        26-88 % of the simulated months although its edge is real, reports/164 section 7.) When not even the cheapest order fits any more, nothing is
        bought until a human changes the config, and that is said once (capital_stop -> Telegram)."""
        r = self.cfg.risk
        if r.capital_limit:
            return False                                                 # a trailing limit is watched by LockBot._capital_alert
        total = math.fsum(v for d, v in self.risk["realized_by_day"].items() if d >= r.capital_since)
        if r.peer_loss_limit + total >= buy_reserve(MIN_SHARES, self.cfg.lock.a_min):
            return False
        if not getattr(self, "_capital_noted", False):
            self._capital_noted = True
            mark = os.path.join(os.path.dirname(r.state_file), f".capital_stop-{r.capital_since}-{r.peer_loss_limit:g}")
            if not os.path.exists(mark):
                self.j.log("capital_stop", limit=r.peer_loss_limit, since=r.capital_since, drawdown=round(-total, 2), basis="start")
                with open(mark, "w") as f:
                    f.write(self.today() + "\n")
        return True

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
        if sig and self.live:                                            # one order a market: not for a crumb of an offer
            b = self.st.books[w.token_up if sig["side"] == "U" else w.token_down]
            ctx["depth"] = round(math.fsum(q for px, q in b.asks.items() if px <= sig["limit"] + 1e-9), 2)
            if ctx["depth"] < MIN_SHARES:
                return None, {**ctx, "why": "thin"}, caps
        return sig, ctx, caps

    async def decide_once(self, now):
        c, r = self.cfg.lock, self.cfg.risk
        for k in [k for k in self.pending if k not in self.busy and self.end_of(k) * 1000 <= now]:
            self.pending.pop(k, None)                                    # an order without an answer: its hour is over (unknown_loop keeps asking)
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

    def _recheck_buy(self, w, sig, limit, ctx):
        """Live, right before the order is posted: the same rule on the newest prices. It can only stop the order, never widen its cap."""
        if self.st.windows.get(w.key) is not w:
            return "signal:window_gone"
        es = self.entries.get(w.key) or []
        fresh, info, _ = self._signal(w, now_ms(), es[0]["side"] if es else None)
        if not fresh:
            return "signal:" + str(info.get("why"))
        ctx.update(verified_p=fresh["p"], verified_ask=fresh["ask"], verified_limit=fresh["limit"])
        if fresh["side"] != sig["side"]:
            return "signal:side"
        return "signal:limit" if limit > fresh["limit"] + 1e-9 or fresh["ask"] > limit + 1e-9 else None

    async def _execute(self, w, sig, shares, ctx, *, verify_signal=True):
        n0 = len(self.entries.get(w.key, []))
        await LockBot._execute(self, w, sig, shares, ctx, verify_signal=verify_signal)
        es = self.entries.get(w.key, [])
        if len(es) > n0:
            self.next_try[w.key] = max(self.next_try.get(w.key, 0), now_ms() + int(self.cfg.lock.fair_gap_s * 1000))      # the next order here: later
            t = asyncio.get_running_loop().create_task(self._mark(w, sig["side"], es[-1]["price"], es[-1]["shares"]))
            self._bg.add(t)
            t.add_done_callback(self._bg.discard)

    def _others_ask(self, token):
        """The best ask without what the paper bot itself took: its purchase leaves the real book as it was, a real one would have emptied it."""
        tk = getattr(self.broker, "taken", {}).get(token) or {}
        left = [px for px, size in self.st.books[token].asks.items() if not (px in tk and abs(tk[px][0] - size) < 1e-9 and tk[px][1] >= size - 1e-6)]
        return min(left) if left else None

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
                       ask_net=self._others_ask(token), fair=round(py if side == "U" else 1 - py, 5))

    # ---------------------------------------------------------------- live upkeep
    async def prewarm_loop(self):
        """Live: keep every market of the zone in the exchange client's memory (one at a time, again once it forgot it after PREWARM_S), so that an order
        does not wait for the look-up."""
        due = {}
        while self.alive():
            for key, w in list(self.st.windows.items()):
                if time.time() < due.get(key, 0) or w.end - time.time() < 120:
                    continue
                ok = await self.broker.prewarm(w.token_up) is not None
                due[key] = time.time() + (PREWARM_S if ok else 30)
            for k in [k for k in due if k not in self.st.windows]:
                del due[k]
            await asyncio.sleep(1)

    async def unknown_loop(self):
        """Live: an order whose answer never came keeps its dollars reserved (LockBot). For a handful of orders a day that is the end of it; here, at
        dozens a day, every such order would take $1-4 out of the test for good (5 of ~100 live orders since 14 Dec, four of them while the exchange
        had halted trading). So the exchange's own list of our trades decides: bought = an ordinary position; nothing, twice in a row = the money is
        free again. The market gets no second order either way, and a list that cannot be read changes nothing."""
        seen, empty = {}, {}                                             # window key -> first seen by this process / how often nothing was found
        while self.alive():
            await asyncio.sleep(UNKNOWN_EVERY_S)
            for d in (seen, empty):
                for k in [k for k in d if k not in self._unconfirmed]:
                    del d[k]
            for key in [k for k in self._unconfirmed if k not in self.busy]:
                age = time.time() - seen.setdefault(key, time.time())
                if age < UNKNOWN_WAIT_S or age > 3600 and int(age / UNKNOWN_EVERY_S) % 20:         # after an hour without a clear answer: every 10 min
                    continue
                try:
                    if not await self._resolve_unknown(key, release=empty.get(key, 0) >= 1):
                        empty[key] = empty.get(key, 0) + 1
                except Exception as e:  # noqa: BLE001
                    log.warning("unknown order %s: %s", key, e)
                    self.j.log("unknown_check_error", key=key, err=type(e).__name__)

    async def _resolve_unknown(self, key, release=False):
        """Look the unanswered order of this market up. True = settled (bought, or nothing bought and `release`), False = nothing found yet."""
        m = self.meta.get(key)
        if not m:                                                        # a restart after the end: ask for the ladder again
            a, _, start = parse_key(key)
            ms = parse_above_event(await asyncio.to_thread(fetch_event, hour_slug(a, start + HOUR)))
            m = next((x for x in ms if above_key(a, x["k"], start) == key), None)
            if not m:
                raise LookupError("market not found")
        got = {s: await self.broker.bought(token, m["condition_id"]) for s, token in (("U", m["token_yes"]), ("D", m["token_no"]))}
        if key not in self._unconfirmed:
            return True
        new = []
        for side, (shares, usd) in got.items():
            have = [e for e in self.entries.get(key, []) if e["side"] == side]
            shares -= sum(e["shares"] for e in have)
            if shares > 0.01:                                            # the order was a dollar budget: it never cost more than what was reserved
                usd = min(max(0.0, usd - sum(e["cost"] for e in have)), self._unconfirmed[key])
                new.append({"side": side, "shares": round(shares, 4), "price": round(usd / shares, 4), "cost": round(usd, 6),
                            "fee": round(shares * fee_per_share(usd / shares, FEE_RATE), 6), "t": time.time(), "limit": None, "p": None})
        if not new and not release:
            return False
        if new:
            self.entries.setdefault(key, []).extend(new)
        self.pending.pop(key, None)
        self._unconfirmed.pop(key, None)
        self._save_state()
        for e in new:
            self.j.log("fill", key=key, side=e["side"], price=e["price"], size=e["shares"], ts=now_ms(), fee=e["fee"], order_id="list", mode=self.broker.mode)
        self.j.log("unknown_resolved", key=key, bought={e["side"]: e["shares"] for e in new}, usd=round(sum(e["cost"] for e in new), 4))
        return True

    # ---------------------------------------------------------------- run
    async def run(self):
        extra = []
        if self.live:
            self._check_history()
            self._accept_restart()
            extra = [asyncio.create_task(x) for x in (self.prewarm_loop(), self.warm_loop(), self.unknown_loop())]
        try:
            await super().run()
        finally:
            for t in extra:
                t.cancel()
            t0 = time.time()
            while self.busy and time.time() - t0 < STOP_WAIT_S:          # the answer of an order in flight belongs into the state file
                await asyncio.sleep(0.1)
            self._save_state()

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
