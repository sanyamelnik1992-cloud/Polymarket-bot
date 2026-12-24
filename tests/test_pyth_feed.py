"""reports/159: Pyth prices on the Chainlink scale while there is no Chainlink API key: the offset, its error, the strike, the feed."""
import asyncio
import glob
import json
import math
import os
import sys
import time
import tomllib
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from pmbot import gamma, notify
from pmbot.bot import feeds, lock
from pmbot.bot.state import State
from pmbot.lockmodel import Tables, early_z, prob_up
from pmbot.pythref import BN_MS, GAP_MAX_AGE_S, MIN_GAPS, NOISE_BP, NOISE_START_BP, PYTH_COINS, SHIFT_S, PythRef
from test_shared_budget import KEY, START, SmallSinglePost, account, run_decision, setup_decision, use_single_post  # noqa: E402,F401

T0 = 1_797_966_000                 # a 15-minute boundary
CL = 45_000.0


@pytest.fixture(scope="module")
def tables():
    return Tables()


def cl_price(sec):
    """A 'Chainlink' path that moves: the shift matters only when the price moves."""
    return CL * (1 + 2e-4 * math.sin(sec / 40.0))


def pyth_price(sec, off_bp):
    """Pyth runs SHIFT_S ahead of Chainlink and sits off_bp above it."""
    return cl_price(sec + SHIFT_S) * math.exp(off_bp * 1e-4)


def strike(T):
    return sum(cl_price(s) for s in range(T - 62, T - 2)) / 60


def fed_ref(n=6, off=lambda i: 0.6, asset="btc", upto=T0):
    """A ref that has seen n five-minute boundaries up to `upto`, off(i) = the true offset at boundary i, bp."""
    ref = PythRef([asset])
    first = upto - (n - 1) * 300
    for i in range(n):
        T = first + 300 * i
        for s in range(T - 75, T + 1):
            ref.on_print(asset, s, pyth_price(s, off(i)))
        ref.on_strike(asset, T, strike(T))
    return ref


# ---------------------------------------------------------------- the reference
def test_offset_and_shift_bring_pyth_onto_the_chainlink_scale():
    ref = fed_ref()
    assert ref.offset_bp("btc", T0 + 30) == pytest.approx(0.6, abs=0.01)
    f = ref.factor("btc", T0 + 30)
    for s in range(T0 - 60, T0 - 2, 7):
        assert abs(ref.shifted("btc", s) * f / cl_price(s) - 1) * 1e4 < 0.03
    assert ref.noise_bp("btc") == NOISE_BP["btc"]                      # small errors: the coin's own floor
    raw = abs(ref.raw["btc"][T0 - 30] / cl_price(T0 - 30) - 1) * 1e4
    assert raw > 0.3                                                      # the raw print is not on that scale


def test_no_offset_until_enough_windows_and_after_a_long_silence():
    ref = fed_ref(n=MIN_GAPS - 1)
    assert ref.offset_bp("btc", T0 + 30) is None and ref.factor("btc", T0 + 30) is None
    assert ref.noise_bp("btc") == NOISE_START_BP
    ref = fed_ref(n=MIN_GAPS)
    assert ref.factor("btc", T0 + 30) is not None
    assert ref.factor("btc", T0 - 600 + GAP_MAX_AGE_S - 1) is not None
    assert ref.factor("btc", T0 + GAP_MAX_AGE_S + 1) is None             # Gamma silent: the old offset is not used for ever


def test_a_jump_of_the_offset_raises_the_noise_at_once():
    ref = fed_ref(n=8, off=lambda i: 0.6 if i < 7 else 4.6)
    assert ref.offset_bp("btc", T0 + 30) == pytest.approx(0.6, abs=0.02)      # the median does not follow one window
    assert ref.noise_bp("btc") == pytest.approx(math.sqrt(16 / 5), abs=0.05)      # but the bot now knows: the rms of five errors, one of 4 bp


def test_a_gross_gap_and_a_hole_are_not_offsets():
    ref = fed_ref()
    n = len(ref.gaps["btc"])
    rec = ref.on_strike("btc", T0 + 300, strike(T0 + 300))              # no prints of that boundary
    assert rec is None and len(ref.gaps["btc"]) == n and ref.strikes[("btc", T0 + 300)] == strike(T0 + 300)
    for s in range(T0 + 225, T0 + 301):
        ref.on_print("btc", s, 2 * CL)
    rec = ref.on_strike("btc", T0 + 300, strike(T0 + 300))
    assert rec["bad"] and len(ref.gaps["btc"]) == n and ("btc", T0 + 300) in ref.bad


def test_a_frozen_price_is_not_a_calm_market():
    def frozen(prints):                              # [(second, pyth, binance)] -> the seconds after which the coin is not traded
        ref = PythRef(["btc"])
        out = []
        for s, v, b in prints:
            ref.watch("btc", s, v, b)
            if ref.is_frozen("btc", s):
                out.append(s)
        return ref, out
    assert frozen([(s, 100.0, 100.0 + 0.0001 * (s % 3)) for s in range(40)])[1] == []             # a calm market: both stand still
    assert frozen([(s, 100.0 + 0.05 * s, 100.0 + 0.05 * s) for s in range(40)])[1] == []           # a fast one: both move, 5 bp a second
    assert frozen([(0, 100.0, 100.0), (1, 100.0, 100.05), (2, 100.05, 100.05)])[1] == []           # one print late is a lag, not a freeze
    assert frozen([(s, 100.0, None if s < 5 else 100.0) for s in range(9)])[1] == []               # Binance just came up
    ref, out = frozen([(s, 100.0, 100.0 + 0.01 * s) for s in range(10)])                          # Pyth stands still, Binance goes 1 bp a second
    assert out == list(range(3, 10)) and ref.frozen["btc"] == 9
    assert ref.is_frozen("btc", 9 + 64) and not ref.is_frozen("btc", 9 + 65) and not ref.is_frozen("eth", 9)   # a closing minute later it is gone


