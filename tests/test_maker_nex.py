"""reports/155 (19 Dec 2026): the NEX latency probe passed the rule written before its data (reports/153 section 7: cancel after a >= 2.5 bp
move 48 ms median / 63 ms p90, rule <= 100 / <= 250 ms; the old engine 444 / 1459). The maker goes back on the HONEST paper broker with
the NEX answer times. Two PAPER units, each its twin to the last number but the journal, the state file and execution.paper_latency;
no hourly Telegram report for them (owner 8 Dec: no permanent maker reports)."""
import dataclasses
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import notify, ops  # noqa: E402
from pmbot.bot import lock, paper  # noqa: E402
from pmbot.bot.fairmaker import FairMaker, load_maker_config  # noqa: E402
from pmbot.bot.laddermaker import LadderMaker  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
PAIRS = (("maker_v2n.toml", "maker_v2h.toml", "pmbot-maker-v2n"), ("maker_v8n.toml", "maker_v8.toml", "pmbot-maker-v8n"))


class J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))


@pytest.mark.parametrize("new,twin,unit", PAIRS)
def test_nex_units_are_their_twins_on_the_nex_answer_times(new, twin, unit):
    cn, mn = load_maker_config(os.path.join(ROOT, "config", new))
    ct, mt = load_maker_config(os.path.join(ROOT, "config", twin))
    assert cn.execution.mode == "paper" and cn.execution.paper_honest and cn.execution.paper_latency == "nex"
    assert ct.execution.paper_latency == "old"
    assert cn.lock == ct.lock and mn == mt
    assert dataclasses.replace(cn.execution, paper_latency="old") == ct.execution
    assert dataclasses.replace(cn.risk, state_file=ct.risk.state_file) == ct.risk and cn.risk.daily_loss_limit >= 1e4
    tag = unit.rsplit("-", 1)[1]
    assert cn.journal_dir == f"data/journal-maker-{tag}" and cn.risk.state_file == f"data/state/maker_{tag}.json"
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    start_once = re.search(r'^START_ONCE="([^"]*)"', inst, re.M).group(1).split()
    retired = re.search(r'^RETIRED="([^"]*)"', inst, re.M).group(1).split()
    paused = re.search(r'^PAUSED="([^"]*)"', inst, re.M).group(1).split()
    svc = open(os.path.join(ROOT, "deploy", f"{unit}.service")).read()
    assert f"scripts/run_maker.py --config config/{new}" in svc and "--live" not in svc and "CPUWeight=20" in svc and "Nice=10" in svc
    assert unit in start_once and unit in retired and unit not in paused      # 23 Dec (reports/155 section 5): closed by its own rule
    assert f" {unit} " in open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    assert unit in ops.BOT_UNITS and not ops.unit_is_live(unit)
    assert ops.bot_paths(unit) == (cn.journal_dir, cn.risk.state_file, "paper")
    assert unit in notify.BOTS and unit not in notify.PAPER_MAKERS and unit not in notify.TWINS and unit not in notify.TWINS.values()


def test_the_nex_tables_are_used_only_when_asked():
    old, nex = paper.HonestPaperBroker(seed=1), paper.HonestPaperBroker(seed=1, latency="nex")
    assert (old.place_ms, old.cancel_ms) == (paper.HONEST_PLACE_MS, paper.HONEST_CANCEL_MS)
    assert (nex.place_ms, nex.cancel_ms) == (paper.HONEST_PLACE_MS_NEX, paper.HONEST_CANCEL_MS_NEX)
    for t in paper.HONEST_PLACE_MS_NEX + paper.HONEST_CANCEL_MS_NEX:
        assert len(t) == len(paper.HONEST_Q) and list(t) == sorted(t) and t[-1] <= 250      # even the 99.5 % quantile is under 250 ms
    assert len(paper.HONEST_PLACE_MS_NEX) == len(paper.HONEST_CANCEL_MS_NEX) == len(paper.HONEST_STRESS_BP) + 1
    for stress in (0.0, 0.4, 1.0, 2.0, 3.0):                       # every bucket of the Binance move of the last 2 s
        nex.stress = old.stress = (lambda key, s=stress: s)
        a = sorted(nex.latency(nex.cancel_ms, "k") for _ in range(2001))
        b = sorted(old.latency(old.cancel_ms, "k") for _ in range(2001))
        assert a[1000] < 60 and b[1000] > 150, (stress, a[1000], b[1000])   # medians: NEX 41-56 ms, the old engine 195-743 ms
    with pytest.raises(KeyError):
        paper.HonestPaperBroker(latency="fast")


def test_nex_times_only_on_the_honest_paper_broker():
    for over in ({"execution": {"paper_latency": "nex"}}, {"execution": {"paper_latency": "fast"}}):
        with pytest.raises(ValueError, match="paper_latency"):
            lock.load_lock_config(os.path.join(ROOT, "config", "lock15_tier.toml"), overrides=over)   # not an honest paper maker
    with pytest.raises(ValueError):
        load_maker_config(os.path.join(ROOT, "config", "maker_v2n.toml"), overrides={"execution": {"mode": "live"}})
    assert lock.load_lock_config(os.path.join(ROOT, "config", "lock15_live.toml")).execution.paper_latency == "old"


@pytest.mark.parametrize("new,cls", (("maker_v2n.toml", FairMaker), ("maker_v8n.toml", LadderMaker)))
def test_the_units_build_the_honest_broker_with_the_nex_tables(tmp_path, new, cls):
    over = {"risk": {"state_file": str(tmp_path / "s.json"), "kill_file": str(tmp_path / "STOP")}, "journal_dir": str(tmp_path / "j")}
    cfg, mm = load_maker_config(os.path.join(ROOT, "config", new), overrides=over)
    bot = cls(cfg, mm, J())
    assert isinstance(bot.broker, paper.HonestPaperBroker) and bot.broker.mode == "paper"
    assert bot.broker.cancel_ms is paper.HONEST_CANCEL_MS_NEX and bot.broker.place_ms is paper.HONEST_PLACE_MS_NEX
