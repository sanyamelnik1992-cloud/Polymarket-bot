"""Мейкер v5 (reports/104, owner 2 Dec: "копируй ихнюю стратегию"): v4 with the profitable makers' fill profile — no bid in the centre
of the book (0.40-0.60), bids up to 0.90, the side silent 3 s after the Binance gate fired — as a PAPER unit; the live maker test stops."""
import dataclasses as dc
import os
import re
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import notify, ops  # noqa: E402
from pmbot.bot import fairmaker  # noqa: E402
from pmbot.bot.fairmaker import FairMaker, bid_target, load_maker_config  # noqa: E402
from pmbot.bot.makerreport import cancel_group  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
V4 = os.path.join(ROOT, "config", "maker_v4.toml")
V5 = os.path.join(ROOT, "config", "maker_v5.toml")


def test_v5_is_v4_plus_the_profitable_makers_profile_only():
    c4, m4 = load_maker_config(V4)
    c5, m5 = load_maker_config(V5)
    assert c5.lock == c4.lock and c5.execution.mode == "paper" and c5.risk.max_open_usd == c4.risk.max_open_usd
    d4, d5 = dc.asdict(m4), dc.asdict(m5)
    assert {k for k in d4 if d4[k] != d5[k]} == {"p_hi", "skip_lo", "skip_hi", "gate_hold_s"}
    assert (m5.p_hi, m5.skip_lo, m5.skip_hi, m5.gate_hold_s) == (0.90, 0.40, 0.60, 3.0)
    assert (m4.skip_lo, m4.skip_hi, m4.gate_hold_s) == (0.0, 0.0, 0.0)                 # off by default: v2 / v4 unchanged
    assert c5.journal_dir == "data/journal-maker-v5" and c5.risk.state_file == "data/state/maker_v5.json"


def test_no_bid_in_the_centre_and_bids_up_to_090():
    _, m4 = load_maker_config(V4)
    _, m5 = load_maker_config(V5)
    for p in (0.41, 0.50, 0.59):
        assert bid_target(m5, p, have=0, long_by=0, best_ask=p + 0.05) == (None, "centre")
        assert bid_target(m4, p, have=0, long_by=0, best_ask=p + 0.05)[1] == ""
    assert bid_target(m5, 0.62, have=0, long_by=0, best_ask=0.66) == (0.6, "")         # just outside the centre: as v4
    assert bid_target(m5, 0.38, have=0, long_by=0, best_ask=0.42, fav=False) == (0.33, "")
    assert bid_target(m5, 0.87, have=0, long_by=0, best_ask=0.90) == (0.85, "")        # the 0.80-0.90 band is open in v5
    assert bid_target(m4, 0.87, have=0, long_by=0, best_ask=0.90) == (None, "price")
    assert cancel_group("centre") == "limits"                                           # never counted as a fault in the report


def test_the_side_stays_gated_for_the_hold(monkeypatch):
    _, m5 = load_maker_config(V5)
    clock = {"ms": 1_000_000}
    monkeypatch.setattr(fairmaker, "now_ms", lambda: clock["ms"])
    move = {"bp": -1.0}
    bot = types.SimpleNamespace(mm=m5, _gate_until={}, move_toward_bp=lambda asset, side, ms: move["bp"])
    gate = lambda: FairMaker.gate_blocks(bot, "btc", "U")                                 # noqa: E731
    assert gate()                                                                        # a move against the side: gated
    move["bp"] = 0.0
    clock["ms"] += 2_900
    assert gate()                                                                        # the move is over, the hold is not
    clock["ms"] += 200
    assert not gate()                                                                    # 3.1 s later: quoting again
    bot.mm = dc.replace(m5, gate_hold_s=0.0)
    move["bp"] = -1.0
    assert gate()
    move["bp"] = 0.0
    assert not gate()                                                                    # without a hold: only while it lasts


def test_bad_values_are_refused():
    for over in ({"skip_lo": 0.6, "skip_hi": 0.4}, {"skip_hi": 1.0}, {"gate_hold_s": 61}):
        with pytest.raises(ValueError):
            load_maker_config(V5, overrides={"maker": over})


def test_the_paper_unit_is_registered_and_the_live_test_runs_again():
    svc = open(os.path.join(ROOT, "deploy", "pmbot-maker-v5.service")).read()
    assert "scripts/run_maker.py --config config/maker_v5.toml" in svc and "--live" not in svc and "CPUWeight=20" in svc
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    start_once = re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()
    retired = re.search(r'(?m)^RETIRED="([^"]*)"', inst).group(1).split()
    stop_live = re.search(r'(?m)^STOP_LIVE="([^"]*)"', inst).group(1).split()
    assert "pmbot-maker-v5" in start_once and " pmbot-maker-v5 " in inst
    # back on the owner's word on 2 Dec (reports/104); retired for good on 8 Dec (reports/124: the maker is closed)
    assert "pmbot-maker-live" in retired and "pmbot-maker-live" in stop_live and "pmbot-maker-v5" in retired
    assert "pmbot-maker-live@test3" in start_once
    assert " pmbot-maker-v5 " in open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    assert "pmbot-maker-v5" in ops.BOT_UNITS and not ops.unit_is_live("pmbot-maker-v5")
    assert ops.bot_paths("pmbot-maker-v5") == ("data/journal-maker-v5", "data/state/maker_v5.json", "paper")
    assert "pmbot-maker-v5" in notify.BOTS and "pmbot-maker-v5" in notify.PAPER_MAKERS
