"""reports/134 (13 Dec, owner: "Сделай так что бы они сами включались"): the live lock units resume by themselves at 00:00 UTC after
their day stop, like the paper bots, unless it is the second UTC day IN A ROW that ended in a day stop (risk.hold_streak = 2): then the
process exits and waits for a human (/restart), as every live unit did before."""
import json
import os
import time

import pytest

from pmbot import notify
from pmbot.bot.lock import LockBot, PaperTaker, load_lock_config
from pmbot.bot.state import State

ROOT = os.path.join(os.path.dirname(__file__), "..")
CFG = os.path.join(ROOT, "config")
LIVE = ["lock15_live.toml", "lock15_early_live.toml", "lock_99_live.toml"]


class _J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))

    def of(self, kind):
        return [kw for k, kw in self.ev if k == kind]


def _day(days_ago):
    return LockBot.today(time.time() - 86400 * days_ago)


def _bot(tmp_path, name="lock15_live.toml", state=None):
    """The rule and the risk section of a config, on paper (no exchange), with its own state file."""
    p = tmp_path / "state.json"
    if state is not None:
        p.write_text(json.dumps(state))
    cfg = load_lock_config(os.path.join(CFG, name),
                           overrides={"risk": {"state_file": str(p), "kill_file": ""}, "execution": {"mode": "paper"}})
    j = _J()
    st = State(cfg.lock.assets)
    return LockBot(cfg, j, broker=PaperTaker(st, exec_ms=0)), j, p


def _lose_the_day(bot):
    bot.risk["realized_by_day"][bot.today()] = -(bot.cfg.risk.daily_loss_limit + 1.0)
    return bot.can_enter()


@pytest.mark.parametrize("name", LIVE)
def test_the_live_units_resume_by_themselves_up_to_two_stop_days_in_a_row(name):
    cfg = load_lock_config(os.path.join(CFG, name))
    assert cfg.execution.mode == "live" and cfg.risk.state_file
    assert cfg.risk.resume_next_day and cfg.risk.hold_streak == 2


def test_a_live_config_resumes_only_with_a_hold_and_needs_its_state_file():
    path = os.path.join(CFG, "lock15_live.toml")
    with pytest.raises(ValueError, match="hold_streak"):
        load_lock_config(path, overrides={"risk": {"hold_streak": 0}})
    with pytest.raises(ValueError, match="hold_streak must be >= 0"):
        load_lock_config(path, overrides={"risk": {"hold_streak": -1}})
    with pytest.raises(ValueError, match="state_file"):
        load_lock_config(path, overrides={"risk": {"state_file": ""}})
    cfg = load_lock_config(path, overrides={"risk": {"resume_next_day": False, "hold_streak": 0}})   # the old way still loads
    assert not cfg.risk.resume_next_day


def test_the_first_stop_day_waits_for_midnight(tmp_path):
    bot, j, p = _bot(tmp_path)
    assert _lose_the_day(bot) == (False, "killed")
    rec = j.of("kill")[0]
    assert rec["resume"] is True and rec["streak"] == 1 and rec["reason"].startswith("daily loss limit")
    assert bot.alive() and not bot.killed_for_good()                    # the process stays and idles to 00:00 UTC
    saved = json.loads(p.read_text())
    assert saved["killed_day"] == bot.today() and saved["kill_streak"] == 1 and saved["kill_hold"] is False
    assert bot.can_enter() == (False, "killed") and len(j.of("kill")) == 1   # one stop a day


def test_the_second_stop_day_in_a_row_waits_for_a_human(tmp_path):
    bot, j, p = _bot(tmp_path, state={"killed_day": _day(1), "kill_reason": "daily loss limit 36.0 reached", "kill_streak": 1,
                                      "kill_hold": False})
    assert bot.can_enter() == (True, "")                                # yesterday's stop lifted at 00:00 UTC
    assert _lose_the_day(bot) == (False, "killed")
    rec = j.of("kill")[0]
    assert rec["resume"] is False and rec["streak"] == 2
    assert not bot.alive() and bot.killed_for_good()                    # it exits; a start on this day stops again
    assert json.loads(p.read_text())["kill_hold"] is True


