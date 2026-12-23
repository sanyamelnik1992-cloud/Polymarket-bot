"""v8 (reports/117, round 2 of the 4-5 Dec 2026 maker debate): the v7 ladder with a GAP GATE, a FEED GUARD, the cancel in its own task and the
forward-test fields. PAPER only (the ladder cannot be live). Every new key is OFF at its default: a unit that does not name the keys is exactly
what it was, and the live snipers share this code base."""
import asyncio
import dataclasses
import glob
import json
import os
import re
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import notify, ops  # noqa: E402
from pmbot.bot import feeds, lock  # noqa: E402
from pmbot.bot.fairmaker import MakerCfg, load_maker_config, load_maker_live_config  # noqa: E402
from pmbot.bot.paper import HONEST_KNOWN_MS  # noqa: E402
from pmbot.bot.state import State  # noqa: E402
from test_maker_ladder import ladder_bot, prices, run, set_mid, V7  # noqa: E402
from test_maker_live import LIVE, V2  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
V8 = os.path.join(ROOT, "config", "maker_v8.toml")
KEYS = ("gap_min_c", "gap_mode", "feed_guard_ms", "feed_silent_ms", "feed_hold_s", "log_feed", "cancel_task")
V8_WANT = {"gap_min_c": 4.0, "gap_mode": "G2", "feed_guard_ms": 250, "feed_silent_ms": 300, "feed_hold_s": 1.0, "log_feed": True, "cancel_task": True}


def feed(bot, now, lag, silent_ms=0):
    """The futures feed as of `now`: alive, its last message `silent_ms` old, the exchange stamp `lag` ms behind the local clock."""
    t = now - silent_ms
    bot.st.feed_alive["binance"] = now
    bot.st.feed_alive["binance_fut"] = t
    bot.st.feed_alive["clob"]["btc"] = now
    bot.st.fut_lag["btc"] = (t, lag, t - lag)


# ---------------------------------------------------------------- nothing changes for a unit that does not name the keys
def test_no_existing_config_names_the_new_keys_and_the_defaults_are_off():
    for f in sorted(glob.glob(os.path.join(ROOT, "config", "*.toml"))):
        if os.path.basename(f) in ("maker_v8.toml", "maker_v8n.toml"):     # v8 and its twin on the NEX answer times (reports/155)
            continue
        text = open(f).read()
        for k in KEYS:
            assert not re.search(rf"^\s*{k}\s*=", text, re.M), (f, k)
    mm = MakerCfg()
    assert (mm.gap_min_c, mm.gap_mode, mm.feed_guard_ms, mm.feed_silent_ms, mm.feed_hold_s, mm.log_feed, mm.cancel_task) == \
        (0.0, "G2", 0.0, 0.0, 1.0, False, False)


def test_a_unit_without_the_keys_is_exactly_the_old_ladder(tmp_path, monkeypatch):
    seen = []

    async def stub(st, alive, **kw):
        seen.append(kw)
    monkeypatch.setattr(lock, "binance_futures_feed", stub)
    bot, j, w, now, calls = ladder_bot(tmp_path)
    feed(bot, now, 5000, silent_ms=1200)                                  # a late, almost silent feed: v7 does not look
    run(bot.decide_once(now))
    assert prices(bot, w, "U") == [0.69, 0.67, 0.65] and prices(bot, w, "D") == [0.14, 0.12, 0.10] and not calls["cancel"]
    assert all(set(r) == {"key", "side", "rung", "depth", "price", "size", "p", "ref", "eff", "q", "bb", "ba", "rel", "up", "dn", "re", "fav", "fl"}
               for r in j.of("mm_quote"))                                 # no "gap" field
    assert bot.fut_lag_sink() is None and "gap_skip" not in bot.stats and "feed_pulls" not in bot.stats and not bot._cxl_tasks
    run(bot._fut_feed())
    assert seen == [{}]                                                   # the feed is called with no new argument
    set_mid(bot, "U", 0.70)
    run(bot.decide_once(now + 200))
    assert all(set(r) == {"key", "side", "rung", "why", "price"} for r in j.of("mm_cancel")) and not j.of("mm_feed")
    b0 = bot.mm_bids[(w.key, "D", 0)]
    ts = bot.broker.orders[b0["oid"]].live_from + 1
    bot.broker.on_public_trade("D", lambda t: "U" if t == "D" else "D", "SELL", 0.13, 5, ts)
    bot.broker.pump(ts + HONEST_KNOWN_MS[-1] + 1)
    f = j.of("mm_fill")[0]
    assert not ({"feed_age_ms", "bot_px", "exch_ts_lag_ms"} & set(f))


