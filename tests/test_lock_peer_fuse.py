"""reports/137 (14 Dec, owner: "предохранители что бы такого не было"): the shared day fuse of the real-money lock units. They trade one
wallet; on 14 Dec the 15m Ступени lost -$36.78 at 00:59 UTC and the early sniper another -$54.48 at 13:12. With risk.peer_loss_limit a
unit makes no new entry while its own day PnL plus the day PnL in the peers' state files is at or below -limit; it lifts at 00:00 UTC."""
import json
import os
import time

import pytest

from pmbot import notify
from pmbot.bot.lock import LockBot, PaperTaker, load_lock_config
from pmbot.bot.state import State

ROOT = os.path.join(os.path.dirname(__file__), "..")
CFG = os.path.join(ROOT, "config")
LIVE = {"lock15_live.toml": "lock15_live", "lock15_early_live.toml": "lock15_early_live", "lock_99_live.toml": "lock_99_live",
        "lock_1h_early_live.toml": "lock_1h_early_live", "lock_4h_early_live.toml": "lock_4h_early_live",       # reports/139
        "lock_1d_early_live.toml": "lock_1d_early_live"}


class _J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))

    def of(self, kind):
        return [kw for k, kw in self.ev if k == kind]


def _bot(tmp_path, peer_state=None, limit=30.0, name="lock15_early_live.toml"):
    own, peer = tmp_path / "own.json", tmp_path / "peer.json"
    if peer_state is not None:
        peer.write_text(json.dumps(peer_state) if not isinstance(peer_state, str) else peer_state)
    cfg = load_lock_config(os.path.join(CFG, name), overrides={
        "risk": {"state_file": str(own), "kill_file": "", "peer_state_files": [str(peer)], "peer_loss_limit": limit},
        "execution": {"mode": "paper"}})
    j = _J()
    return LockBot(cfg, j, broker=PaperTaker(State(cfg.lock.assets), exec_ms=0)), j, peer


@pytest.fixture(autouse=True)
def _fuse_on(monkeypatch):
    """tests/conftest.py switches the fuse off for the whole suite (the live configs name the server's real state files)."""
    monkeypatch.setattr("pmbot.bot.lock.PEER_FUSE", True)


def _today():
    return LockBot.today()


@pytest.mark.parametrize("name", sorted(LIVE))
def test_every_live_lock_unit_watches_the_other_two(name):
    cfg = load_lock_config(os.path.join(CFG, name))
    others = sorted(f"data/state/{v}.json" for k, v in LIVE.items() if k != name)
    assert cfg.execution.mode == "live" and cfg.risk.state_file == f"data/state/{LIVE[name]}.json"
    assert sorted(cfg.risk.peer_state_files) == others and cfg.risk.peer_loss_limit == 32.0      # reports/154 (was 10.70, then 25)


def test_the_early_sniper_holds_two_windows_of_a_slot_at_most():
    r = load_lock_config(os.path.join(CFG, "lock15_early_live.toml")).risk
    assert r.max_open_entries == 2 and r.max_open_usd <= 100.0


def test_a_peer_loss_blocks_new_entries_without_a_kill(tmp_path):
    bot, j, _ = _bot(tmp_path, {"realized_by_day": {_today(): -36.78}, "provisional": {}, "settled": []})
    assert bot.can_enter() == (False, "peer_stop")
    assert bot.can_enter() == (False, "peer_stop")
    assert len(j.of("peer_stop")) == 1 and j.of("peer_stop")[0]["wallet_day"] == -36.78      # one journal record a day
    assert bot.risk.get("killed_day") is None and bot.alive() and not j.of("kill")           # no kill, no stop streak
    assert "00:00 UTC" in notify.event_message("peer_stop", j.of("peer_stop")[0], unit="pmbot-lock-15-early-live", mode="live")


def test_own_and_peer_results_are_summed(tmp_path):
    bot, j, peer = _bot(tmp_path, {"realized_by_day": {_today(): -36.78}, "provisional": {}, "settled": []})
    bot.risk["realized_by_day"][_today()] = 8.0                # -28.78 together: above -30
    assert bot.can_enter() == (True, "")
    bot2, _, _ = _bot(tmp_path, {"realized_by_day": {_today(): -20.0}, "provisional": {"eth-1": -12.0, "sol-1": -5.0},
                                 "settled": ["sol-1"]})        # a provisional loss counts until it is settled (then it is in realized)
    assert bot2.peers_day_pnl() == pytest.approx(-32.0) and bot2.can_enter() == (False, "peer_stop")


def test_yesterdays_peer_loss_does_not_block(tmp_path):
    yday = LockBot.today(time.time() - 86400)
    bot, j, _ = _bot(tmp_path, {"realized_by_day": {yday: -90.0}, "provisional": {}, "settled": []})
    assert bot.can_enter() == (True, "") and not j.of("peer_stop")


@pytest.mark.parametrize("state", [None, "{broken", "[]", '{"realized_by_day": 5}'])
def test_a_missing_or_broken_peer_file_never_blocks_or_raises(tmp_path, state):
    bot, _, _ = _bot(tmp_path, state)
    assert bot.peers_day_pnl() == 0.0 and bot.can_enter() == (True, "")


def test_a_broken_read_keeps_the_last_value_of_the_day(tmp_path):
    bot, _, peer = _bot(tmp_path, {"realized_by_day": {_today(): -40.0}})
    assert bot.can_enter() == (False, "peer_stop")
    peer.write_text("{half")
    bot._peer_cache = None
    assert bot.can_enter() == (False, "peer_stop")


def test_off_by_default_and_the_loader_checks_it(tmp_path):
    bot, _, _ = _bot(tmp_path, {"realized_by_day": {_today(): -500.0}}, limit=0.0)
    assert bot.can_enter() == (True, "")
    for name in ("lock15_tier.toml", "lock15_early.toml", "lock_99.toml"):          # paper twins: no fuse
        assert load_lock_config(os.path.join(CFG, name)).risk.peer_loss_limit == 0.0
    with pytest.raises(ValueError, match="peer"):
        load_lock_config(os.path.join(CFG, "lock15_early.toml"), overrides={"risk": {"peer_loss_limit": 30.0}})
    with pytest.raises(ValueError, match="own state file"):
        load_lock_config(os.path.join(CFG, "lock15_early.toml"),
                         overrides={"risk": {"peer_loss_limit": 30.0, "state_file": "x.json", "peer_state_files": ["x.json"]}})


def test_the_suite_never_reads_the_real_peer_files(tmp_path, monkeypatch):
    """14 Dec: the first deploy of the fuse was rolled back: a test that builds a bot from lock15_early_live.toml read the server's
    real data/state/lock15_live.json (-$36.78 that day) and its entry was blocked. Without this module's fixture the fuse is off."""
    import conftest
    monkeypatch.setattr("pmbot.bot.lock.PEER_FUSE", conftest.PEER_FUSE_IN_TESTS)
    bot, _, _ = _bot(tmp_path, {"realized_by_day": {_today(): -500.0}})
    assert conftest.PEER_FUSE_IN_TESTS is False and bot.can_enter() == (True, "")
