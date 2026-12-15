"""reports/126 (night check 9 Dec): adversarial tests of the early top-ups, the per-coin bands and retry_ms 300, written by the
independent checker "code-review" on the first-pass branch and adapted to the final configs: BTC keeps 0.985-0.99 and one entry a
window; a band off the 0.01 grid (the rejected BTC 0.991-0.995) is tested as mechanics only; the Ступени keep the 1 s retry."""
import asyncio
import math
import os
import random
import time

import pytest

from pmbot.bot.feeds import ClobFeed
from pmbot.bot.live import price_str
from pmbot.bot.lock import LockBot, PaperTaker, load_lock_config
from pmbot.bot.state import State, Window, now_ms
from pmbot.fees import fee_per_share

ROOT = os.path.join(os.path.dirname(__file__), "..")
LIVE = os.path.join(ROOT, "config", "lock15_early_live.toml")
TWIN = os.path.join(ROOT, "config", "lock15_early.toml")
STEPS_LIVE = os.path.join(ROOT, "config", "lock15_live.toml")


class _J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))

    def of(self, kind):
        return [kw for k, kw in self.ev if k == kind]


class Exchange:
    """Live-like broker: mode "live" (so an exception blocks the window like LiveTaker), the FAK is a DOLLAR amount
    (round(shares * limit, 2), as LiveTaker.buy sends it) filled at the resting asks <= limit, the book is consumed.
    script: per call "book" (default) / "miss" / "raise" / callable(book) run before matching (the book moving in flight)."""
    mode = "live"

    def __init__(self, st, script=None):
        self.st, self.calls, self.script = st, [], list(script or [])

    async def buy(self, token, key, side, limit, shares):
        self.calls.append({"token": token, "key": key, "side": side, "limit": limit, "shares": shares})
        act = self.script.pop(0) if self.script else "book"
        b = self.st.books.get(token)
        if callable(act):
            act(b)
            act = "book"
        if act == "raise":
            raise RuntimeError("order not filled, not safe to repeat: pending:delayed")
        if act == "miss" or b is None:
            return 0.0, 0.0, 0.0
        usd = round(shares * limit, 2)
        got = spent = 0.0
        for px in sorted(b.asks):
            if px > limit + 1e-9 or usd - spent <= 1e-9:
                break
            q = min(b.asks[px], (usd - spent) / px)
            got += q
            spent += q * px
            b.asks[px] -= q
            if b.asks[px] <= 1e-9:
                b.asks.pop(px)
        if got <= 1e-9:
            return 0.0, 0.0, 0.0
        return spent / got, got, got * fee_per_share(spent / got)


def _make(tmp_path, assets_asks, cfg_path=TWIN, broker="paper", overrides=None, state="s.json", start_shift=0, now_s=None):
    """A 15m early bot at anchor second 100 (200 s before the end), 60 bp lead on every coin: the rule wants Up.
    now_s: a restarted bot passes its predecessor's second (a wall-clock second ticking between the two made other windows)."""
    ov = {"risk": {"state_file": str(tmp_path / state), "kill_file": "",
                     "max_open_entries": 3, "max_open_usd": 150.0}, "execution": {"mode": "paper"}}     # the mechanics are tested at three windows / $150 (the configs hold two / $100 since reports/137)
    for k, v in (overrides or {}).items():
        ov.setdefault(k, {}).update(v)
    cfg = load_lock_config(cfg_path, overrides=ov)
    j = _J()
    st = State(cfg.lock.assets)
    br = PaperTaker(st, exec_ms=0) if broker == "paper" else broker(st)
    bot = LockBot(cfg, j, broker=br)
    bot.st = st
    now_s = int(time.time()) if now_s is None else now_s
    start = now_s - 700 - start_shift
    ws = {}
    for asset, asks in assets_asks.items():
        w = Window(asset=asset, start=start, slug="s" + asset, condition_id="c" + asset, token_up="tu" + asset,
                   token_down="td" + asset, end=start + 900)
        st.add_window(w)
        bot.strikes[w.key] = 100.0
        bot.bn_strikes[w.key] = 75000.0 * math.exp(-60e-4)   # reports/141: Binance leads by the same 60 bp (z_bn ~4.8 >= 2.7)
        st.books["tu" + asset].asks = dict(asks)
        st.books["tu" + asset].bids = {0.97: 300.0}
        st.books["td" + asset].asks = {0.02: 300.0}
        ws[asset] = w
        _fresh(bot, asset, now_s * 1000)
    return bot, j, ws, now_s * 1000