def test_the_futures_feed_records_the_exchange_stamp_only_when_asked(monkeypatch):
    class WS:
        def __init__(self, msgs):
            self.msgs = list(msgs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def recv(self):
            return self.msgs.pop(0)

    def go(sink):
        st = State(["btc"])
        e = int(time.time() * 1000) - 400
        msgs = [json.dumps({"stream": "btcusdt@bookTicker", "data": {"e": "bookTicker", "s": "BTCUSDT", "b": "100.0", "a": "100.2", "E": e, "T": e - 1}})]
        ws = WS(msgs)
        monkeypatch.setattr(feeds.websockets, "connect", lambda *a, **k: ws)
        if sink is None:
            run(feeds.binance_futures_feed(st, lambda: bool(ws.msgs)))
        else:
            run(feeds.binance_futures_feed(st, lambda: bool(ws.msgs), lag_sink=sink))
        return st
    st = go(None)
    assert st.fut_lag == {} and st.fut_prices["btc"].bn_mid() == pytest.approx(100.1) and st.feed_alive["binance_fut"] > 0
    sink = {}
    st = go(sink)
    rx, lag, e = sink["btc"]
    assert 380 <= lag <= 700 and rx - e == lag and st.fut_prices["btc"].bn_mid() == pytest.approx(100.1)


# ---------------------------------------------------------------- the unit
def test_v8_is_v7_plus_the_new_keys_and_is_registered_paper_only():
    c7, m7 = load_maker_config(V7)
    c8, m8 = load_maker_config(V8)
    assert c8.execution.mode == "paper" and c8.execution.paper_honest and c8.lock == c7.lock and c8.lock.assets == ["btc"]
    a, b = dataclasses.asdict(m8), dataclasses.asdict(m7)
    assert {k for k in a if a[k] != b[k]} == {"gap_min_c", "feed_guard_ms", "feed_silent_ms", "log_feed", "cancel_task"}
    assert all(a[k] == V8_WANT[k] for k in KEYS) and m8.ladder_k == m7.ladder_k and m8.ladder_min == m7.ladder_min and m8.ladder_in == m7.ladder_in
    ra, rb = dataclasses.asdict(c8.risk), dataclasses.asdict(c7.risk)
    assert {k for k in ra if ra[k] != rb[k]} == {"state_file"} and c8.risk.daily_loss_limit >= 1e4
    assert c8.journal_dir == "data/journal-maker-v8" and c8.risk.state_file == "data/state/maker_v8.json"
    u = "pmbot-maker-v8"
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    start_once = re.search(r'^START_ONCE="([^"]*)"', inst, re.M).group(1).split()
    paused = re.search(r'^PAUSED="([^"]*)"', inst, re.M).group(1).split()
    svc = open(os.path.join(ROOT, "deploy", f"{u}.service")).read()
    assert "scripts/run_maker.py --config config/maker_v8.toml" in svc and "--live" not in svc and "CPUWeight=20" in svc and "Nice=10" in svc
    assert u in start_once and u not in paused and f" {u} " in inst and f" {u} " in open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    assert u in ops.BOT_UNITS and not ops.unit_is_live(u)
    assert ops.bot_paths(u) == ("data/journal-maker-v8", "data/state/maker_v8.json", "paper")
    assert u in notify.BOTS and u in notify.PAPER_MAKERS and u not in notify.TWINS and u not in notify.TWINS.values()


def test_bad_values_and_the_keys_on_a_non_ladder_unit_are_refused():
    for bad in ({"gap_min_c": -1.0}, {"gap_min_c": 31.0}, {"gap_mode": "G3"}, {"feed_guard_ms": 10.0}, {"feed_silent_ms": 20.0}, {"feed_hold_s": 99.0}):
        with pytest.raises(ValueError):
            load_maker_config(V7, overrides={"maker": bad})
    for k, v in (("gap_min_c", 4.0), ("feed_guard_ms", 250.0), ("log_feed", True), ("cancel_task", True), ("gap_mode", "G1")):
        with pytest.raises(ValueError):
            load_maker_config(V2, overrides={"maker": {k: v}})            # v2 is not a ladder
        with pytest.raises(ValueError):
            load_maker_live_config(LIVE, live_flag=True, overrides={"maker": {k: v}})     # and a live maker is never a ladder


# ---------------------------------------------------------------- the gap gate
def test_the_gap_gate_lays_rungs_only_where_fair_and_mid_are_far_apart(tmp_path):
    ref, jr, wr, nr, _ = ladder_bot(tmp_path / "ref")
    run(ref.decide_once(nr))
    q = {r["side"]: r for r in jr.of("mm_quote") if r["rung"] == 0}
    gu, gd = 100 * (q["U"]["p"] - 0.725), 100 * (q["D"]["p"] - 0.17)
    assert 7.0 <= gu <= 8.5 and 2.0 <= gd <= 3.5                          # Up: fair ~0.803 over a 0.725 mid; Down: ~0.197 over 0.17
    for thr, mode, want_u, want_d in ((5.0, "G2", True, False), (5.0, "G1", True, False), (2.0, "G2", True, True), (9.0, "G2", False, False)):
        bot, j, w, now, calls = ladder_bot(tmp_path / f"{mode}{thr}", maker={"gap_min_c": thr, "gap_mode": mode})
        run(bot.decide_once(now))
        assert bool(prices(bot, w, "U")) == want_u and bool(prices(bot, w, "D")) == want_d, (thr, mode)
        assert bot.stats["gap_skip"] == (0 if want_u and want_d else 1 if want_u != want_d else 2)
    # the token that is RICH (fair under the mid): G2 bids it (far under the mid, anchored on fair), G1 does not
    for mode, want in (("G2", True), ("G1", False)):
        bot, j, w, now, calls = ladder_bot(tmp_path / f"rich{mode}", maker={"gap_min_c": 4.0, "gap_mode": mode})
        set_mid(bot, "U", 0.85)                                           # Up's fair ~0.803 is 4.7 c UNDER its mid
        run(bot.decide_once(now))
        assert bool(prices(bot, w, "U")) == want and not prices(bot, w, "D")
        if want:
            assert prices(bot, w, "U")[0] <= 0.78                          # fair 0.803 less 3 c, not the mid 0.85
    # no book: no quote while the gate is on, a quote when it is off
    bot, j, w, now, calls = ladder_bot(tmp_path / "nobook", maker={"gap_min_c": 1.0})
    bot.st.books["D"].bids.clear()
    run(bot.decide_once(now))
    assert not prices(bot, w, "D") and prices(bot, w, "U")


def test_the_gap_gate_acts_at_placement_only_and_never_pulls_a_resting_rung(tmp_path):
    bot, j, w, now, calls = ladder_bot(tmp_path, maker={"gap_min_c": 5.0})
    run(bot.decide_once(now))
    assert prices(bot, w, "U") == [0.69, 0.67, 0.65] and not prices(bot, w, "D")
    set_mid(bot, "U", 0.78)                                               # the market caught up: the gap is 2.3 c now
    run(bot.decide_once(now + 200))
    assert prices(bot, w, "U") == [0.69, 0.67, 0.65] and not calls["cancel"] and bot.stats["gap_skip"] == 2     # Down skipped in both passes, Up never pulled
    set_mid(bot, "U", 0.70)                                               # rung 0 is nearer than half its depth: pulled as ever
    run(bot.decide_once(now + 400))
    assert [(r["rung"], r["why"]) for r in j.of("mm_cancel")] == [(0, "near")]
    bot._cool.clear()
    set_mid(bot, "U", 0.78)                                               # a missing rung is NOT laid again while the gap is 2.3 c ...
    run(bot.decide_once(now + 600))
    assert prices(bot, w, "U") == [0.67, 0.65]
    ctl, jc, wc, nc, cc = ladder_bot(tmp_path / "ctl")                    # ... but is, without the gate (v7)
    run(ctl.decide_once(nc))
    set_mid(ctl, "U", 0.70)
    run(ctl.decide_once(nc + 400))
    ctl._cool.clear()
    set_mid(ctl, "U", 0.78)
    run(ctl.decide_once(nc + 600))
    assert len(prices(ctl, wc, "U")) == 3


# ---------------------------------------------------------------- the feed guard
def test_the_feed_guard_pulls_everything_while_the_futures_stamp_is_late_then_holds_off(tmp_path):
    bot, j, w, now, calls = ladder_bot(tmp_path, maker={"feed_guard_ms": 250, "feed_hold_s": 1.0})
    assert bot.fut_lag_sink() is bot.st.fut_lag
    feed(bot, now, 120)
    run(bot.decide_once(now))
    assert len(bot.mm_bids) == 6 and not calls["cancel"]                  # 120 ms is its usual lag
    feed(bot, now + 300, 500)                                             # 380 ms over the usual lag
    run(bot.decide_once(now + 300))
    assert not bot.mm_bids and len(calls["cancel"]) == 1 and len(calls["cancel"][0]) == 6      # ONE call for all six
    assert {r["why"] for r in j.of("mm_cancel")} == {"feed_lag"} and [r["why"] for r in j.of("mm_feed")] == ["feed_lag"] and bot.stats["feed_pulls"] == 1
    feed(bot, now + 600, 500)
    run(bot.decide_once(now + 600))                                       # still late: nothing is laid, and no second event
    assert not bot.mm_bids and len(j.of("mm_feed")) == 1
    feed(bot, now + 900, 130)
    run(bot.decide_once(now + 900))                                       # recovered, but inside feed_hold_s of the last bad pass
    assert not bot.mm_bids
    feed(bot, now + 1700, 130)
    run(bot.decide_once(now + 1700))
    assert len(bot.mm_bids) == 6


def test_the_feed_guard_pulls_a_silent_feed_and_the_lag_alone_does_not_matter_when_it_is_off(tmp_path):
    bot, j, w, now, calls = ladder_bot(tmp_path / "silent", maker={"feed_silent_ms": 300})
    feed(bot, now, 100)
    run(bot.decide_once(now))
    assert len(bot.mm_bids) == 6
    feed(bot, now + 500, 100, silent_ms=400)                              # the last futures message is 400 ms old
    run(bot.decide_once(now + 500))
    assert not bot.mm_bids and {r["why"] for r in j.of("mm_cancel")} == {"feed_silent"}
    off, joff, woff, noff, coff = ladder_bot(tmp_path / "off")            # the default: neither guard exists
    feed(off, noff, 100)
    run(off.decide_once(noff))
    feed(off, noff + 500, 9000, silent_ms=400)
    run(off.decide_once(noff + 500))
    assert len(off.mm_bids) == 6 and not coff["cancel"] and not joff.of("mm_feed")


# ---------------------------------------------------------------- the forward-test fields
def test_log_feed_adds_the_forward_test_fields(tmp_path):
    bot, j, w, now, calls = ladder_bot(tmp_path, maker={"log_feed": True})
    feed(bot, now, 150)
    run(bot.decide_once(now))
    q = j.of("mm_quote")
    assert len(q) == 6 and all("gap" in r for r in q) and all(7.0 <= r["gap"] <= 8.5 for r in q if r["side"] == "U")
    b0 = bot.mm_bids[(w.key, "U", 0)]
    ts = bot.broker.orders[b0["oid"]].live_from + 1
    bot.broker.on_public_trade("U", lambda t: "D" if t == "U" else "U", "SELL", 0.68, 5, ts)
    bot.broker.pump(ts + HONEST_KNOWN_MS[-1] + 1)
    f = j.of("mm_fill")[0]
    assert f["exch_ts_lag_ms"] == 150 and f["feed_age_ms"] >= 0 and f["bot_px"] == bot.sig_px("btc").bn_mid()
    set_mid(bot, "D", 0.15)
    feed(bot, now + 200, 150)
    run(bot.decide_once(now + 200))
    c = j.of("mm_cancel")
    assert c and all(isinstance(r["lat_ms"], int) and isinstance(r["wait_ms"], int) for r in c)


# ---------------------------------------------------------------- the cancel in its own task
def test_cancel_task_sends_the_cancel_of_both_sides_before_the_first_answer(tmp_path):
    async def go(cancel_task):
        bot, j, w, now, calls = ladder_bot(tmp_path / f"t{cancel_task}", maker={"cancel_task": cancel_task})
        await bot.decide_once(now)
        gate = asyncio.Event()

        async def slow(s):
            await gate.wait()
        bot.broker.sleep = slow                                           # an exchange that answers when we say so
        set_mid(bot, "U", 0.70)
        set_mid(bot, "D", 0.15)                                           # rung 0 of BOTH sides is nearer than half its depth
        if not cancel_task:
            with pytest.raises(asyncio.TimeoutError):                     # v7: the pass sits behind Up's answer, Down's cancel is not sent
                await asyncio.wait_for(bot.decide_once(now + 200), 0.3)
            return len(calls["cancel"]), 0, 0
        await bot.decide_once(now + 200)                                  # the pass returns at once
        assert not j.of("mm_cancel") and len(bot._cxl_tasks) == 2 and bot._cxl == {(w.key, "U"): 5.0, (w.key, "D"): 5.0}
        await asyncio.sleep(0)
        sent = len(calls["cancel"])
        gate.set()
        await asyncio.gather(*list(bot._cxl_tasks))
        assert bot._cxl == {} and sorted((r["side"], r["rung"], r["why"]) for r in j.of("mm_cancel")) == [("D", 0, "near"), ("U", 0, "near")]
        await bot._on_stopping()                                          # stopping waits for tasks and pulls what rests
        return sent, len(j.of("error")), len(bot.mm_bids)
    sent_task = asyncio.run(go(True))
    sent_seq = asyncio.run(go(False))
    assert sent_seq[0] == 1 and sent_task[0] == 2 and sent_task[1] == 0 and sent_task[2] == 0