def test_wants_only_windows_whose_opening_minute_we_saw():
    ref = fed_ref()
    assert ref.wants(T0 + 25) == []                                        # known already
    for s in range(T0 + 225, T0 + 301):
        ref.on_print("btc", s, pyth_price(s, 0.6))
    assert ref.wants(T0 + 325) == [("btc", T0 + 300)]
    assert ref.wants(T0 + 625) == []                                       # no prints there


def test_state_survives_a_restart_but_not_an_old_one():
    ref = fed_ref()
    d = json.loads(json.dumps(ref.to_dict()))
    new = PythRef(["btc", "hype"])
    new.load(d, T0 + 60)
    assert new.assets == ["btc"]                                           # no Pyth price for HYPE on PolyBolt
    assert new.offset_bp("btc", T0 + 60) == pytest.approx(ref.offset_bp("btc", T0 + 60), abs=1e-3)
    assert new.noise_bp("btc") == pytest.approx(ref.noise_bp("btc"), abs=1e-3)
    old = PythRef(["btc"])
    old.load(d, T0 + GAP_MAX_AGE_S + 10)
    assert old.offset_bp("btc", T0 + GAP_MAX_AGE_S + 10) is None


# ---------------------------------------------------------------- the model
def test_basis_noise_only_lowers_the_confidence(tables):
    K, S, sig = CL, CL * (1 + 3e-4), 0.7e-4
    for m, A in ((50, 10 * S), (20, 40 * S), (3, 57 * S)):
        plain = prob_up(tables, "btc", A, m, S, K, sig)
        noisy = prob_up(tables, "btc", A, m, S, K, sig, 0.3e-4)
        very = prob_up(tables, "btc", A, m, S, K, sig, 3e-4)
        assert plain >= noisy >= very > 0.5
        assert prob_up(tables, "btc", A, m, S, K, sig, 0.0) == plain
    # every print known: Chainlink itself is certain, Pyth is not when the lead is as small as its error
    A = 60 * K * (1 + 0.2e-4)
    assert prob_up(tables, "btc", A, 0, K, K, sig) > 0.999
    assert 0.6 < prob_up(tables, "btc", A, 0, K, K, sig, 0.3e-4) < 0.95
    assert prob_up(tables, "btc", 60 * K * (1 + 5e-4), 0, K, K, sig, 0.3e-4) > 0.99
    # both sides of the same picture add up to one
    lo, hi = prob_up(tables, "btc", 60 * K * (1 - 0.2e-4), 0, K, K, sig, 0.3e-4), prob_up(tables, "btc", A, 0, K, K, sig, 0.3e-4)
    assert lo < 0.4 < 0.6 < hi


def test_early_z_with_the_error_of_the_source():
    z = early_z(CL * 1.002, CL, 0.7e-4, 100)
    assert early_z(CL * 1.002, CL, 0.7e-4, 100, 0.0) == z
    assert early_z(CL * 1.002, CL, 0.7e-4, 100, 0.3e-4) == pytest.approx(z, rel=0.01)     # 20 bp lead: no difference
    assert early_z(CL * 1.002, CL, 0.7e-4, 100, 8e-4) < 0.75 * z


# ---------------------------------------------------------------- the feed
def ev(a, v, sec, source="pyth", typ="update", points=None):
    if points is not None:
        data = [SimpleNamespace(value=x, timestamp=datetime.fromtimestamp(s, timezone.utc)) for s, x in points]
        return SimpleNamespace(type="snapshot", topic="prices.crypto", payload=SimpleNamespace(symbol=a + "usd", source=source, data=data))
    return SimpleNamespace(type=typ, topic="prices.crypto", payload=SimpleNamespace(
        symbol=a + "usd", source=source, value=v, timestamp=datetime.fromtimestamp(sec, timezone.utc)))


def test_parsers_take_one_vendor_only():
    e = ev("btc", 45000.0, T0)
    assert feeds.pb_event_print(e, ["btc"], "pyth") == ("btc", 45000.0, T0 * 1000)
    assert feeds.pb_event_print(e, ["btc"]) is None                                       # the Chainlink feed never takes a Pyth price
    assert feeds.pb_event_print(ev("btc", 45000.0, T0, source="chainlink"), ["btc"], "pyth") is None     # a pin that fell back
    snap = ev("btc", None, None, points=[(T0 - 2, 45000.0), (T0 - 1, float("nan")), (T0, 45001.0)])
    assert feeds.pb_snapshot_prints(snap, ["btc"], "pyth") == [("btc", 45000.0, (T0 - 2) * 1000), ("btc", 45001.0, T0 * 1000)]
    assert feeds.pb_snapshot_prints(snap, ["btc"], "chainlink") == [] and feeds.pb_event_print(snap, ["btc"], "pyth") is None


def run_feed(events, ref, state):
    done = []

    class Sub:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            done.append(1)

        def __aiter__(self):
            return self.gen()

        async def gen(self):
            for e in events:
                yield e

    async def subscribe(specs):
        assert specs[0].provider == "pyth" and specs[0].symbols == [a + "usd" for a in ref.assets]
        return Sub()

    asyncio.run(feeds.pyth_feed(state, ref, alive=lambda: not done, client=SimpleNamespace(subscribe=subscribe), env={}))


