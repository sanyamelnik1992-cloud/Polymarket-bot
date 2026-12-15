"""reports/126 (night check 9 Dec): the early 15m sniper (1) tops an ETH / SOL / XRP window up to the full size (up to 3 entries,
5 s apart, each asking only what is missing), BTC and the paper coins keep one entry (lock.asset_entries), (2) takes ETH / SOL / XRP
asks down to 0.98 while BTC and the paper coins keep 0.985-0.99 (lock.asset_band; a band off the 0.01 grid such as the rejected BTC
0.991-0.995 sends a 3-decimal cap only when the market's tick is 0.001); the 15m Ступени and the early sniper retry a missed FAK
after 0.3 s."""
import asyncio
import math
import os
import time
from dataclasses import replace

import pytest

from pmbot.bot.lock import TOPUP_MIN_SHARES, LockBot, PaperTaker, decide_early, fine_tick_ok, load_lock_config
from pmbot.bot.state import State, Window

ROOT = os.path.join(os.path.dirname(__file__), "..")
LIVE = os.path.join(ROOT, "config", "lock15_early_live.toml")
TWIN = os.path.join(ROOT, "config", "lock15_early.toml")


class _J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))

    def of(self, kind):
        return [kw for k, kw in self.ev if k == kind]


def _bot(tmp_path, asset, asks, cfg_path=TWIN, start_shift=0, lock=None):
    """An early 15m paper bot at anchor second 100 (200 s before the end) with a 60 bp lead on `asset`: the rule wants Up."""
    over = {"risk": {"state_file": str(tmp_path / f"s{asset}{start_shift}.json"), "kill_file": "",
                     "max_open_entries": 3, "max_open_usd": 150.0}, "execution": {"mode": "paper"}}     # the mechanics are tested at three windows / $150 (the configs hold two / $100 since reports/137)
    if lock:
        over["lock"] = lock
    cfg = load_lock_config(cfg_path, overrides=over)
    j = _J()
    st = State(cfg.lock.assets)
    bot = LockBot(cfg, j, broker=PaperTaker(st, exec_ms=0))
    bot.st = st
    now_s = int(time.time())
    start = now_s - 700 - start_shift
    w = Window(asset=asset, start=start, slug="s" + asset, condition_id="c" + asset, token_up="tu" + asset, token_down="td" + asset,
               end=start + 900)
    st.add_window(w)
    K = 100.0
    bot.strikes[w.key] = K
    bot.bn_strikes[w.key] = 75000.0 * math.exp(-60e-4)  # reports/141: Binance leads by the same 60 bp (z_bn ~4.8 >= 2.7)
    bot.bn_msig[asset] = (1e-4, float(now_s))           # reports/141: the minute sigma, fresh (1 bp per sqrt(s))
    v = K * math.exp(60e-4)
    px = st.prices[asset]
    px.cl_by_sec[now_s - 1] = v
    px.cl_last = (v, (now_s - 1) * 1000, now_s * 1000 - 300)
    for k in range(40):
        px.bn_hist.append((now_s * 1000 - 4000 + k * 100, 75000.0))
    st.feed_alive["binance"] = now_s * 1000
    h = bot.hsig[asset]
    h.last_sec, h.last_v = now_s - 1, v
    h.buckets = {(now_s - 1) // 60: [3600 * 1e-8, 3600]}
    st.books["tu" + asset].asks = dict(asks)
    st.books["tu" + asset].bids = {0.97: 300.0}
    st.books["td" + asset].asks = {0.02: 300.0}
    st.feed_alive["clob"][asset] = now_s * 1000
    return bot, j, w, now_s * 1000


def _pass(bot, now):
    for a in {w.asset for w in bot.st.windows.values()}:
        _fresh(bot, a, now)
    async def go():
        await bot.decide_once(now)
        await asyncio.sleep(0.01)
    asyncio.run(go())


def _fresh(bot, asset, t_ms):
    """Feeds as of t_ms (the same 60 bp lead): a pass seconds later must not stop on stale prints."""
    st, px = bot.st, bot.st.prices[asset]
    t_s = int(t_ms // 1000)
    v = px.cl_last[0]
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
    bot.bn_msig[asset] = (1e-4, t_ms / 1000.0)


def test_live_rule_and_twins_carry_the_changes():
    live = load_lock_config(LIVE)
    c = live.lock
    assert live.execution.mode == "live"
    assert (c.ask_lo, c.a_max, c.max_entries_per_window, c.fair_gap_s, c.retry_ms) == (0.98, 0.99, 3, 5.0, 300)
    keep = [0.985, 0.99]
    assert c.asset_band == {"btc": [0.991, 0.995], "doge": keep, "bnb": keep, "hype": keep}        # reports/127: BTC 0.991-0.995
    assert c.asset_shares == {"btc": 5, "eth": 5, "sol": 5, "xrp": 5} and c.shares == 50      # reports/138: real money trades 5 shares a coin
    assert load_lock_config(TWIN).lock.asset_shares == {"btc": 30}                                # the paper twin keeps the full size
    assert c.asset_entries == {"btc": 1, "doge": 1, "bnb": 1, "hype": 1}         # no top-ups for BTC (they lost) and the paper coins
    # the risk limits did not move: a top-up fills the window up to its full size, never past it
    assert (live.risk.max_usd_per_entry, live.risk.max_open_usd, live.risk.max_open_entries) == (50.0, 100.0, 2)   # reports/137: two windows
    steps = load_lock_config(os.path.join(ROOT, "config", "lock15_live.toml"))
    assert steps.lock.retry_ms == 1000 and steps.lock.max_entries_per_window == 1   # reports/126: Ступени keep 1 s (later-try fills earned less)


def test_band_moves_btc_to_0_991_and_gives_the_others_0_98():
    c = load_lock_config(LIVE).lock
    T, K = 1000.0, 100.0
    now = int((T + 100) * 1000)
    v = K * math.exp(60e-4)
    cl = (v, now - 1000, now - 300)
    args = dict(sigma=1e-4, bn_now=75000.0, bn_at_last=75000.0, bn_1s=75000.0, bn_3s=75000.0, ask_dn=(0.02, 300.0))
    band = c.asset_band["btc"]                                                                  # reports/127: BTC 0.991-0.995
    for a, ok in ((0.985, False), (0.99, False), (0.991, True), (0.993, True), (0.995, True), (0.996, False)):
        sig, ctx = decide_early(c, T, K, now, cl, ask_up=(a, 300.0), band=band, **args)
        assert (sig is not None) == ok, ("btc", a)
        if sig:
            assert sig["limit"] == 0.995 and sig["fine"]
        else:
            assert ctx["why"] == ("ask_too_low" if a < 0.991 else "ask_too_high") and ctx["band"] == [0.991, 0.995]
    for coin in ("doge", "bnb", "hype"):                                                       # the paper coins keep their band
        band = c.asset_band[coin]
        for a, ok in ((0.98, False), (0.984, False), (0.985, True), (0.99, True), (0.991, False)):
            sig, ctx = decide_early(c, T, K, now, cl, ask_up=(a, 300.0), band=band, **args)
            assert (sig is not None) == ok, (coin, a)
            if sig:
                assert sig["limit"] == 0.99 and "fine" not in sig
            else:
                assert ctx["why"] == ("ask_too_low" if a < 0.985 else "ask_too_high") and ctx["band"] == [0.985, 0.99]
    band = [0.991, 0.995]                     # the band mechanics (reports/126 first pass, not live): a cap off the 0.01 grid
    sig, ctx = decide_early(c, T, K, now, cl, ask_up=(0.99, 300.0), band=band, **args)
    assert sig is None and ctx["why"] == "ask_too_low" and ctx["band"] == [0.991, 0.995]
    sig, ctx = decide_early(c, T, K, now, cl, ask_up=(0.993, 300.0), band=band, **args)
    assert sig["limit"] == 0.995 and sig["fine"] and sig["side"] == "U"
    sig, ctx = decide_early(c, T, K, now, cl, ask_up=(0.996, 300.0), band=band, **args)
    assert sig is None and ctx["why"] == "ask_too_high"
    for a, ok in ((0.98, True), (0.979, False), (0.99, True), (0.991, False)):                 # ETH / SOL / XRP: 0.98-0.99
        sig, ctx = decide_early(c, T, K, now, cl, ask_up=(a, 300.0), **args)
        assert (sig is not None) == ok, a
        if sig:
            assert sig["limit"] == 0.99 and "fine" not in sig


def test_fine_tick_only_when_the_market_tick_is_0_001():
    assert fine_tick_ok(0.993, 0.01)          # an ask off the 0.01 grid proves the 0.001 tick
    assert fine_tick_ok(0.99, 0.001)          # the window saw the switch to 0.001
    assert not fine_tick_ok(0.99, 0.01)       # nothing proves 0.001: the cap stays on the 0.01 grid (a miss, never a refusal)
    assert not fine_tick_ok(0.95, 0.001) and not fine_tick_ok(None, 0.001)


def test_a_band_off_the_grid_buys_with_a_3_decimal_cap(tmp_path):
    lock = {"asset_band": {"btc": [0.991, 0.995]}}                                         # not the live band: the mechanics only
    bot, j, w, now = _bot(tmp_path, "btc", {0.995: 300.0}, lock=lock)
    _pass(bot, now)
    es = bot.entries[w.key]
    assert len(es) == 1 and es[0]["price"] == 0.995 and es[0]["shares"] == 30 and es[0]["limit"] == 0.995
    bot2, j2, w2, now2 = _bot(tmp_path, "btc", {0.99: 300.0}, start_shift=1, lock=lock)
    _pass(bot2, now2)
    assert not bot2.entries.get(w2.key)


def test_live_btc_buys_in_its_band_once_and_never_tops_up(tmp_path):
    bot, j, w, now = _bot(tmp_path, "btc", {0.99: 300.0})
    _pass(bot, now)
    assert not bot.entries.get(w.key)                                                      # 0.990 is below BTC's 0.991-0.995
    bot2, j2, w2, now2 = _bot(tmp_path, "btc", {0.993: 10.0}, start_shift=1)
    _pass(bot2, now2)
    es = bot2.entries[w2.key]
    assert len(es) == 1 and es[0]["price"] == 0.993 and es[0]["shares"] == 10 and es[0]["limit"] == 0.995
    bot2.st.books["tubtc"].asks = {0.993: 300.0}
    for k in (1, 2, 3):
        _pass(bot2, now2 + k * 6000)
    assert len(bot2.entries[w2.key]) == 1 and bot2.filled(w2.key) == 10.0                 # asset_entries btc = 1: no top-up


def test_top_ups_fill_the_window_to_the_full_size(tmp_path):
    bot, j, w, now = _bot(tmp_path, "eth", {0.99: 20.0})
    _pass(bot, now)
    es = bot.entries[w.key]
    assert len(es) == 1 and es[0]["shares"] == 20.0                     # the book gave 20 of 50
    bot.st.books["tueth"].asks = {0.985: 40.0}
    _pass(bot, now + 1000)                                              # within the 5 s gap: nothing
    assert len(bot.entries[w.key]) == 1
    _pass(bot, now + 6000)                                              # after the gap: asks only the missing 30
    es = bot.entries[w.key]
    assert len(es) == 2 and es[1]["shares"] == 30.0 and es[1]["price"] == 0.985
    e = j.of("lock_entry")[-1]
    assert e["topup"] == 1 and e["held"] == 20.0
    bot.st.books["tueth"].asks = {0.98: 300.0}
    _pass(bot, now + 12000)
    assert len(bot.entries[w.key]) == 2 and bot.filled(w.key) == 50.0  # full: no third order


def test_top_up_stops_at_three_entries_and_skips_crumbs(tmp_path):
    bot, j, w, now = _bot(tmp_path, "sol", {0.99: 10.0})
    for k in range(4):
        _pass(bot, now + k * 6000)
    es = bot.entries[w.key]
    assert len(es) == 3 and bot.filled(w.key) == 30.0                  # 3 entries of 10 at most
    bot2, j2, w2, now2 = _bot(tmp_path, "xrp", {0.99: 50.0 - TOPUP_MIN_SHARES + 1}, start_shift=2)
    _pass(bot2, now2)
    bot2.st.books["tuxrp"].asks = {0.99: 300.0}
    _pass(bot2, now2 + 6000)
    assert len(bot2.entries[w2.key]) == 1                               # 1 share missing: below the 2-share minimum, not sent


def test_top_up_is_not_blocked_by_the_open_window_count(tmp_path):
    bot, j, w, now = _bot(tmp_path, "eth", {0.99: 20.0})
    _pass(bot, now)
    for k, other in enumerate(("btc-1", "sol-2")):                      # two more open windows: 3 = max_open_entries
        bot.entries[other] = [{"side": "U", "shares": 1.0, "price": 0.99, "cost": 0.99, "fee": 0.0, "t": time.time(), "limit": 0.99,
                               "p": 0.999}]
    assert bot.open_windows() == 3
    bot.st.books["tueth"].asks = {0.99: 100.0}
    _pass(bot, now + 6000)
    assert len(bot.entries[w.key]) == 2                                 # the top-up adds shares, not a window
    assert not [e for e in j.of("lock_state") if e.get("why") == "risk:max_open"]


def test_no_top_up_on_the_other_side(tmp_path):
    bot, j, w, now = _bot(tmp_path, "eth", {0.99: 20.0})
    _pass(bot, now)
    bot.entries[w.key][0]["side"] = "D"                                 # as if the window had been bought Down
    bot.st.books["tueth"].asks = {0.99: 100.0}
    _pass(bot, now + 6000)
    assert len(bot.entries[w.key]) == 1


@pytest.mark.parametrize("bad", [
    {"max_entries_per_window": 4, "fair_gap_s": 5.0},
    {"max_entries_per_window": 2, "fair_gap_s": 0.0},
    {"max_entries_per_window": 2, "fair_gap_s": 3.0},
    {"asset_band": {"btc": [0.995, 0.991]}},
    {"asset_band": {"btc": [0.991, 1.0]}},
    {"asset_band": {"btc": [0.9, 0.99]}},                   # below a_min 0.95
    {"asset_band": {"ada": [0.991, 0.995]}},
    {"asset_band": {"btc": [0.991]}},
    {"asset_band": {"btc": [True, 0.995]}},
    {"asset_entries": {"btc": 0}},
    {"asset_entries": {"btc": 4}},                          # above max_entries_per_window 3
    {"asset_entries": {"btc": True}},
    {"asset_entries": {"btc": 1.5}},
    {"asset_entries": {"ada": 1}},
    {"asset_entries": {"eth": 2}, "max_entries_per_window": 1},
])
def test_validation(bad):
    with pytest.raises(ValueError):
        load_lock_config(LIVE, overrides={"lock": bad})


def test_band_is_early_only():
    with pytest.raises(ValueError, match="asset_band"):
        load_lock_config(os.path.join(ROOT, "config", "lock15_live.toml"), overrides={"lock": {"asset_band": {"btc": [0.991, 0.995]}}})
    with pytest.raises(ValueError, match="asset_entries"):
        load_lock_config(os.path.join(ROOT, "config", "lock15_live.toml"), overrides={"lock": {"asset_entries": {"btc": 1}}})
    c = load_lock_config(LIVE, overrides={"lock": {"max_entries_per_window": 1}}).lock      # one entry is still a valid early rule
    assert replace(c, max_entries_per_window=3) == load_lock_config(LIVE).lock
