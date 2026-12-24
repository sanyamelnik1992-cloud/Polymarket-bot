"""Signal alignment and oracle provenance. Deterministic feeds, no external orders."""
import asyncio
import datetime as dt
import json
import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest

from pmbot.bot import feeds, lock
from pmbot.bot.state import AssetPrices, State
from pmbot.lockmodel import Tables


def test_reference_only_changed_for_15m_steps_and_twins():
    for name in ("lock15_live", "lock15_tier", "lock15_alt", "lock15_early_live",
                 "lock_1h_early_live", "lock_4h_early_live", "lock_1d_early_live"):
        cfg = lock.load_lock_config(f"config/{name}.toml")
        assert cfg.execution.cl_feed == ("auto" if name in ("lock15_live", "lock15_tier") else "polybolt")     # reports/159
        assert cfg.lock.bn_reference_ms == (999 if "early" in name else 0)
    for name in ("lock_live", "lock_1h_tier", "lock15_early"):
        assert lock.load_lock_config(f"config/{name}.toml").lock.bn_reference_ms == 999
    for invalid in (-1, 1, 1000, True, .1, "0"):
        with pytest.raises(ValueError, match="bn_reference_ms"):
            lock.load_lock_config(overrides={"lock": {"bn_reference_ms": invalid}})


def test_reference_requires_a_recent_tick_at_or_before_oracle_time():
    px = AssetPrices()
    c = lock.LockCfg(bn_reference_ms=0)
    cl = (100., 10000, 10800)
    def at(now=10800):
        return lock.bn_reference(c, px.bn_mid_at, cl, now)
    assert at() is None
    px.on_binance(101., 8499)                  # over 1.5 s before the oracle time
    px.on_binance(102., 10001)                 # receipt after the label is not a reference
    assert at() is None
    px.bn_hist.clear()
    assert at() is None
    px.on_binance(101., 8500)
    px.on_binance(102., 10400)
    assert at() == 101.
    px.bn_hist.clear()
    px.on_binance(101., 10000)
    px.on_binance(102., 10400)
    px.on_binance(103., 10900)
    assert at() == 101. and at(9999) is None
    assert lock.bn_reference(c, px.bn_mid_at, None, 10800) is None
    legacy = replace(c, bn_reference_ms=999)
    assert lock.bn_reference(legacy, px.bn_mid_at, cl, 10800) == 102.  # future recorder tick is invisible
    assert lock.bn_reference(legacy, px.bn_mid_at, cl, 11200) == 103.


@pytest.mark.parametrize("lead,mid_at_ts,was,aligned", [(5., 100.008, True, False), (4.5, 99.992, False, True)])
def test_alignment_can_both_reject_and_admit_a_signal(lead, mid_at_ts, was, aligned):
    cfg = lock.load_lock_config("config/lock15_live.toml")
    tables = Tables(cfg.lock.tables)
    tc = 1794000000
    ts = (tc + 240) * 1000
    now = ts + 800
    px = AssetPrices()
    for d in (-3, -2, -1, 0):
        px.on_chainlink(100 * (1 + lead * 1e-4), ts + d * 1000, ts + d * 1000 + 750)
    for d, v in [(-3000, 100.), (-500, 100.), (-10, mid_at_ts), (500, 100.)]:
        px.on_binance(v, ts+d)
    for offset, expected in [(999, was), (0, aligned)]:
        c = replace(cfg.lock, bn_reference_ms=offset)
        ref = lock.bn_reference(c, px.bn_mid_at, px.cl_last, now)
        signal, ctx = lock.decide(c, tables, "btc", tc, 100., now, px.cl_by_sec, px.cl_last, .5e-4,
                                  px.bn_mid(), ref, px.bn_mid_at(now-1000), px.bn_mid_at(now-3000),
                                  (.90, 50), (.06, 50))
        assert signal and signal["side"] == "U" and ctx["p_cl"] >= c.agree
        assert bool(signal["p"] >= cfg.risk.min_signal_p) is expected


@pytest.mark.parametrize("ts_age,rx_age,stale", [(3600, 2600, False), (3650, 1, True),
                                                (1500, 2601, True), (-20, 0, True), (500, -1, True)])