@pytest.mark.parametrize("phase", [2, 47, 130, 298])                       # the place of `now` in the 5-minute window must not matter
def test_feed_is_silent_without_an_offset_and_on_scale_with_one(monkeypatch, phase):
    monkeypatch.setitem(sys.modules, "polymarket.streams", SimpleNamespace(CryptoPriceSpec=SimpleNamespace))
    now, T = T0 + phase, T0
    monkeypatch.setattr(feeds, "now_ms", lambda: now * 1000 + 170)
    snap = ev("btc", None, None, points=[(s, pyth_price(s, 0.6)) for s in range(now - 120, now)])
    st, woke = State(["btc"]), []
    st.on_cl = woke.append
    cold = PythRef(["btc"])
    run_feed([snap, ev("btc", pyth_price(now, 0.6), now)], cold, st)
    assert len(cold.raw["btc"]) == 121 and st.prices["btc"].cl_last is None and not st.prices["btc"].cl_by_sec and not woke
    assert "polybolt" not in st.feed_alive or not st.feed_alive["polybolt"]
    # the same events once the offset is known
    warm = fed_ref(upto=T)
    st = State(["btc"])
    st.on_cl = woke.append
    run_feed([snap, ev("btc", pyth_price(now, 0.6), now), ev("btc", 1.0, now, source="chainlink")], warm, st)
    px = st.prices["btc"]
    assert woke == ["btc"] and st.feed_alive["polybolt"] > 0
    assert px.cl_last[1] == now * 1000
    assert px.cl_last[0] == pytest.approx(pyth_price(now, 0.0), rel=2e-6)                    # the newest price: not delayed
    for s in range(now - 60, now + 1):
        assert abs(px.cl_by_sec[s] / cl_price(s) - 1) * 1e4 < 0.05                             # the averages: Chainlink's timing


def test_feed_sees_a_frozen_price_live_and_in_the_history_of_a_reconnect(monkeypatch):
    monkeypatch.setitem(sys.modules, "polymarket.streams", SimpleNamespace(CryptoPriceSpec=SimpleNamespace))
    monkeypatch.setattr(feeds, "now_ms", lambda: (T0 + 10) * 1000)
    assert feeds.PYTH_BN_MS == BN_MS
    for live in (True, False):
        st, ref = State(["btc"]), fed_ref(upto=T0)
        for s in range(T0, T0 + 10):                                                              # Binance climbs 1 bp a second
            st.prices["btc"].on_binance(45000.0 * (1 + 1e-4 * (s - T0)), s * 1000)
        if live:                                                                                  # each print meets the newest mid
            ref.still["btc"] = (45000.0, T0, 45000.0)
            run_feed([ev("btc", 45000.0, T0 + 9)], ref, st)
        else:
            run_feed([ev("btc", None, None, points=[(s, 45000.0) for s in range(T0, T0 + 10)])], ref, st)
        assert ref.frozen == {"btc": T0 + 9}, live


def test_first_offset_fills_the_seconds_without_a_price():
    ref, st = fed_ref(n=MIN_GAPS - 1, upto=T0 - 300), State(["btc"])
    for s in range(T0 - 75, T0 + 40):
        ref.on_print("btc", s, pyth_price(s, 0.6))
        assert not feeds.pyth_apply(st, ref, "btc", s, s * 1000 + 170)
    ref.on_strike("btc", T0, strike(T0))
    feeds.pyth_rebase(st, ref, "btc", T0 + 40)
    px = st.prices["btc"]
    assert min(px.cl_by_sec) <= T0 - 74 and max(px.cl_by_sec) == T0 + 39 and px.cl_last is None
    assert feeds.pyth_apply(st, ref, "btc", T0 + 39, (T0 + 40) * 1000) and px.cl_last[1] == (T0 + 39) * 1000


def test_new_offset_moves_the_whole_minute():
    ref, st = fed_ref(), State(["btc"])
    for s in range(T0 - 70, T0 + 1):
        feeds.pyth_apply(st, ref, "btc", s, s * 1000 + 170)
    before = dict(st.prices["btc"].cl_by_sec)
    ref.gaps["btc"].clear()
    for i in range(6):
        ref.gaps["btc"].append((T0 - 300 * i, 1.6))
    feeds.pyth_rebase(st, ref, "btc", T0)
    px = st.prices["btc"]
    for s, v in before.items():
        assert (px.cl_by_sec[s] / v - 1) * 1e4 == pytest.approx(-1.0, abs=0.02)
    assert (px.cl_last[0] / ref.raw["btc"][T0] - 1) * 1e4 == pytest.approx(-1.6, abs=0.01)


# ---------------------------------------------------------------- the bot
def make_bot(tmp_path, **ex):
    from pmbot.bot.journal import Journal
    cfg = lock.load_lock_config("config/lock15_tier.toml", overrides={
        "execution": {"cl_feed": "pyth", **ex}, "journal_dir": str(tmp_path), "risk": {"state_file": str(tmp_path / "s.json")}})
    return lock.LockBot(cfg, Journal(str(tmp_path / "j")))


def journal(tmp_path):
    rows = []
    for p in glob.glob(str(tmp_path / "j") + "/*.jsonl"):
        rows += [json.loads(x) for x in open(p)]
    return rows


def test_auto_follows_the_key(monkeypatch, tmp_path):
    assert lock.resolve_cl_feed("auto", {}) == "pyth"
    assert lock.resolve_cl_feed("auto", {feeds.CHAINLINK_KEY_ENV: " "}) == "pyth"
    assert lock.resolve_cl_feed("auto", {feeds.CHAINLINK_KEY_ENV: "k"}) == "polybolt"
    assert lock.resolve_cl_feed("both", {}) == "both" and lock.resolve_cl_feed("polybolt", {}) == "polybolt"
    monkeypatch.setenv(feeds.CHAINLINK_KEY_ENV, "k")
    bot = make_bot(tmp_path, cl_feed="auto")
    assert bot.feed == "polybolt" and bot.ref is None and bot.basis_bp("btc") == 0.0
    monkeypatch.delenv(feeds.CHAINLINK_KEY_ENV)
    bot = make_bot(tmp_path, cl_feed="auto")
    assert bot.feed == "pyth" and bot.ref is not None and bot.basis_bp("btc") == NOISE_START_BP