def _fresh(bot, asset, t_ms):
    st, px = bot.st, bot.st.prices[asset]
    t_s = int(t_ms // 1000)
    v = 100.0 * math.exp(60e-4)
    px.cl_by_sec[t_s - 1] = v
    px.cl_last = (v, (t_s - 1) * 1000, t_ms - 300)
    last = px.bn_hist[-1][0] if px.bn_hist else -1
    for k in range(40):
        ts = t_ms - 4000 + k * 100
        if ts > last:
            px.bn_hist.append((ts, 75000.0))
    st.feed_alive["binance"] = t_ms
    st.feed_alive["clob"][asset] = t_ms
    h = bot.hsig[asset]
    h.last_sec, h.last_v = t_s - 1, v
    h.buckets = {(t_s - 1) // 60: [3600 * 1e-8, 3600]}
    bot.bn_msig[asset] = (1e-4, t_ms / 1000.0)          # reports/141: the minute sigma, fresh (1 bp per sqrt(s))


def _pass(bot, now):
    for a in {w.asset for w in bot.st.windows.values()}:
        _fresh(bot, a, now)

    async def go():
        await bot.decide_once(now)
        await asyncio.sleep(0.01)
    asyncio.run(go())


# ------------------------------------------------------------------------------------------------ 1. top-up size bound
def test_topup_never_past_full_size_on_a_static_paper_book(tmp_path):
    """PaperTaker does not take its own fills out of the book: a static 20-share ask is bought again by each top-up
    (20 + 20 + 10). The window still never holds more than the full 50 - but the paper twins overstate top-up fills."""
    bot, j, ws, now = _make(tmp_path, {"eth": {0.99: 20.0}})
    key = ws["eth"].key
    for k in range(5):
        _pass(bot, now + k * 6000)
    assert [e["shares"] for e in bot.entries[key]] == [20.0, 20.0, 10.0]
    assert bot.filled(key) == 50.0


def test_topup_bound_with_exchange_like_dollar_fills(tmp_path):
    """Live FAKs are dollar amounts: a fill under the cap gives MORE shares (live BTC 8 Dec: $29.70 -> 30.21 sh at 0.983).
    The window may end a hair above 50 shares, never above 50 x cap in dollars, and no 3rd order follows."""
    bot, j, ws, now = _make(tmp_path, {"eth": {0.98: 20.0}}, broker=Exchange)
    key = ws["eth"].key
    _pass(bot, now)
    assert bot.filled(key) == pytest.approx(20.0)
    bot.st.books["tueth"].asks = {0.98: 500.0}
    _pass(bot, now + 6000)
    _pass(bot, now + 12000)
    calls = bot.broker.calls
    assert [c["shares"] for c in calls] == [50, 30.0]
    assert bot.filled(key) == pytest.approx(30 * 0.99 / 0.98 + 20, abs=1e-3)          # 50.31 shares
    assert sum(e["cost"] for e in bot.entries[key]) <= 50 * 0.99 + 1e-6
    # BTC: the first fill under its 0.995 cap already holds more than 30 -> no top-up (and asset_entries btc = 1 anyway)
    bot2, _, ws2, now2 = _make(tmp_path, {"btc": {0.991: 500.0}}, broker=Exchange, state="b.json", start_shift=3)
    _pass(bot2, now2)
    _pass(bot2, now2 + 6000)
    assert len(bot2.broker.calls) == 1 and bot2.filled(ws2["btc"].key) > 30.0


def test_unclear_topup_blocks_the_window_but_a_restart_unblocks_it(tmp_path):
    """A top-up whose outcome is unknown (pending / timeout) blocks the window for this process (next_try = inf). The block is
    NOT in the state file: a restart in the same window sends the missing shares again, so if the unclear order did fill the
    window can hold up to 20 + 30 + 30 = 80 shares (1.6x full). Same class of hazard as an unclear FIRST entry before the
    branch (2x full); documented, not changed."""
    bot, j, ws, now = _make(tmp_path, {"eth": {0.98: 20.0}}, broker=lambda st: Exchange(st, ["book", "raise"]))
    key = ws["eth"].key
    _pass(bot, now)
    bot.st.books["tueth"].asks = {0.98: 500.0}
    _pass(bot, now + 6000)                                    # the top-up raises
    assert bot.next_try[key] == float("inf") and j.of("window_blocked")
    for k in range(2, 6):
        _pass(bot, now + k * 6000)
    assert len(bot.broker.calls) == 2                         # no more orders in this process
    bot2, j2, ws2, _ = _make(tmp_path, {"eth": {0.98: 500.0}}, broker=Exchange)       # same state file: a restart
    assert bot2.filled(key) == pytest.approx(20.0)
    _pass(bot2, now + 40000)
    assert [c["shares"] for c in bot2.broker.calls] == [30.0]


def test_restart_mid_window_tops_up_only_what_is_missing(tmp_path):
    bot, j, ws, now = _make(tmp_path, {"sol": {0.99: 20.0}}, broker=Exchange)
    _pass(bot, now)
    bot2, j2, ws2, _ = _make(tmp_path, {"sol": {0.99: 500.0}}, broker=Exchange, now_s=now // 1000)
    _pass(bot2, now + 1000)                                   # next_try is not persisted: no 5 s gap after a restart
    assert [c["shares"] for c in bot2.broker.calls] == [30.0] and bot2.filled(ws["sol"].key) == pytest.approx(50.0)


def test_no_topup_after_the_day_stop_or_after_the_zone(tmp_path):
    bot, j, ws, now = _make(tmp_path, {"eth": {0.99: 20.0}}, cfg_path=LIVE, broker=Exchange)
    key = ws["eth"].key
    _pass(bot, now)
    bot.st.books["tueth"].asks = {0.99: 500.0}
    bot.risk["realized_by_day"][bot.today()] = -5.0           # a loss elsewhere today: the first loss ends the day
    _pass(bot, now + 6000)
    assert len(bot.broker.calls) == 1 and j.of("kill") and bot.can_enter() == (False, "killed")   # alive to 00:00 UTC (reports/134)
    bot2, j2, ws2, now2 = _make(tmp_path, {"eth": {0.99: 20.0}}, broker=Exchange, state="z.json", start_shift=5)
    _pass(bot2, now2)
    bot2.st.books["tueth"].asks = {0.99: 500.0}
    _pass(bot2, now2 + 86000)                                 # rel 186 > rel_hi 180: the zone is over
    assert len(bot2.broker.calls) == 1


def test_topup_dollars_count_in_open_risk(tmp_path):
    held = {"eth": 20.0, "sol": 50.0, "xrp": 50.0}
    for usd, sent in ((150.0, 1), (145.0, 0)):
        bot, j, ws, now = _make(tmp_path, {a: {0.99: 500.0} for a in held}, broker=Exchange,
                                overrides={"risk": {"max_open_usd": usd}}, state=f"r{usd}.json")
        for a, n in held.items():
            bot.entries[ws[a].key] = [{"side": "U", "shares": n, "price": 0.99, "cost": n * 0.99, "fee": n * fee_per_share(0.99),
                                       "t": time.time(), "limit": 0.99, "p": 0.999}]
        _pass(bot, now)
        assert len(bot.broker.calls) == sent, usd                 # 118.88 open + 29.70 = 148.58: fits 150, not 145
        if not sent:
            assert [e for e in j.of("lock_state") if e.get("why") == "risk:max_open"]


def test_same_pass_topup_new_windows_and_the_window_count(tmp_path):
    """2 windows open (ETH 20 held, SOL full); in one pass the ETH top-up and XRP go, BTC (a 4th window) is refused."""
    bot, j, ws, now = _make(tmp_path, {"eth": {0.99: 500.0}, "sol": {0.99: 500.0}, "xrp": {0.99: 500.0}, "btc": {0.993: 500.0}},
                            broker=Exchange, overrides={"risk": {"max_open_usd": 1000.0, "max_usd_per_entry": 50.0}})
    for a, n in (("eth", 20.0), ("sol", 50.0)):
        bot.entries[ws[a].key] = [{"side": "U", "shares": n, "price": 0.99, "cost": n * 0.99, "fee": 0.0, "t": time.time(),
                                   "limit": 0.99, "p": 0.999}]
    _pass(bot, now)
    got = sorted((c["key"].split("-")[0], c["shares"]) for c in bot.broker.calls)
    assert got == [("eth", 30.0), ("xrp", 50)]
    assert bot.open_windows() == 3


def test_stop_unit_never_tops_up_a_sold_window(tmp_path):
    bot, j, ws, now = _make(tmp_path, {"eth": {0.99: 500.0}}, cfg_path=os.path.join(ROOT, "config", "lock15_early_stop.toml"),
                            broker=Exchange)
    key = ws["eth"].key
    bot.entries[key] = [{"side": "U", "shares": 20.0, "price": 0.99, "cost": 19.8, "fee": 0.0, "t": time.time(), "limit": 0.99, "p": 0.9},
                        {"side": "U", "shares": -20.0, "price": 0.79, "cost": -15.8, "fee": 0.0, "t": time.time(), "limit": 0.65,
                         "p": None, "sale": True}]
    _pass(bot, now)
    assert bot.broker.calls == []


# ------------------------------------------------------------------------------------------------ 2. BTC band
@pytest.mark.parametrize("off_grid", [True, False])
def test_btc_band_every_ask_and_tick(tmp_path, off_grid):
    """Every ask 0.950-0.999 at Window.tick 0.01 / 0.001. Live (reports/127): BTC sends only for asks 0.991-0.995 and only the cap
    0.995. With the old on-grid band 0.985-0.99: only for asks 0.985-0.990 and only the cap 0.99. ETH only for 0.98-0.99 and only
    the 2-decimal cap 0.99. No cap ever below the band or with 3 decimals on the 0.01 grid."""
    seen = {}
    for asset in ("btc", "eth"):
        bot, j, ws, now = _make(tmp_path, {asset: {0.5: 1.0}}, broker=lambda st: Exchange(st, ["miss"] * 1000),
                                state=f"band-{asset}.json", overrides=(None if off_grid else {"lock": {"asset_band": {"btc": [0.985, 0.99]}}}))
        w = ws[asset]
        for tick in (0.01, 0.001):
            w.tick = tick
            for i in range(950, 1000):
                ask = i / 1000
                bot.st.books["tu" + asset].asks = {ask: 300.0}
                bot.next_try.clear()
                n0 = len(bot.broker.calls)
                _pass(bot, now)
                for c in bot.broker.calls[n0:]:
                    seen.setdefault((asset, tick), []).append((ask, c["limit"]))
    btc = seen[("btc", 0.01)] + seen[("btc", 0.001)]
    if off_grid:
        assert sorted({a for a, _ in btc}) == [0.991, 0.992, 0.993, 0.994, 0.995] and {lim for _, lim in btc} == {0.995}
    else:
        assert sorted({a for a, _ in btc}) == [i / 1000 for i in range(985, 991)] and {lim for _, lim in btc} == {0.99}
    eth = seen[("eth", 0.01)] + seen[("eth", 0.001)]
    assert sorted({a for a, _ in eth}) == [i / 1000 for i in range(980, 991)] and {lim for _, lim in eth} == {0.99}
    assert price_str(0.995) == "0.995" and price_str(0.99) == "0.99"


def test_tick_back_to_0_01_keeps_the_minimum_but_eth_stays_on_the_grid(tmp_path):
    bot, j, ws, now = _make(tmp_path, {"eth": {0.99: 300.0}, "btc": {0.993: 300.0}}, broker=lambda st: Exchange(st, ["miss"] * 10),
                            overrides={"lock": {"asset_band": {"btc": [0.991, 0.995]}}})                # mechanics of a band off the grid
    feed = ClobFeed(bot.st, "eth")
    for t in ("0.001", "0.01"):
        for a in ("eth", "btc"):
            feed.handle({"event_type": "tick_size_change", "asset_id": "tu" + a, "new_tick_size": t}, now)
    assert ws["eth"].tick == 0.001 and ws["btc"].tick == 0.001             # Window.tick keeps the smallest seen
    _pass(bot, now)
    lim = {c["key"].split("-")[0]: c["limit"] for c in bot.broker.calls}
    assert lim == {"eth": 0.99, "btc": 0.995}


def test_btc_band_cannot_stop_a_fill_at_0_990_when_the_book_drops_in_flight(tmp_path):
    """The band is checked on the ask seen at the decision; the FAK cap 0.995 is a maximum, so a 0.990 seller arriving during the
    ~0.3 s of the order is bought at 0.990 (the price the band avoids). Inherent to a taker cap; noted, not a code bug."""
    def drop(b):
        b.asks = {0.99: 500.0, 0.993: 300.0}
    bot, j, ws, now = _make(tmp_path, {"btc": {0.993: 300.0}}, broker=lambda st: Exchange(st, [drop]), overrides={"lock": {"asset_band": {"btc": [0.991, 0.995]}}})
    _pass(bot, now)
    e = bot.entries[ws["btc"].key][0]
    assert e["limit"] == 0.995 and e["price"] == pytest.approx(0.99)


# ------------------------------------------------------------------------------------------------ 3. retry_ms 300
def test_retry_after_a_miss_is_paced_not_a_spin(tmp_path):
    """2 s of passes every 50 ms against a FAK that always misses at once: one order per retry_ms (300) per window,
    i.e. ~7 orders, not 40; the window is never busy-looped. (The Ступени share the same _execute path and keep 1 s.)"""
    cfg_path = LIVE
    assert load_lock_config(STEPS_LIVE).lock.retry_ms == 1000 and load_lock_config(LIVE).lock.retry_ms == 300
    bot, j, ws, now = _make(tmp_path, {"eth": {0.99: 300.0}}, cfg_path=cfg_path, broker=lambda st: Exchange(st, ["miss"] * 1000))

    async def go():
        t_end = time.time() + 2.0
        while time.time() < t_end:
            t = now_ms()
            _fresh(bot, "eth", t)
            await bot.decide_once(t)
            await asyncio.sleep(0.05)
    asyncio.run(go())
    n = len(bot.broker.calls)
    assert 5 <= n <= 8, n


# ------------------------------------------------------------------------------------------------ 5. units that must not change
def test_risk_count_is_unchanged_when_the_window_is_not_held():
    """The open-window check was rewritten (top-ups add shares, not windows). For every unit with one entry per window the
    candidate window is never held, and the new formula equals the old one on random states."""
    rnd = random.Random(7)
    for _ in range(20000):
        keys = [f"k{i}" for i in range(6)]
        entries = {k: [{"cost": 1.0, "fee": 0.0}] for k in keys if rnd.random() < 0.4}
        prov = {k: 0.0 for k in entries if rnd.random() < 0.3}
        pending = {k: 1.0 for k in keys if k not in entries and rnd.random() < 0.3}
        cand = rnd.choice([k for k in keys if k not in entries] or ["new"])
        n_max = rnd.randint(1, 4)
        open_w = sum(1 for k, es in entries.items() if k not in prov and es)
        old = open_w + len(pending) >= n_max
        held_open = lambda k: bool(entries.get(k)) and k not in prov      # noqa: E731
        new = open_w + sum(1 for k in pending if not held_open(k)) + (0 if held_open(cand) else 1) > n_max
        assert old == new
