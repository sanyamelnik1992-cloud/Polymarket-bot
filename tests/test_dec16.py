"""Regression checks for published strikes, resilient stops and independent fee estimates.
No live broker, credentials, network or production state files.
"""
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from pmbot import ops, notify
from pmbot.bot import lock
from pmbot.bot.state import Window
from scripts import tg_bot

LOCAL = 43541.784474373184
OFFICIAL = 43542.8780095244
CLOSE = 43542.65854975352
START = 1797448500


@pytest.fixture
def bot(tmp_path, monkeypatch):
    cfg = lock.load_lock_config("config/lock15_live.toml", overrides={"lock": {"bn_agree": 0.0}, "execution": {"cl_feed": "polybolt"}, "risk": {
        "state_file": str(tmp_path / "state.json"), "peer_state_files": [str(tmp_path / "peer.json")],
        "kill_file": str(tmp_path / "STOP"), "capital_since": "", "capital_limit": 0., "peer_open_limit": 0.,
        "peer_loss_limit": 5., "daily_loss_limit": 36., "min_signal_p": .95}})
    (tmp_path / "peer.json").write_text(json.dumps({"realized_by_day": {}, "open": {}}))
    j = SimpleNamespace(events=[])
    j.log = lambda kind, **kw: j.events.append((kind, kw))
    monkeypatch.setattr(lock, "PEER_FUSE", True)
    return lock.LockBot(cfg, j, broker=SimpleNamespace(mode="live"))


def make_window(bot):
    w = Window("btc", START, "market", "cond", "u", "d", START + 900)
    bot.st.add_window(w)
    bot.strikes[w.key] = LOCAL
    bot.meta[w.key] = {"slug": w.slug}
    return w


def test_dec16_btc_recompute_and_only_reduce_the_limit(bot, monkeypatch):
    # Reconstruct the logged sufficient statistics to their displayed precision.
    w = make_window(bot)
    tc = bot.anchor(START)
    now = tc * 1000 + 283660
    px = bot.st.prices["btc"]
    spot = LOCAL * (1 + 4.24e-4)
    total = 60 * LOCAL * (1 + 1.104e-4) - 14 * spot
    px.cl_by_sec = {tc+i: (total-spot)/45 for i in range(238, 283)}
    px.cl_by_sec[tc+283] = spot
    cl = (spot, (tc+283)*1000, now)
    px.on_binance(spot, now)
    bot.sig["btc"] = SimpleNamespace(n=5000, sigma=lambda: 1.0511e-4)
    monkeypatch.setattr(bot, "_book_ask", lambda t: (.91, 85) if t == "u" else (.11, 85))
    args = (w, tc, LOCAL, now, px, cl, spot, spot)
    old, _ = bot._directional_signal(*args)
    assert old["p"] == pytest.approx(.955279, abs=.0001) and old["limit"] == .93
    bot._check_strike(w.key, LOCAL, OFFICIAL)
    new, ctx = bot._directional_signal(*args)
    assert new["p"] == pytest.approx(.93887, abs=.0001)
    assert not bot._weak_signal(old) and bot._weak_signal(new)
    assert new["side"] == old["side"] and new["limit"] == .91 and ctx["local_limit"] == .93
    monkeypatch.setattr(bot, "_book_ask", lambda t: (.92, 85) if t == "u" else (.1, 85))
    assert bot._directional_signal(*args)[1]["why"] == "published_guard"
    bot.published[w.key] = LOCAL * (1 - .25e-4)
    assert bot._directional_signal(*args)[0]["limit"] == .93
    px.bn_last_rx = now - 2000
    assert bot._directional_signal(*args)[1]["why"] == "bn_stale"


@pytest.mark.parametrize("value", [None, -2, 0, "bad", "nan", "inf", {}])
def test_malformed_strike_retries(bot, value):
    w = make_window(bot)
    bot._check_strike(w.key, LOCAL, value)
    assert not bot.meta[w.key].get("_checked") and not bot.published and not bot.strike_bad


def test_large_disagreement_blocks_recomputing_same_strike(bot):
    w = make_window(bot)
    bot.st.prices["btc"].cl_by_sec = {START-i: LOCAL for i in range(3, 63)}
    bot._check_strike(w.key, LOCAL, LOCAL*1.00004)
    assert w.key in bot.strike_bad and bot.strike(w.key, "btc", START) is None


def test_dec16_photo_finish_keeps_risk_open_until_confirmed(bot):
    w = make_window(bot)
    bot._check_strike(w.key, LOCAL, OFFICIAL)
    bot.entries[w.key] = [dict(side="U", shares=40.3226, cost=37.20, fee=.2016)]
    bot.st.prices["btc"].cl_by_sec = {w.end-i: CLOSE for i in range(3, 63)}
    bot._provisional(w.key)
    assert not bot.risk["provisional"] and bot.open_cost() == pytest.approx(37.4016)
    bot.meta[w.key]["_fee_schedule"] = {"rate": .05, "exponent": 1}
    bot._settle(w.key, "Down")
    record = dict(bot.j.events)["settle"]
    assert record["pnl"] == -37.4016 and record["market_rate"] == .05
    assert record["market_pnl"] == pytest.approx(-37.344, abs=.001)
    assert not bot.entries and bot.risk["realized_by_day"]["2026-12-16"] == pytest.approx(-37.4016)


def test_sale_pays_fee_on_both_legs_and_invalid_metadata_is_ignored(bot):
    w = make_window(bot)
    entries = [dict(shares=10, cost=6), dict(shares=-5, cost=-4)]
    for rate in (float("nan"), None, -1, True, "oops"):
        bot.meta[w.key]["_fee_schedule"] = {"rate": rate, "exponent": 1}
        assert not bot._market_estimate(w.key, entries, 5)
    bot.meta[w.key]["_fee_schedule"] = {"rate": .01, "exponent": 1}
    assert bot._market_estimate(w.key, entries, 5)["market_pnl"] == pytest.approx(2.968)