def test_both_time_labels_checked(ts_age, rx_age, stale):
    now = 20000
    assert lock._cl_stale(lock.LockCfg(), now, (101., now-ts_age, now-rx_age)) is stale


def update(source="chainlink", value="74200", ts=10000):
    payload = SimpleNamespace(symbol="BTC/USD", value=value, timestamp=dt.datetime.fromtimestamp(ts / 1000, dt.timezone.utc))
    if source is not None:
        payload.source = source
    return SimpleNamespace(type="update", topic="prices.crypto", payload=payload)


def test_non_chainlink_and_invalid_prices_are_never_oracle_prints():
    assert feeds.pb_event_print(update(), ["btc"]) == ("btc", 74200., 10000)
    for src in ("pyth", "unknown", "binance", "", None):
        assert feeds.pb_event_print(update(src), ["btc"]) is None
    for val in ("nan", "inf", "-inf", 0, True, -1., "?", None):
        assert feeds.pb_event_print(update(value=val), ["btc"]) is None
    assert feeds.pb_event_print(update(ts=0), ["btc"]) is None


def test_provider_pinned_and_stale_replay_cannot_refresh_socket(monkeypatch):
    state = State(["btc"])
    calls = []
    events = iter([update("pyth"), update(ts=12000), update(ts=5000), update(), update(value=1.)])
    def snapshots():
        px = state.prices["btc"]
        return px.cl_last, state.feed_alive.get("polybolt")
    received = []
    class Stream:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def __aiter__(self):
            for e in events:
                yield e
                received.append(snapshots())

    async def subscribe(specs):
        calls.extend(specs)
        return Stream()

    monkeypatch.setitem(sys.modules, "polymarket.streams", SimpleNamespace(CryptoPriceSpec=SimpleNamespace))
    times = iter(range(11000, 11005))
    monkeypatch.setattr(feeds, "now_ms", lambda: next(times))
    asyncio.run(feeds.polybolt_feed(state, alive=lambda: len(received) < 5, client=SimpleNamespace(subscribe=subscribe)))
    assert len(calls) == 1 and calls[0].symbols == ["btcusd"] and calls[0].provider == "chainlink"
    assert received[:2] == [(None, None), (None, None)]
    assert received[2][1] is None
    assert received[3] == received[4] == ((74200., 10000, 11003), 11003)
    assert state.prices["btc"].cl_by_sec == {5: 74200., 10: 74200.}


def test_retired_rtds_price_channel_does_not_loop(monkeypatch):
    state = State(["btc"])
    calls = []
    class WS:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def send(self, msg):
            calls.append(json.loads(msg))

        async def recv(self):
            return json.dumps({"statusCode": 400, "body": {"message": "Price topics moved to PolyBolt"}})
    monkeypatch.setattr(feeds.websockets, "connect", lambda *a, **kw: WS())
    asyncio.run(asyncio.wait_for(feeds.rtds_feed(state), timeout=.5))
    assert len(calls) == 1 and state.feed_alive["rtds"] == 0


def test_paper_records_legacy_only_opportunity_once_without_mutating_primary(tmp_path, monkeypatch):
    cfg = lock.load_lock_config("config/lock15_tier.toml", overrides={"lock": {"bn_agree": 0.0},
        "risk": {"state_file": str(tmp_path / "paper.json")}, "execution": {"cl_feed": "polybolt"}})
    events = []
    journal = SimpleNamespace(log=lambda name, **kw: events.append((name, kw)))
    bot = lock.LockBot(cfg, journal, broker=SimpleNamespace(mode="paper"))
    w = lock.Window("btc", 1794000000, "s", "c", "u", "d", 1794000900)
    bot.st.add_window(w)
    tc = bot.anchor(w.start)
    ts = (tc + 240) * 1000
    now = ts + 800
    px = bot.st.prices["btc"]
    for d in (-3, -2, -1, 0):
        px.on_chainlink(100.05, ts + d * 1000, ts + d * 1000 + 750)
    for d, v in [(-3000, 100.), (-500, 100.), (-10, 100.008), (500, 100.)]:
        px.on_binance(v, ts+d)
    monkeypatch.setattr(bot, "_book_ask", lambda token: (.90, 50) if token == "u" else (.06, 50))
    bot.sig["btc"] = SimpleNamespace(n=5000, sigma=lambda: .5e-4)
    args = (w, tc, 100., now, px, px.cl_last, 100., 100.008)
    sig, ctx = bot._directional_signal(*args)
    assert sig["p"] < .95 and ctx["bn_reference_ms"] == 0 and ctx["bn_move_bp"] < -.79
    bot._shock_cache.clear()
    bot.cfg.execution.mode = "live"
    bot._paper_reference(*args, sig, ctx)
    assert not events
    bot.cfg.execution.mode = "paper"
    bot._paper_reference(*args, sig, ctx)
    bot._paper_reference(*args, sig, ctx)
    assert len(events) == 1 and events[0][0] == "lock_reference"
    pair = events[0][1]
    assert pair["legacy"]["p"] >= .95 > pair["aligned"]["p"] == sig["p"]
    assert not bot.pending and not bot.entries and not bot._shock_cache and not bot.stats["signals"]