def test_smaller_entries_while_on_pyth_and_full_ones_with_the_key(monkeypatch, tmp_path):
    full = lock.load_lock_config("config/lock15_tier.toml").lock
    assert (full.shares, full.big_shares, full.asset_shares) == (5, 15, {"xrp": 5})

    def sizes(**ex):                             # (calm entry, entry near a Binance guard) of a normal coin and of XRP
        bot = make_bot(tmp_path, cl_feed="auto", **ex)
        c = bot.cfg.lock
        assert (c.shares, c.big_shares, c.asset_shares) == (5, 15, {"xrp": 5})               # the numbers of [lock] stay as they are
        return [tuple(bot._size(a, n)[0] for n in (c.big_shares, c.shares)) for a in ("btc", "xrp")]
    assert sizes(pyth_max_shares=5) == [(5, 5), (5, 1)]                    # the cap lowers BTC and raises nothing: XRP near a guard stays small
    assert sizes() == sizes(pyth_max_shares=15) == [(15, 5), (5, 1)]
    monkeypatch.setenv(feeds.CHAINLINK_KEY_ENV, "k")
    assert sizes(pyth_max_shares=5) == [(15, 5), (5, 1)]                   # on Chainlink's own prices: no cap
    with pytest.raises(ValueError, match="pyth_max_shares"):
        lock.load_lock_config(overrides={"execution": {"cl_feed": "auto", "pyth_max_shares": 4}})


def test_the_strike_is_only_the_published_one(tmp_path):
    bot = make_bot(tmp_path)
    key = f"btc-{T0}"
    bot.meta[key] = {"slug": "x"}
    for s in range(T0 - 75, T0 + 1):
        bot.st.prices["btc"].cl_by_sec[s] = 44_000.0           # a wrong average in the store must never become a strike
    assert bot.strike(key, "btc", T0) is None
    bot.ref.strikes[("btc", T0)] = 45_123.0                       # the 5m window of the same start
    assert bot.strike(key, "btc", T0) == 45_123.0 and bot.published[key] == 45_123.0 and bot.meta[key]["_checked"]
    bot.ref.bad.add(("btc", T0))                                   # a strike that contradicts our prints of the same minute
    assert bot.strike(key, "btc", T0) is None
    bot.published[f"btc-{T0 + 900}"] = 45_200.0                   # or the window's own value (fetch_published)
    assert bot.strike(f"btc-{T0 + 900}", "btc", T0 + 900) == 45_200.0
    bot.j.close()
    assert [r["src"] for r in journal(tmp_path) if r.get("kind") == "strike" or r.get("k") == "strike"] in (["published"] * 2, [])


def test_strike_loop_measures_the_offset(tmp_path, monkeypatch):
    bot = make_bot(tmp_path)
    now, T = T0 + 31, T0
    monkeypatch.setattr(time, "time", lambda: now + 0.5)
    bot.ref = fed_ref(n=5, upto=T - 300)
    for s in range(T - 75, now + 1):
        bot.ref.on_print("btc", s, pyth_price(s, 0.6))
    asked = []

    def fetch(slug, n):
        asked.append((slug, n))
        bot._stop = True
        return strike(T)

    monkeypatch.setattr(lock, "fetch_strike", fetch)
    real = asyncio.sleep
    monkeypatch.setattr(lock.asyncio, "sleep", lambda s: real(0))
    asyncio.run(bot.pyth_strike_loop())
    assert asked == [(f"btc-updown-5m-{T}", 6)]                             # 31 s into the window: the 7th address of the cache
    assert bot.ref.strikes[("btc", T)] == strike(T) and len(bot.ref.gaps["btc"]) == 6
    assert min(bot.st.prices["btc"].cl_by_sec) <= T - 60


def test_nowcast_starts_at_the_moment_of_the_pyth_print(tmp_path):
    bot = make_bot(tmp_path)
    px = bot.st.prices["btc"]
    for ms, mid in ((0, 100.0), (100, 101.0), (250, 102.0), (900, 103.0)):
        px.on_binance(mid, T0 * 1000 + ms)
    cl, c = (CL, T0 * 1000, T0 * 1000 + 170), bot.cfg.lock
    assert c.bn_reference_ms == 0 and BN_MS == 200
    assert bot.bn_ref(c, px, cl, T0 * 1000 + 950) == 101.0
    assert bot.bn_ref(c, px, cl, T0 * 1000 + 90) == 100.0                     # never a mid of the future
    assert bot.bn_ref(c, px, None, T0 * 1000) is None and bot.bn_ref(c, px, cl, T0 * 1000 - 5) is None
    bot.ref = None
    assert bot.bn_ref(c, px, cl, T0 * 1000 + 950) == lock.bn_reference(c, px.bn_mid_at, cl, T0 * 1000 + 950) == 100.0


def test_a_blind_bot_does_not_search_its_whole_tick_history():
    """21-22 Dec: with a day-old Chainlink print every pass of every blind bot walked through 20 000 Binance ticks (80 % of a core)."""
    calls = []
    for ms in (0, 999):
        c = SimpleNamespace(bn_reference_ms=ms, bn_max_age_ms=2500)
        cl = (45000.0, 10_000_000, 10_001_200)
        assert lock.bn_reference(c, lambda *a, **k: calls.append(a) or 1.0, cl, 10_000_000 + lock.BN_REF_MAX_MS + 1) is None and not calls
        assert lock.bn_reference(c, lambda *a, **k: 1.0, cl, 10_002_500) == 1.0                  # a normal print: as before
    for path in glob.glob("config/lock*.toml"):
        assert lock.load_lock_config(path, None).lock.cl_max_age_ms + 1000 < lock.BN_REF_MAX_MS, path      # stale for the rule long before