def test_latch_survives_restart_and_expires_next_day(bot, tmp_path, monkeypatch):
    path = tmp_path / "peer.json"
    today = bot.today()
    path.write_text(json.dumps({"realized_by_day": {today: -31}}))
    assert bot.can_enter() == (False, "peer_stop")
    path.write_text("{}")
    restarted = lock.LockBot(bot.cfg, bot.j, broker=bot.broker)
    assert restarted.can_enter() == (False, "peer_stop")
    assert [k for k, _ in bot.j.events].count("peer_stop") == 1
    tomorrow = time.time()+86400
    monkeypatch.setattr(time, "time", lambda: tomorrow)
    assert restarted.can_enter() == (True, "")


def test_peer_latch_propagates_even_when_total_has_recovered(bot, tmp_path):
    (tmp_path / "peer.json").write_text(json.dumps({"peer_stop_day": bot.today()}))
    assert bot.can_enter() == (False, "peer_stop")
    assert bot.risk["peer_stop_day"] == bot.today()


@pytest.mark.parametrize("duration", [300, 900, 3600, 14400, 86400])
def test_peer_provisional_day_uses_actual_duration(bot, tmp_path, duration):
    midnight = int(time.time()//86400)*86400
    peer = {"duration": duration, "provisional": {f"sol-{midnight-duration-1}": 2, f"eth-{midnight-duration}": -31}}
    (tmp_path / "peer.json").write_text(json.dumps(peer))
    assert bot.wallet_day_pnl() == -31 and bot.can_enter() == (False, "peer_stop")


def test_acknowledge_after_midnight_only(bot, tmp_path, monkeypatch):
    unit = "pmbot-lock-15-live"
    monkeypatch.setattr(ops, "REPO", str(tmp_path))
    monkeypatch.setattr(ops, "bot_paths", lambda u: ("j", "state.json", "live"))
    monkeypatch.setattr(tg_bot, "systemctl", lambda *args: (True, ""))
    bot.risk.update(kill_hold=True, kill_streak=2, killed_day=bot.today())
    bot._save_state()
    assert "⛔" in tg_bot.cmd_restart(unit)
    assert not (tmp_path / "state.json.restart").exists()
    bot.risk["killed_day"] = bot.today(time.time()-86400)
    bot._save_state()
    bot._accept_restart()
    assert bot.killed_for_good() and not bot.can_enter()[0]
    tg_bot.cmd_restart(unit)
    bot._accept_restart()
    assert not bot.killed_for_good() and bot.can_enter()[0]
    assert not (tmp_path / "state.json.restart").exists()


def test_off_persists_until_requested_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "REPO", str(tmp_path))
    monkeypatch.setattr(tg_bot, "systemctl", lambda *args: (True, ""))
    unit = "pmbot-lock-15-live"
    tg_bot.cmd_off(unit)
    path = tmp_path / "data/state" / ("off-" + unit)
    assert path.exists() and "ConditionPathExists=!%s/data/state/off-%s" in Path("deploy/install_units.sh").read_text()
    monkeypatch.setattr(tg_bot, "systemctl", lambda *args: (False, "test failure"))
    tg_bot.cmd_restart(unit)
    assert path.exists()
    monkeypatch.setattr(tg_bot, "systemctl", lambda *args: (True, ""))
    tg_bot.cmd_restart(unit)
    assert not path.exists()
    assert "00:00 UTC" in notify._state_mark({"peer_stopped": True, "state": "active"})


def test_crash_before_reply_preserves_only_active_window(bot, monkeypatch):
    import asyncio
    w = make_window(bot)
    monkeypatch.setattr(time, "time", lambda: START+880)

    async def cancelled(*args):
        raise asyncio.CancelledError

    bot.broker.buy = cancelled
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(bot._execute(w, {"side": "U", "ask": .91, "limit": .93, "p": .956}, 40, {}))
    other = lock.LockBot(bot.cfg, bot.j, broker=bot.broker)
    assert 0 < other.pending[w.key] <= 5 and other.next_try[w.key] == float("inf")
    assert other._unconfirmed[w.key] == lock.day_budget.buy_reserve(5, .93)
    asyncio.run(other.decide_once((START+901)*1000))
    assert not other.pending
    monkeypatch.setattr(time, "time", lambda: START+901)
    assert not lock.LockBot(bot.cfg, bot.j, broker=bot.broker).pending


def test_io_error_before_order_prevents_buy(bot, monkeypatch):
    import asyncio
    w = make_window(bot)

    def no_disk():
        raise OSError("no space")
    monkeypatch.setattr(bot, "_save_state", no_disk)
    asyncio.run(bot._execute(w, {"side": "U", "ask": .91, "limit": .93, "p": .956}, 40, {}))
    assert bot.stats["orders"] == 0 and not bot.pending
    assert dict(bot.j.events)["window_blocked"]["reason"] == "risk_state_write_failed"


def test_corrupt_live_state_does_not_reset_risk(bot):
    Path(bot.cfg.risk.state_file).write_text("{broken")
    with pytest.raises(RuntimeError, match="risk state"):
        lock.LockBot(bot.cfg, bot.j, broker=bot.broker)


def test_bad_numeric_peer_keeps_previous_valid_read(bot, tmp_path):
    path = tmp_path / "peer.json"
    path.write_text(json.dumps({"realized_by_day": {bot.today(): -29}}))
    assert bot.peers_day_pnl() == -29
    path.write_text(json.dumps({"realized_by_day": {bot.today(): "nan"}}))
    bot._peer_cache = None
    assert bot.peers_day_pnl() == -29