def test_recorder_replay_uses_actual_window_end_and_received_ticks(tmp_path, monkeypatch):
    import pandas as pd
    from scripts import replay_lock
    from pmbot.config import BINANCE_SYMBOL, CHAINLINK_SYMBOL

    t0 = 1794000000
    t = (t0 + 840) * 1000
    prefix = str(tmp_path / "tape")
    markets = tmp_path / "m.parquet"
    pd.DataFrame([{"asset": "btc", "window_start": t0, "winner": "Up"}]).to_parquet(markets)
    with open(prefix + "_chainlink.jsonl", "w") as f:
        for rx in [t-20, t-10]:
            print(json.dumps({"sym": CHAINLINK_SYMBOL["btc"], "ts": t-800, "rx": rx, "v": 99.9}), file=f)
    with open(prefix + "_binance.jsonl", "w") as f:
        for rx, mid in [(t-820, 100.), (t-10, 101.), (t+50, 102.)]:
            print(json.dumps({"sym": BINANCE_SYMBOL["btc"], "rx": rx, "bid": mid, "ask": mid}), file=f)
    with open(prefix + "_tob.csv", "w") as f:
        print("k,rx,ask,ask_sz,ask2,ask2_sz", file=f)
        print(f"btc-{t0}-U,{t-1},0.9,100,0.91,100", file=f)
    seen = []
    def decision(c, tables, asset, tc, k, now, by_sec, last, sigma, mid, ref, *args, **kwargs):
        seen.append((tc, now, last[2], mid, ref))
        return {"side": "U", "limit": .91, "p": .94 if now == t else .96}, {}
    monkeypatch.setattr(replay_lock, "decide", decision)
    result = replay_lock.main(prefix, markets, "config/lock15_live.toml", shares=40.0)
    assert seen == [(t0+600, t, t-20, 101., 100.), (t0+600, t+100, t-20, 102., 100.)]
    assert result.sh.to_list() == [15] and result.won.to_list() == [True]       # the live request ceiling (reports/154)


def test_silent_subscription_reconnects_and_releases_old_stream(monkeypatch):
    state, attempts, closed = State(["btc"]), [], []
    timeout, sleep = asyncio.timeout, asyncio.sleep

    class Silent:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            closed.append(self)

        async def __aiter__(self):
            await asyncio.Future()
            yield update()

    async def subscribe(specs):
        attempts.append(Silent())
        return attempts[-1]

    monkeypatch.setitem(sys.modules, "polymarket.streams", SimpleNamespace(CryptoPriceSpec=SimpleNamespace))
    monkeypatch.setattr(feeds.asyncio, "timeout", lambda s: timeout(.005 if s == 15 else s))
    monkeypatch.setattr(feeds.asyncio, "sleep", lambda s: sleep(0))
    coro = feeds.polybolt_feed(state, alive=lambda: len(attempts) < 2, client=SimpleNamespace(subscribe=subscribe))
    asyncio.run(asyncio.wait_for(coro, timeout=1))
    assert len(attempts) == 2 and closed == attempts
    assert not state.prices["btc"].cl_last and not state.feed_alive.get("polybolt")