def test_volatility_comes_from_the_raw_prints_and_the_state_is_kept(tmp_path):
    bot = make_bot(tmp_path)
    now = int(time.time())
    for s in range(now - 50, now + 1):
        bot.ref.on_print("btc", s, pyth_price(s, 0.6))
        bot._update_sigma()
    o = bot.sig["btc"]
    assert o.n == 50 and o.last_v == bot.ref.raw["btc"][now] and bot.st.prices["btc"].cl_last is None      # no offset needed
    bot.ref.gaps["btc"].extend([(now - 600, 0.6), (now - 300, 0.7), (now, 0.8)])
    bot._save_state()
    again = make_bot(tmp_path)
    again._load_state()
    assert again.ref.offset_bp("btc", now) == pytest.approx(0.7) and again.sig["btc"].n == 50


def test_decision_carries_the_error_and_a_thin_lead_is_no_entry(tables):
    c = lock.load_lock_config("config/lock15_tier.toml").lock
    T, K = T0, CL
    now = (T + 290) * 1000 + 300

    def p(lead_bp, basis):
        v = K * (1 + lead_bp * 1e-4)
        by = {s: v for s in range(T + 200, T + 291)}
        side, q, ctx = lock.decide_state(c, tables, "btc", T, K, now, by, (v, (T + 290) * 1000, now - 100), 0.6e-4, 100.0, 100.0, 100.0, 100.0,
                                         basis_bp=basis)
        return ctx
    plain, noisy = p(1.0, 0.0), p(1.0, 0.8)
    assert noisy["p"] < plain["p"] and noisy["basis_bp"] == 0.8 and "basis_bp" not in plain
    assert p(12.0, 0.8)["p"] > 0.99


def test_provisional_waits_when_pyth_cannot_tell(tmp_path):
    bot = make_bot(tmp_path)
    bot.ref = fed_ref()
    key, Tc = f"btc-{T0 - 900}", T0 - 300
    bot.entries[key] = [{"side": "U", "shares": 10, "cost": 9.0, "fee": 0.0}]
    bot.strikes[key] = CL

    def close(lead_bp):
        for s in range(Tc + 228, Tc + 298):
            bot.st.prices["btc"].cl_by_sec[s] = CL * (1 + lead_bp * 1e-4)
        bot._provisional(key)
        return bot.risk["provisional"].get(key)
    assert close(0.6) is None                                                # inside three errors of 0.23 bp: Gamma decides
    assert close(2.0) == pytest.approx(1.0)


@pytest.mark.parametrize("change,reason", [
    ("unchanged", None), ("noise", "p"), ("frozen", "pyth_frozen"), ("bad_strike", "no_strike"), ("reversal", "binance_against")])
def test_live_order_path_on_pyth(account, change, reason):                  # noqa: F811
    """The last check before a real order (reports/145) with Pyth prices: what changed while the order was being prepared stops it."""
    bot, now, px = setup_decision(account)
    bot.feed, bot.ref = "pyth", PythRef(["btc"])
    bot.ref.errs["btc"].extend((START - 300 * i, 0.1) for i in (3, 2, 1))
    bot.strikes.pop(KEY)
    bot.ref.strikes[("btc", START)] = 100.
    for sec in px.cl_by_sec:                         # a 6 bp lead (5 bp are 94.98 % with the error of Pyth, 95.0 % without: no entry)
        px.cl_by_sec[sec] = 100.06
    px.cl_last = (100.06, *px.cl_last[1:])

    def move():
        now[0] += .02
        if change == "noise":                        # Pyth has just been 8 bp wrong
            bot.ref.errs["btc"].append((START, 8.0))
        elif change == "frozen":
            bot.ref.frozen["btc"] = int(now[0])
        elif change == "bad_strike":
            bot.ref.bad.add(("btc", START))
        elif change == "reversal":
            px.on_binance(99.985, lock.now_ms() - 1)

    client = SmallSinglePost(move)
    use_single_post(bot, client)
    asyncio.run(run_decision(bot))
    assert len(client.prepared) == 1 and not bot.pending and not bot._unconfirmed
    if reason is None:
        assert len(client.posted) == 1 and KEY in bot.entries
        assert dict(bot.j.events)["lock_entry"]["basis_bp"] == NOISE_BP["btc"]
        assert dict(bot.j.events)["strike"]["src"] == "published"
    else:
        assert not client.posted and not bot.entries
        assert dict(bot.j.events)["order_suppressed"]["reason"] == "signal:" + reason


def test_fetch_strike_asks_past_the_cache(monkeypatch):
    seen = []

    def get_json(url, params):
        seen.append(params)
        return [{"eventMetadata": {"priceToBeat": "45123.5"}}] if params["n"] else [{"eventMetadata": None}]
    monkeypatch.setattr(gamma, "get_json", get_json)
    assert gamma.fetch_strike("s", 0) is None and gamma.fetch_strike("s", 5) == 45123.5
    assert seen == [{"slug": "s", "n": 0}, {"slug": "s", "n": 5}]
    for bad in ([], [{}], [{"eventMetadata": {"priceToBeat": "x"}}], [{"eventMetadata": {"priceToBeat": -1}}], [{"eventMetadata": {"priceToBeat": True}}]):
        monkeypatch.setattr(gamma, "get_json", lambda u, p, b=bad: b)
        assert gamma.fetch_strike("s", 1) is None


