"""reports/121: the 12:00 ET range buckets (pmbot/bot/buckets.py RangeBot, zone "range"). Synthetic times only."""
import asyncio
import json
import math
import os
import re

import pytest

from pmbot import notify, ops
from pmbot.bot import buckets as R
from pmbot.bot.lock import load_lock_config

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _cfg(**lock):
    return load_lock_config(os.path.join(ROOT, "config", "range.toml"), {"lock": lock} if lock else None).lock


def test_buckets_and_keys():
    assert R.bucket_of("<50,000") == (0.0, 50000.0)
    assert R.bucket_of("50,000-52,000") == (50000.0, 52000.0)
    assert R.bucket_of(">68,000") == (68000.0, math.inf)
    assert R.bucket_of("1,200-1,300") == (1200.0, 1300.0) and R.bucket_of("flat") is None
    k = R.range_key("btc", 68000.0, math.inf, 1796400000)
    assert k == "btc#68000_inf-1796400000" and R.parse_range_key(k) == ("btc", 68000.0, math.inf, 1796400000)
    assert R.parse_range_key(R.range_key("eth", 0.0, 1200.0, 5))[1:3] == (0.0, 1200.0)
    assert R.in_bucket(52000.0, 52000.0, 54000.0) and not R.in_bucket(54000.0, 52000.0, 54000.0)   # a boundary goes up
    assert R.range_slug("btc", 1796576400) .startswith("bitcoin-price-on-")


def test_parse_range_event():
    e = {"slug": "bitcoin-price-on-december-4-2026", "endDate": "2026-12-04T17:00:00Z", "markets": [
        {"groupItemTitle": "<50,000", "outcomes": '["Yes", "No"]', "clobTokenIds": '["y1", "n1"]', "conditionId": "c1",
         "closed": True, "outcomePrices": '["0", "1"]', "feeSchedule": {"rate": 0.01}},
        {"groupItemTitle": "50,000-52,000", "outcomes": '["Yes", "No"]', "clobTokenIds": '["y2", "n2"]', "conditionId": "c2",
         "closed": True, "outcomePrices": '["1", "0"]'},
        {"groupItemTitle": "?", "outcomes": '["Yes", "No"]', "clobTokenIds": '["a", "b"]', "conditionId": "c3"}]}
    ms = R.parse_range_event(e)
    assert [(m["lo"], m["hi"], m["winner"]) for m in ms] == [(0.0, 50000.0, "No"), (50000.0, 52000.0, "Yes")]
    assert ms[0]["token_yes"] == "y1" and ms[0]["end"] == R.iso_ts("2026-12-04T17:00:00Z")


def test_decide_range_inside_outside_and_guards():
    c = _cfg()
    end = 1_000_000.0
    now = (end - 3600) * 1000                              # 1 h before the end: inside the 2 h zone
    sig = 0.5e-4                                           # 0.5 bp a second -> sigma * sqrt(3600) = 30 bp
    ask = (0.97, 100.0)
    # inside [50 000, 52 000) at 51 000: ~200 bp to each edge = ~6.6 sigma -> YES
    s, ctx = R.decide_range(c, end, 50000.0, 52000.0, now, 51000.0, sig, 51000.0, 51000.0, ask, ask)
    assert s and s["side"] == "U" and s["z"] > 6
    # outside, far below 60 000-62 000 -> NO
    s, _ = R.decide_range(c, end, 60000.0, 62000.0, now, 51000.0, sig, 51000.0, 51000.0, ask, ask)
    assert s and s["side"] == "D"
    # close to an edge (50 bp = 1.7 sigma) -> nothing
    s, ctx = R.decide_range(c, end, 50000.0, 52000.0, now, 51745.0, sig, 51745.0, 51745.0, ask, ask)
    assert s is None and ctx["why"] == "z"
    # the bottom bucket (no lower edge), price far below its top: YES; a move toward the top is adverse
    s, _ = R.decide_range(c, end, 0.0, 50000.0, now, 45000.0, sig, 45000.0, 45000.0, ask, ask)
    assert s and s["side"] == "U"
    s, ctx = R.decide_range(c, end, 0.0, 50000.0, now, 45000.0, sig, 44960.0, 44960.0, ask, ask)   # +8.9 bp in 1 s, toward 50 000
    assert s is None and ctx["why"] == "binance_against"
    # the top bucket, price far below it: NO; a fall is good for that NO
    s, _ = R.decide_range(c, end, 68000.0, math.inf, now, 45000.0, sig, 45050.0, 45050.0, ask, ask)
    assert s and s["side"] == "D"
    # asks outside 0.95-0.99, outside the zone
    assert R.decide_range(c, end, 50000.0, 52000.0, now, 51000.0, sig, 51000.0, 51000.0, (0.995, 9), ask)[1]["why"] == "ask_too_high"
    assert R.decide_range(c, end, 50000.0, 52000.0, now, 51000.0, sig, 51000.0, 51000.0, (0.90, 9), ask)[1]["why"] == "ask_too_low"
    assert R.decide_range(c, end, 50000.0, 52000.0, (end - 9000) * 1000, 51000.0, sig, 51000.0, 51000.0, ask, ask)[1]["why"] == "time"


class J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        assert "kind" not in kw
        self.ev.append({"type": kind, **kw})


def test_provisional_and_settlement_by_bucket(tmp_path):
    cfg = load_lock_config(os.path.join(ROOT, "config", "range.toml"), {"risk": {"state_file": str(tmp_path / "s.json")}})
    j = J()
    bot = R.RangeBot(cfg, j)
    key = R.range_key("btc", 50000.0, 52000.0, 1796400000)
    bot.entries[key] = [{"side": "U", "shares": 100.0, "price": 0.97, "cost": 97.0, "fee": 0.03, "t": 1.0, "limit": 0.99, "p": 1.0}]
    bot._provisional_close(key, 50000.0)                   # on the lower boundary: inside
    assert bot.risk["provisional"][key] == pytest.approx(2.97)
    ms = [{"lo": 50000.0, "hi": 52000.0, "winner": "Yes"}, {"lo": 52000.0, "hi": 54000.0, "winner": "No"}]
    bot._settle_markets([key], ms)
    st = [e for e in j.ev if e["type"] == "settle"][0]
    assert st["winner"] == "Up" and st["pnl"] == pytest.approx(2.97)


def test_config_paper_only_and_wired():
    with pytest.raises(ValueError):
        load_lock_config(os.path.join(ROOT, "config", "range.toml"), {"execution": {"mode": "live"}})
    text = open(os.path.join(ROOT, "deploy", "pmbot-range.service")).read()
    assert "--config config/range.toml" in text and "--live" not in text
    assert "pmbot-range" in ops.BOT_UNITS and "pmbot-range" in notify.BOTS
    for f in ("install_units.sh", "autoupdate.sh"):
        assert " pmbot-range " in open(os.path.join(ROOT, "deploy", f)).read(), f
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    assert "pmbot-range" in re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()
