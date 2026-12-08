"""Мейкер v6 (reports/105): only the favourite (no underdog bid, no centre of the book, up to 0.90), 1 c under min(fair, book mid), up to 15
shares without a pair, as a PAPER unit; the paper maker v4 is paused to make room. Real money is not touched."""
import dataclasses as dc
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import notify, ops  # noqa: E402
from pmbot.bot.fairmaker import bid_target, load_maker_config  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
V5 = os.path.join(ROOT, "config", "maker_v5.toml")
V6 = os.path.join(ROOT, "config", "maker_v6.toml")


def test_v6_is_v5_with_the_underdog_off_a_tighter_favourite_and_room_for_unpaired_shares():
    c5, m5 = load_maker_config(V5)
    c6, m6 = load_maker_config(V6)
    assert c6.execution.mode == "paper" and c6.lock == c5.lock and c6.risk.daily_loss_limit == c5.risk.daily_loss_limit
    d5, d6 = dc.asdict(m5), dc.asdict(m6)
    assert {k for k in d5 if d5[k] != d6[k]} == {"half_spread", "dog_spread", "max_unpaired"}
    assert (m6.half_spread, m6.dog_spread, m6.max_unpaired) == (0.01, 0.5, 15)
    assert (m6.skip_lo, m6.skip_hi, m6.p_hi, m6.gate_hold_s, m6.shares, m6.max_side_shares) == (0.40, 0.60, 0.90, 3.0, 5, 50)
    assert c6.risk.max_open_usd == 45.0 and c5.risk.max_open_usd == 30.0 and c6.execution.paper_place_ms == c5.execution.paper_place_ms
    assert c6.journal_dir == "data/journal-maker-v6" and c6.risk.state_file == "data/state/maker_v6.json" and c6.risk.resume_next_day


def test_only_the_favourite_is_bid_and_up_to_three_fills():
    _, m = load_maker_config(V6)
    # the underdog: no bid at any price (50 c under is below the minimum), and in the centre it is the centre rule
    assert bid_target(m, 0.30, have=0, long_by=0, best_ask=0.34, fav=False) == (None, "too_low")
    assert bid_target(m, 0.20, have=0, long_by=0, best_ask=0.24, fav=False) == (None, "too_low")
    assert bid_target(m, 0.45, have=0, long_by=0, best_ask=0.49, fav=False) == (None, "centre")
    # the favourite: 1 c under its reference, only outside the centre and up to 0.90
    assert bid_target(m, 0.70, have=0, long_by=0, best_ask=0.74) == (0.69, "")
    assert bid_target(m, 0.60, have=0, long_by=0, best_ask=0.64) == (0.59, "")          # 0.60 itself is outside the open centre band
    assert bid_target(m, 0.55, have=0, long_by=0, best_ask=0.59) == (None, "centre")
    assert bid_target(m, 0.88, have=0, long_by=0, best_ask=0.91) == (0.87, "")
    assert bid_target(m, 0.93, have=0, long_by=0, best_ask=0.95) == (None, "price")
    # inventory: three 5-share fills, the skew lowers the next bid, the fourth is refused
    assert bid_target(m, 0.70, have=10, long_by=10, best_ask=0.74)[1] == "" and bid_target(m, 0.70, have=10, long_by=10, best_ask=0.74)[0] < 0.69
    assert bid_target(m, 0.70, have=15, long_by=15, best_ask=0.74) == (None, "unpaired")


def test_the_unit_is_registered_and_v4_is_paused():
    svc = open(os.path.join(ROOT, "deploy", "pmbot-maker-v6.service")).read()
    assert "scripts/run_maker.py --config config/maker_v6.toml" in svc and "--live" not in svc and "CPUWeight=20" in svc
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    start_once = re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()
    retired = re.search(r'(?m)^RETIRED="([^"]*)"', inst).group(1).split()
    assert "pmbot-maker-v6" in start_once and " pmbot-maker-v6 " in inst
    assert {"pmbot-maker-v4", "pmbot-maker-v5", "pmbot-maker-v6"} <= set(retired)    # paused 3 Dec, retired 8 Dec (reports/124)
    assert " pmbot-maker-v6 " in open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    assert "pmbot-maker-v6" in ops.BOT_UNITS and not ops.unit_is_live("pmbot-maker-v6")
    assert ops.bot_paths("pmbot-maker-v6") == ("data/journal-maker-v6", "data/state/maker_v6.json", "paper")
    assert "pmbot-maker-v6" in notify.BOTS and "pmbot-maker-v6" in notify.PAPER_MAKERS and "pmbot-maker-v6" not in notify.TWINS
