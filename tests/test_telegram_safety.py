"""No production commands, secrets, real STOP files or money in these tests."""
import json
import time
from pathlib import Path

import pytest

from pmbot import notify, ops
from scripts import tg_bot as tg

ACTIVE = "pmbot-lock-15-live"
OTHER = "pmbot-lock-15-early-live"


@pytest.fixture
def fake_host(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ops, "REPO", str(tmp_path))
    monkeypatch.setattr(ops, "KILL_FILE", str(tmp_path / "STOP"))
    monkeypatch.setattr(tg, "STOPPED_FILE", str(tmp_path / "data" / "state" / "stopped.json"))
    monkeypatch.setattr(ops, "BOT_UNITS", [ACTIVE, OTHER])
    monkeypatch.setattr(ops, "REWARD_UNITS", [])
    monkeypatch.setattr(ops, "bot_paths", lambda unit: ("j", unit + ".json", "live"))
    monkeypatch.setattr(tg, "systemctl", lambda *args: (calls.append(args) or (True, "")))
    monkeypatch.setattr(ops.shutil, "which", lambda _: "/usr/bin/systemctl")
    monkeypatch.setattr(ops, "_run", lambda *a, **kw: f"{ACTIVE}.service loaded active running Live Bot")
    return calls


def test_fast_snapshot_single_query_and_ages_expire(fake_host, monkeypatch):
    asked = []
    now_us = int((time.monotonic() - 60) * 1e6)

    def query(cmd, **kwargs):
        asked.append(cmd)
        if cmd[1] == "list-units":
            return (f"{ACTIVE}.service loaded active running Live Bot\n"
                    f"{OTHER}.service loaded failed failed Inactive bot\n"
                    "pmbot-extra.service loaded active running X")
        assert cmd[1] == "show" and cmd[-1] == ACTIVE + ".service"
        assert OTHER + ".service" not in cmd
        return f"ActiveEnterTimestampMonotonic={now_us}\nId={ACTIVE}.service"

    monkeypatch.setattr(ops, "_run", query)
    with ops.unit_snapshot():
        for _ in range(5):
            st, since = ops.unit_state(ACTIVE)
            assert st == "active" and abs(time.time() - since - 60) < 1.0
            assert ops.unit_state(OTHER) == ("failed", None)
            assert ops.unit_state("pmbot-5m") == ("inactive", None)
    assert len(asked) == 2 and ops._unit_snapshot.get() is None
    with ops.unit_snapshot(with_age=False):
        assert ops.unit_state(ACTIVE) == ("active", None)
    assert len(asked) == 3


def test_snapshot_missing_or_malformed_uses_individual_fallback(fake_host, monkeypatch):
    def query(cmd, **kwargs):
        return {"is-active": "failed", "list-units": "something else"}.get(cmd[1], "")

    monkeypatch.setattr(ops, "_run", query)
    with ops.unit_snapshot():
        assert ops.unit_state(ACTIVE) == ("failed", None)


def test_stop_precedes_systemd_repeat_is_idempotent_resume_once(fake_host, monkeypatch):
    seen = []

    def query(cmd, **kwargs):
        assert Path(ops.KILL_FILE).is_file()
        seen.append(cmd)
        return f"{ACTIVE}.service loaded active running Live Bot"

    monkeypatch.setattr(ops, "_run", query)
    assert "STOP создан" in tg.cmd_stop("")
    saved = Path(tg.STOPPED_FILE)
    first = saved.read_text()
    assert json.loads(first)["units"] == [ACTIVE]
    assert "уже" in tg.cmd_stop("")
    assert saved.read_text() == first and len(seen) == 1
    tg.cmd_resume("")
    assert not Path(ops.KILL_FILE).exists()
    assert not saved.exists() and fake_host == [("start", "--no-block", ACTIVE)]
    tg.cmd_resume("")
    assert len(fake_host) == 1


def test_failed_snapshot_write_does_not_remove_stop(fake_host, tmp_path):
    (tmp_path / "data").write_text("file in place of directory")
    assert "STOP создан" in tg.cmd_stop("")
    assert Path(ops.KILL_FILE).exists()
    tg.cmd_resume("")
    assert not fake_host


@pytest.mark.parametrize("case", ["expired", "manual", "corrupted", "missing", "disabled", "hold", "foreign"])
def test_no_automatic_start_on_unsafe_resume(case, fake_host, tmp_path):
    tg.cmd_stop("")
    saved = Path(tg.STOPPED_FILE)
    if case == "expired":
        Path(ops.KILL_FILE).unlink()
    elif case == "manual":
        Path(ops.KILL_FILE).write_text("manual override")
    elif case == "corrupted":
        saved.write_text("{")
    elif case == "missing":
        saved.unlink()
    elif case == "disabled":
        tg._off_marker(ACTIVE).touch()
    elif case == "hold":
        (tmp_path / (ACTIVE + ".json")).write_text(json.dumps(dict(
            kill_hold=True, killed_day=ops.today_utc(), kill_reason="daily loss limit", kill_streak=2)))
    elif case == "foreign":
        record = json.loads(saved.read_text())
        record["units"] = ["unrelated-service", "pmbot-tg"]
        saved.write_text(json.dumps(record))
    tg.cmd_resume("")
    assert not fake_host
    if case == "hold":
        assert ops.risk_state(ACTIVE + ".json")["kill_hold"]


def test_running_hold_never_promises_automatic_restart(fake_host):
    s = dict(unit=ACTIVE, state="active", settled=[], pnl_by_day={}, pnl_all=None,
             manual_hold=True, killed=True, kill_reason="daily loss guard after size reduction",
             pnl_today=-27, open_worst=0, settles=[])
    card = "\n".join(notify._card(s, True))
    assert "нужен /restart" in card and "включится сам" not in card
