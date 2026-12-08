"""Мейкер v2f (reports/105 section 8, owner 2 Dec: "а мы можем ... запариться с сервером что бы уменьшить время по максимуму, разве это не
сработает?" - "Давай"): the rule of v2 to the last number; the only difference is the speed the PAPER broker assumes for an order and its
cancel (40 / 40 ms instead of 150 / 190). It measures what the order path's speed is worth; real money and the live rule are not touched."""
import asyncio
import dataclasses as dc
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import makerstats, notify, ops  # noqa: E402
from pmbot.bot.fairmaker import load_maker_config, load_maker_live_config  # noqa: E402
from pmbot.bot.paper import PaperBroker  # noqa: E402
from test_maker_live import LIVE, V2  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
V2F = os.path.join(ROOT, "config", "maker_v2f.toml")


def test_v2f_is_v2_with_a_fast_order_path_and_nothing_else():
    c2, m2 = load_maker_config(V2)
    cf, mf = load_maker_config(V2F)
    assert cf.execution.mode == "paper" and cf.lock.assets == ["btc"]
    assert cf.lock == c2.lock and mf == m2                                  # every [lock] and [maker] number
    r2, rf = dc.asdict(c2.risk), dc.asdict(cf.risk)
    assert {k for k in r2 if r2[k] != rf[k]} == {"state_file"}               # the same caps, stops and next-day resume
    e2, ef = dc.asdict(c2.execution), dc.asdict(cf.execution)
    assert {k for k in e2 if e2[k] != ef[k]} == {"paper_place_ms", "paper_cancel_ms"}
    assert (c2.execution.paper_place_ms, c2.execution.paper_cancel_ms) == (150, 190)
    assert (cf.execution.paper_place_ms, cf.execution.paper_cancel_ms) == (40, 40)
    assert cf.journal_dir == "data/journal-maker-v2f" and cf.risk.state_file == "data/state/maker_v2f.json"
    # and so it is the live test's rule too (tests/test_maker_live.py keeps v2 equal to it)
    live, lm, _ = load_maker_live_config(LIVE, live_flag=True)
    assert cf.lock.rel_lo == live.lock.rel_lo and mf.dog_spread == lm.dog_spread and mf.max_unpaired == lm.max_unpaired


def test_what_the_fast_path_changes_in_the_paper_broker():
    """A trade 100 ms after the cancel decision still fills a 190 ms cancel (v2) but not a 40 ms one (v2f); a re-bid placed right after
    a cancel goes live after cancel + place: 340 ms for v2, 80 ms for v2f (more time in the book: the A/B must be read in c a share)."""
    def fills_of(place_ms, cancel_ms):
        got = []
        b = PaperBroker(place_ms, cancel_ms, on_fill=got.append)
        oid = asyncio.run(b.place("UP", "k", "BUY", 0.50, 5, 0))
        asyncio.run(b.cancel([oid], 1000))
        b.on_public_trade("UP", lambda t: "DOWN", "SELL", 0.49, 5, 1100)
        return sum(f["size"] for f in got)
    assert fills_of(150, 190) == 5 and fills_of(40, 40) == 0

    def rebid_live_from(place_ms, cancel_ms):
        b = PaperBroker(place_ms, cancel_ms)
        old = asyncio.run(b.place("UP", "k", "BUY", 0.50, 5, 0))
        asyncio.run(b.cancel([old], 1000))
        new = asyncio.run(b.place("UP", "k", "BUY", 0.49, 5, 1010))
        return b.orders[new].live_from
    assert rebid_live_from(150, 190) == 1340 and rebid_live_from(40, 40) == 1080


def test_the_unit_is_registered_and_starts_once_and_the_live_twin_stays_v2():
    svc = open(os.path.join(ROOT, "deploy", "pmbot-maker-v2f.service")).read()
    assert "scripts/run_maker.py --config config/maker_v2f.toml" in svc and "--live" not in svc and "CPUWeight=20" in svc
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    start_once = re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()
    retired = re.search(r'(?m)^RETIRED="([^"]*)"', inst).group(1).split()
    assert "pmbot-maker-v2f" in start_once and " pmbot-maker-v2f " in inst
    assert "pmbot-maker-v2f" in retired                    # 3 Dec: plain-broker makers paused; 8 Dec retired (reports/124: maker closed)
    assert " pmbot-maker-v2f " in open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    assert "pmbot-maker-v2f" in ops.BOT_UNITS and not ops.unit_is_live("pmbot-maker-v2f")
    assert ops.bot_paths("pmbot-maker-v2f") == ("data/journal-maker-v2f", "data/state/maker_v2f.json", "paper")
    assert "pmbot-maker-v2f" in notify.BOTS and "pmbot-maker-v2f" in notify.PAPER_MAKERS
    assert "pmbot-maker-v2f" not in notify.TWINS and "pmbot-maker-v2f" not in notify.TWINS.values()
    assert notify.TWINS["pmbot-maker-v2"] == "pmbot-maker-live" and makerstats.TWIN == "pmbot-maker-v2"