def test_the_twin_journals_its_raw_prints_once_a_minute(tmp_path):
    """reports/160: every whole minute once, per coin, missing seconds as null; one paper unit only, never a live one."""
    bot = make_bot(tmp_path)
    for s in range(T0 - 130, T0 + 65):
        if s != T0 - 50:
            bot.ref.on_print("btc", s, 100.0 + s % 60)
    bot.journal_prints(T0 + 4.9)                               # the minute of T0 - 60 is not 5 s old yet
    bot.journal_prints(T0 + 30.0)
    bot.journal_prints(T0 + 40.0)                              # nothing new
    bot.journal_prints(T0 + 66.0)
    rows = [r for r in journal(tmp_path) if r["type"] == "pyth_prints"]
    assert T0 % 60 == 0 and [r["s0"] - T0 for r in rows] == [-180, -120, -60, 0] and {r["asset"] for r in rows} == {"btc"}
    assert rows[2]["v"] == [None if i == 10 else 100.0 + i for i in range(60)]          # the prices as they came, not moved to Chainlink's scale
    assert sum(x is not None for x in rows[0]["v"]) == 10
    on = [p for p in sorted(glob.glob("config/lock*.toml")) if lock.load_lock_config(p).execution.pyth_journal]
    assert on == ["config/lock15_tier.toml"]
    with pytest.raises(ValueError, match="pyth_journal"):
        lock.load_lock_config("config/lock15_live.toml", overrides={"execution": {"pyth_journal": True}})


def test_messages_and_loader():
    m = notify.event_message("cl_blind", {"age_s": 130, "feed": "pyth"}, mode="live")
    assert "Pyth" in m and "130" in m
    assert "Pyth" in notify.event_message("cl_back", {"after_s": 600, "feed": "pyth"}, mode="live")
    assert "Chainlink" in notify.event_message("cl_back", {"after_s": 600, "feed": "polybolt"}, mode="live")
    for feed in ("pyth", "auto"):
        assert lock.load_lock_config(overrides={"execution": {"cl_feed": feed}}).execution.cl_feed == feed
    with pytest.raises(ValueError, match="cl_feed"):
        lock.load_lock_config(overrides={"execution": {"cl_feed": "kraken"}})


def test_real_money_configs_change_their_price_source_only_on_purpose():
    """Which live bots may trade on Pyth is the owner's decision (reports/159)."""
    on = []
    for path in sorted(glob.glob("config/*.toml")):
        with open(path, "rb") as f:
            ex = (tomllib.load(f).get("execution") or {})
        if ex.get("mode") == "live" and ex.get("cl_feed") in ("pyth", "auto"):
            on.append(path)
    assert on == ["config/lock15_live.toml"]                                # the 15m steps only: the early snipers wait for the key
    with open("config/lock15_live.toml", "rb") as f:
        assert tomllib.load(f)["execution"]["pyth_max_shares"] == 5


def test_running_paper_units_get_a_price_without_a_chainlink_key(monkeypatch):
    """reports/160 (owner 23 Dec): every paper lock unit that runs on the server and reads the resolution feed takes Pyth while there is no key."""
    import re
    monkeypatch.delenv(feeds.CHAINLINK_KEY_ENV, raising=False)
    text = open("deploy/install_units.sh").read()
    auto = re.search(r'(?m)^AUTOSTART="([^"]*)"', text).group(1).split()
    assert "pmbot-lock-15-tier" in auto
    on = []
    for u in auto:
        unit = open(f"deploy/{u}.service").read()
        if "run_lock.py" not in unit:                                      # reports/165: the GPU paper log is no lock bot
            continue
        cfg = lock.load_lock_config(re.search(r"--config (\S+)", unit).group(1))
        if "--live" in unit or cfg.lock.zone in ("above", "range", "touch", "daily", "hour"):       # these resolve by Binance and read nothing else
            continue
        assert lock.resolve_cl_feed(cfg.execution.cl_feed, os.environ) == "pyth", u
        assert set(cfg.lock.assets) & set(PYTH_COINS), u
        on.append(u)
    assert len(on) == 8                                                      # without pmbot-lock-15-early-alt, retired