def test_a_state_file_written_before_the_change_counts_yesterdays_stop(tmp_path):
    bot, j, _ = _bot(tmp_path, state={"killed_day": _day(1), "kill_reason": "daily loss limit 36.0 reached"})
    _lose_the_day(bot)
    assert j.of("kill")[0]["streak"] == 2 and not bot.alive()


def test_a_day_without_a_stop_resets_the_count(tmp_path):
    bot, j, _ = _bot(tmp_path, state={"killed_day": _day(2), "kill_reason": "daily loss limit 36.0 reached", "kill_streak": 1})
    _lose_the_day(bot)
    assert j.of("kill")[0]["streak"] == 1 and j.of("kill")[0]["resume"] is True and bot.alive()


def test_a_restart_on_the_stop_day_idles_unless_the_stop_waits_for_a_human(tmp_path):
    bot, _, _ = _bot(tmp_path, state={"killed_day": _day(0), "kill_reason": "daily loss limit 36.0 reached", "kill_streak": 1,
                                      "kill_hold": False})
    assert not bot.killed_for_good() and bot.can_enter() == (False, "killed")      # an update restart: it waits for 00:00 UTC
    (tmp_path / "h").mkdir()
    held, _, _ = _bot(tmp_path / "h", state={"killed_day": _day(0), "kill_reason": "daily loss limit 36.0 reached",
                                             "kill_streak": 2, "kill_hold": True})
    assert held.killed_for_good()


def test_without_resume_every_stop_waits_for_a_human_and_paper_always_resumes(tmp_path):
    (tmp_path / "a").mkdir()
    old, j, _ = _bot(tmp_path / "a", name="lock_fair_live.toml")        # a retired live config: resume_next_day = false
    assert not old.cfg.risk.resume_next_day
    _lose_the_day(old)
    assert j.of("kill")[0]["resume"] is False and not old.alive() and old.killed_for_good()
    (tmp_path / "b").mkdir()
    paper, j2, _ = _bot(tmp_path / "b", name="lock15_tier.toml",
                        state={"killed_day": _day(1), "kill_reason": "daily loss limit 36.0 reached", "kill_streak": 5})
    assert paper.cfg.risk.hold_streak == 0
    _lose_the_day(paper)
    rec = j2.of("kill")[0]
    assert rec["resume"] is True and rec["streak"] == 6 and paper.alive()    # hold_streak 0: paper never waits for a human


def test_the_telegram_texts():
    kill = lambda **kw: notify.event_message("kill", {"reason": "daily loss limit 36.0 reached", **kw}, unit="pmbot-lock-15-live",
                                             mode="live")
    first = kill(resume=True, streak=1)
    assert "включится сам в 00:00 UTC" in first and "/restart" not in first
    second = kill(resume=False, streak=2)
    assert "Стоп 2-й день подряд" in second and "/restart pmbot-lock-15-live" in second
    old = kill()                                                         # a record of before 13 Dec
    assert "Живой бот сам не включится. Запуск — на следующий день: /restart pmbot-lock-15-live" in old
    paper = notify.event_message("kill", {"reason": "daily loss limit 9.5 reached"}, unit="pmbot-lock-15-early", mode="paper")
    assert "Бумажный бот продолжит сам в 00:00 UTC" in paper
    card = {"unit": "pmbot-lock-15-live", "state": "active", "settles": [], "wins": 0, "losses": 0, "pnl_today": -40.0,
            "pnl_all": None, "pnl_by_day": {}, "open_worst": None, "killed": True, "kill_reason": "daily loss limit 36.0 reached"}
    text = "\n".join(notify._card(card, False))
    assert "⛔ стоп на сегодня" in text and "включится сам в 00:00 UTC" in text
    text = "\n".join(notify._card({**card, "kill_reason": "kill file STOP present"}, False))
    assert "включится сам" not in text                                  # the STOP file needs /resume
