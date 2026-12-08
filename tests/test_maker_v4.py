"""Мейкер v4 (reports/103): v2 from window second 30, the underdog 5 c under its reference and up to 50 shares a side with the SAME 5
unpaired shares, as a PAPER unit next to v2 and the live test. The live rule is not changed (the owner decides after the paper)."""
import dataclasses as dc
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import notify, ops  # noqa: E402
from pmbot.bot.fairmaker import LIVE_CAPS, bid_target, load_maker_config, load_maker_live_config  # noqa: E402
from test_maker_live import LIVE, V2  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
V4 = os.path.join(ROOT, "config", "maker_v4.toml")


def test_v4_is_v2_with_three_changes_only():
    c2, m2 = load_maker_config(V2)
    c4, m4 = load_maker_config(V4)
    assert c4.execution.mode == "paper" and c4.lock.assets == ["btc"]
    l2, l4 = dc.asdict(c2.lock), dc.asdict(c4.lock)
    assert {k for k in l2 if l2[k] != l4[k]} == {"rel_lo"} and (c2.lock.rel_lo, c4.lock.rel_lo) == (100.0, 30.0)
    assert c4.lock.rel_hi == c2.lock.rel_hi == 230.0                     # the closing TWAP starts at 238: the code stops there
    d2, d4 = dc.asdict(m2), dc.asdict(m4)
    assert {k for k in d2 if d2[k] != d4[k]} == {"dog_spread", "max_side_shares"}
    assert (m2.dog_spread, m4.dog_spread, m2.max_side_shares, m4.max_side_shares) == (0.10, 0.05, 10, 50)
    assert m4.max_unpaired == m2.max_unpaired == 5 and m4.shares == m2.shares == 5        # the directional risk of a window is v2's
    assert c4.risk.max_open_usd == c2.risk.max_open_usd and c4.execution.paper_place_ms == c2.execution.paper_place_ms
    assert c4.execution.paper_cancel_ms == c2.execution.paper_cancel_ms
    assert c4.journal_dir == "data/journal-maker-v4" and c4.risk.state_file == "data/state/maker_v4.json"
    assert c4.risk.resume_next_day and c4.risk.daily_loss_limit == 60.0


def test_the_live_rule_is_not_changed():
    """Real money stays on v2 with its caps until the owner's word after the paper comparison (reports/103 section 6)."""
    live, lm, _ = load_maker_live_config(LIVE, live_flag=True)
    assert (live.lock.rel_lo, lm.dog_spread, lm.max_side_shares, lm.max_unpaired) == (100.0, 0.10, 10, 5)
    assert LIVE_CAPS["max_side_shares"] == 15.0 and LIVE_CAPS["daily_loss_limit"] == 20.0


def test_after_a_pair_v4_quotes_again_and_the_unpaired_cap_is_the_same():
    _, m2 = load_maker_config(V2)
    _, m4 = load_maker_config(V4)
    # two fills a side and a pair in the book (10 Up, 10 Down): v2's side is full, v4 bids again
    assert bid_target(m2, 0.55, have=10, long_by=0, best_ask=0.60) == (None, "side_full")
    b, why = bid_target(m4, 0.55, have=10, long_by=0, best_ask=0.60)
    assert why == "" and b == 0.53
    # one side 5 shares ahead: both rules stop that side until the other one fills
    assert bid_target(m4, 0.55, have=15, long_by=5, best_ask=0.60) == (None, "unpaired")
    assert bid_target(m2, 0.55, have=5, long_by=5, best_ask=0.60) == (None, "unpaired")
    assert bid_target(m4, 0.55, have=50, long_by=0, best_ask=0.60) == (None, "side_full")
    # the underdog: 5 c under its reference (v2: 10 c)
    assert bid_target(m4, 0.40, have=0, long_by=0, best_ask=0.45, fav=False) == (0.35, "")
    assert bid_target(m2, 0.40, have=0, long_by=0, best_ask=0.45, fav=False) == (0.30, "")


def test_the_paper_unit_is_registered_and_starts_once():
    svc = open(os.path.join(ROOT, "deploy", "pmbot-maker-v4.service")).read()
    assert "scripts/run_maker.py --config config/maker_v4.toml" in svc and "--live" not in svc and "CPUWeight=20" in svc
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    start_once = re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()
    retired = re.search(r'(?m)^RETIRED="([^"]*)"', inst).group(1).split()
    assert "pmbot-maker-v4" in start_once and " pmbot-maker-v4 " in inst
    assert "pmbot-maker-v4" in retired          # 2 Dec (reports/105): paused, v6 takes its CPU; 8 Dec retired (reports/124: maker closed)
    assert " pmbot-maker-v4 " in open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    assert "pmbot-maker-v4" in ops.BOT_UNITS and not ops.unit_is_live("pmbot-maker-v4")
    assert ops.bot_paths("pmbot-maker-v4") == ("data/journal-maker-v4", "data/state/maker_v4.json", "paper")
    assert "pmbot-maker-v4" in notify.BOTS and "pmbot-maker-v4" in notify.PAPER_MAKERS and "pmbot-maker-v4" not in notify.TWINS