@pytest.mark.parametrize("name,dur", [("lock_1h_early", 3600), ("lock_4h_early", 14400), ("lock_1d_early", 86400)])
def test_long_windows_on_pyth_trade_on_the_published_strike(name, dur, tmp_path, monkeypatch):
    """reports/160: the paper 1h / 4h / 1d units as they run on the server without a key: the strike of a window that began long before the
    prints comes from Gamma during the window, a coin without a Pyth price (HYPE) is neither asked nor bought, and the lead carries the error."""
    from pmbot.bot.journal import Journal
    from pmbot.bot.state import Book
    monkeypatch.delenv(feeds.CHAINLINK_KEY_ENV, raising=False)
    cfg = lock.load_lock_config(f"config/{name}.toml", overrides={
        "journal_dir": str(tmp_path), "risk": {"state_file": str(tmp_path / "s.json"), "kill_file": ""}})
    bot = lock.LockBot(cfg, Journal(str(tmp_path / "j")))
    assert bot.feed == "pyth" and "hype" in cfg.lock.assets and "hype" not in bot.ref.assets
    now = int(time.time())
    start = now + 600 - dur                                             # 10 minutes before the end: inside the decision zone
    asked = []

    def event(slug):
        asked.append(slug)
        return {"eventMetadata": {"priceToBeat": str(CL)}}
    monkeypatch.setattr(lock, "fetch_event", event)
    for a in ("btc", "hype"):
        bot.meta[f"{a}-{start}"] = {"slug": f"{a}-updown-x-{start}"}
        bot.st.add_window(SimpleNamespace(asset=a, start=start, slug=f"{a}-x", cond="0x", token_up=a + "u", token_down=a + "d", key=f"{a}-{start}"))
        for t, ask in ((a + "u", 0.99), (a + "d", 0.02)):
            bot.st.books[t] = Book()
            bot.st.books[t].asks = {ask: 300.0}
        bot.st.feed_alive["clob"][a] = now * 1000
    px = bot.st.prices["btc"]
    asyncio.run(bot.fetch_published(now))
    assert asked == []                                                  # no price yet (the offset is unknown): nothing to compare a strike with
    lead = 30e-4
    for s in range(now - 200, now + 1):
        bot.ref.on_print("btc", s, CL * math.exp(lead) * (1 + 1e-6 * (s % 2)))
    for k in range(4):
        bot.ref.gaps["btc"].append((now - 300 * (4 - k), 0.0))
    feeds.pyth_rebase(bot.st, bot.ref, "btc", now)
    assert feeds.pyth_apply(bot.st, bot.ref, "btc", now, now * 1000)
    asyncio.run(bot.fetch_published(now))
    assert asked == [f"btc-updown-x-{start}"] and bot.published == {f"btc-{start}": CL}
    h = bot.hsig["btc"]
    h.last_sec, h.last_v, h.buckets = now - 1, px.cl_last[0], {(now - 1) // 60: [3600 * 4e-10, 3600]}      # an hour of 0.2 bp seconds
    for k in range(60):
        px.bn_hist.append((now * 1000 - 5000 + k * 100, CL * math.exp(lead)))
    px.bn_last_rx = now * 1000
    bot.st.feed_alive["binance"] = now * 1000

    async def go():
        await bot.decide_once(now * 1000 + 100)
        await asyncio.sleep(0.4)
    asyncio.run(go())
    bot.j.close()
    ev = journal(tmp_path)
    got = [r for r in ev if r.get("type") == "lock_entry"]
    assert [r["key"] for r in got] == [f"btc-{start}"] and got[0]["basis_bp"] == NOISE_START_BP, [r for r in ev if r.get("type") != "start"][-4:]
    assert {r.get("why") for r in ev if str(r.get("key", "")).startswith("hype")} <= {"no_strike"}


# ---------------------------------------------------------------- what the owner sees in Telegram (23 Dec)
def steps_config(tmp_path, monkeypatch, feed):
    """The real config of the live 15m steps with another price source, as notify reads it."""
    with open("config/lock15_live.toml", "rb") as f:
        conf = tomllib.load(f)
    conf["execution"].update(cl_feed=feed, pyth_max_shares=5)
    monkeypatch.setattr(notify.ops, "unit_config", lambda u: "config/lock15_live.toml")
    monkeypatch.setattr(notify.ops, "load_toml", lambda p: conf)


def test_status_line_shows_the_size_and_the_price_the_bot_really_uses(tmp_path, monkeypatch):
    steps_config(tmp_path, monkeypatch, "auto")
    monkeypatch.delenv(feeds.CHAINLINK_KEY_ENV, raising=False)
    assert notify.limits("pmbot-lock-15-live") == "оценка модели от 93% · запрос до 5 акций · цены Pyth · одно окно · личный стоп −$16 в день"
    monkeypatch.setenv(feeds.CHAINLINK_KEY_ENV, "k")              # with the key the full sizes are back by themselves
    full = notify.limits("pmbot-lock-15-live")
    assert "15 при 95%+" in full and "Pyth" not in full


def test_status_card_says_that_a_live_bot_waits_for_the_key(tmp_path, monkeypatch):
    s = dict(unit="pmbot-lock-15-live", state="active", settles=0, wins=0, losses=0, pnl_today=0.0, pnl_all=None, pnl_by_day={}, open_worst=0, killed=False)
    monkeypatch.delenv(feeds.CHAINLINK_KEY_ENV, raising=False)
    steps_config(tmp_path, monkeypatch, "polybolt")
    assert any("ждёт ключ Chainlink" in x for x in notify._card(s, True)) and not any("ждёт ключ" in x for x in notify._card(s, False))
    steps_config(tmp_path, monkeypatch, "auto")
    assert not any("ждёт ключ" in x for x in notify._card(s, True))
    monkeypatch.setenv(feeds.CHAINLINK_KEY_ENV, "k")
    steps_config(tmp_path, monkeypatch, "polybolt")
    assert not any("ждёт ключ" in x for x in notify._card(s, True))


def test_price_feed_in_telegram_is_the_choice_of_the_bot(monkeypatch):
    for key in (None, " ", "k"):
        monkeypatch.delenv(feeds.CHAINLINK_KEY_ENV, raising=False)
        if key is not None:
            monkeypatch.setenv(feeds.CHAINLINK_KEY_ENV, key)
        env = {} if key is None else {feeds.CHAINLINK_KEY_ENV: key}
        for feed in ("pyth", "auto", "polybolt", "both"):
            got = notify.price_feed({"execution": {"cl_feed": feed}})
            assert (got == "pyth") == (lock.resolve_cl_feed(feed, env) == "pyth")
            assert (got == "") == (got != "pyth" and feeds.chainlink_key(env) is None)


def test_start_message_names_the_price(monkeypatch):
    cfg = {"execution": {"pyth_max_shares": 5}}
    cold = notify.event_message("start", {"mode": "live", "feed": "pyth", "cold": True, "key_set": False, "config": cfg}, unit="pmbot-lock-15-live", mode="live")
    assert "Pyth" in cold and "до 5 акций" in cold and "~15 минут" in cold and "LIVE" in cold
    warm = notify.event_message("start", {"mode": "live", "feed": "pyth", "cold": False, "key_set": False, "config": cfg}, unit="pmbot-lock-15-live", mode="live")
    assert "Pyth" in warm and "15 минут" not in warm
    blind = notify.event_message("start", {"mode": "live", "feed": "polybolt", "key_set": False}, unit="pmbot-lock-15-early-live", mode="live")
    assert "ждёт ключ Chainlink" in blind
    plain = notify.event_message("start", {"mode": "live", "feed": "polybolt", "key_set": True}, unit="pmbot-lock-15-early-live", mode="live")
    assert "Pyth" not in plain and "ключ" not in plain


def alarm_at(bot, monkeypatch, seconds, *, raw=False):
    """The kinds journalled by status passes `seconds` after the start (one pass each)."""
    kinds, passes, t0 = [], iter(seconds), bot._cl_t0
    real_sleep = asyncio.sleep

    async def sleep(s):
        t = next(passes, None)
        if t is None:
            bot._stop = True
            t = seconds[-1]
        if raw:
            bot.st.feed_alive["pyth"] = t0 + t * 1000
        monkeypatch.setattr(lock, "now_ms", lambda: t0 + t * 1000)
        await real_sleep(0)
    monkeypatch.setattr(lock.asyncio, "sleep", sleep)
    monkeypatch.setattr(bot.j, "log", lambda kind, **kw: kinds.append((kind, kw)) if kind.startswith("cl_") else None)
    asyncio.run(bot.status_loop())
    monkeypatch.setattr(lock.asyncio, "sleep", real_sleep)
    return kinds


def test_cold_start_without_raw_pyth_warns_once_before_calibration(tmp_path, monkeypatch):
    bot = make_bot(tmp_path, cl_blind_alert=True)
    kinds = alarm_at(bot, monkeypatch, [119, 120, 150, 300])
    assert [k for k, _ in kinds] == ["cl_blind"]
    rec = kinds[0][1]
    assert rec["age_s"] == 120 and rec["raw_stale"]
    assert "Pyth не поступают" in notify.event_message("cl_blind", rec, mode="live")
    # Raw prints alone cannot restore the decision price.
    bot._stop = False
    assert alarm_at(bot, monkeypatch, [330], raw=True) == []
    bot._stop = False
    bot.st.prices["btc"].on_pyth(bot._cl_t0 // 1000 + 360, CL, CL, bot._cl_t0 + 360000)
    assert [k for k, _ in alarm_at(bot, monkeypatch, [360], raw=True)] == ["cl_back"]


def test_the_warm_up_of_a_cold_start_is_not_an_outage(tmp_path, monkeypatch):
    limit = lock.CL_BLIND_S + lock.PYTH_WARM_S
    bot = make_bot(tmp_path, cl_blind_alert=True)
    assert bot._cl_cold and alarm_at(bot, monkeypatch, [130, 600, limit - 30], raw=True) == []
    bot = make_bot(tmp_path, cl_blind_alert=True)
    kinds = alarm_at(bot, monkeypatch, [600, limit + 5], raw=True)
    assert [k for k, _ in kinds] == ["cl_blind"] and kinds[0][1]["feed"] == "pyth" and kinds[0][1]["age_s"] == limit + 5
    msg = notify.event_message("cl_blind", kinds[0][1], mode="live")
    assert "18 мин" in msg and "Gamma" in msg
    now = time.time()                                          # a restart with saved offsets has a price at once: the short limit
    (tmp_path / "s.json").write_text(json.dumps({"pyth": {"btc": {"gaps": [[now - 300 * i, 0.5] for i in range(3)], "errs": []}}}))
    bot = make_bot(tmp_path, cl_blind_alert=True)
    assert not bot._cl_cold and [k for k, _ in alarm_at(bot, monkeypatch, [130])] == ["cl_blind"]


def test_the_alarm_of_the_chainlink_feed_is_unchanged(tmp_path, monkeypatch):
    bot = make_bot(tmp_path, cl_feed="polybolt", cl_blind_alert=True)
    assert not bot._cl_cold and [k for k, _ in alarm_at(bot, monkeypatch, [130])] == ["cl_blind"]


# ---------------------------------------------------------------- volatility after an outage (23 Dec)
def feed_sigma(bot, t0, n, v0):
    """n prints from t0 on that move by half a bp every second."""
    for s in range(t0, t0 + n):
        bot.ref.on_print("btc", s, v0 * (1 + 5e-5 * (s % 2)))
        bot._update_sigma()                                                # the bot does it on every pass
    return bot.sig["btc"]


def test_volatility_starts_over_after_a_long_hole_in_the_prints(tmp_path):
    bot = make_bot(tmp_path)
    calm = feed_sigma(bot, T0, 1000, CL).sigma()
    assert calm * 1e4 == pytest.approx(0.5, abs=0.01)
    o = feed_sigma(bot, T0 + 1060, 30, CL * 1.0005)                       # a minute without prints: one return, as the tables count it
    assert o.n == 1089 and o.sigma() > calm
    o = feed_sigma(bot, T0 + 1090 + 2 * 86400, 200, CL * 1.03)            # two days later and 3 % higher: a new estimate
    assert o.n < bot.cfg.lock.min_sigma_prints                             # no entry before 15 minutes of new prints
    o = feed_sigma(bot, T0 + 1290 + 2 * 86400, 800, CL * 1.03)
    assert o.n >= bot.cfg.lock.min_sigma_prints and o.sigma() * 1e4 == pytest.approx(0.5, abs=0.01)


def test_volatility_survives_a_restart_but_not_the_state_of_the_old_code(tmp_path):
    bot = make_bot(tmp_path)
    o = feed_sigma(bot, int(time.time()) - 1000, 1000, CL)
    bot._save_state()
    again = make_bot(tmp_path).sig["btc"]
    assert (again.n, again.last_sec) == (o.n, o.last_sec) and again.sigma() == pytest.approx(o.sigma())
    d = json.loads((tmp_path / "s.json").read_text())
    del d["sigma"]["btc"]["gap_s"]                                         # what the bots wrote until now: it may hold a two-day jump
    (tmp_path / "s.json").write_text(json.dumps(d))
    assert make_bot(tmp_path).sig["btc"].n == 0
