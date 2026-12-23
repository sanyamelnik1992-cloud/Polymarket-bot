"""reports/156 (19 Dec 2026): pmbot-maker-v2nx = pmbot-maker-v2n (the v2 rule on the honest paper broker with the NEX answer times) but
REACTING as fast as NEX allows: the Binance USD-M perpetuals as the signal (lock.fair_feed = "futures") and the stale guard
(maker.stale_c = 0.005: a bid is pulled on the first tick after which the side's fair value is below bid + 0.5 c, and no bid rests closer
than that). A paired A/B on the same windows; PAPER ONLY; no Telegram report (owner 8 Dec)."""
import asyncio
import dataclasses
import math
import os
import re
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import notify, ops  # noqa: E402
from pmbot.bot import makerreport  # noqa: E402
from pmbot.bot.fairmaker import FairMaker, load_maker_config  # noqa: E402
from pmbot.bot.state import Book, Window  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
V2N = os.path.join(ROOT, "config", "maker_v2n.toml")
V2NX = os.path.join(ROOT, "config", "maker_v2nx.toml")
UNIT = "pmbot-maker-v2nx"


class J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))

    def of(self, kind):
        return [kw for k, kw in self.ev if k == kind]


class FakeHonest:
    """A paper broker whose calls take time (honest = True turns the urgent guard on, as on the honest paper broker)."""
    mode = "paper"
    honest = True

    def __init__(self):
        self.calls, self.n = [], 0

    async def place(self, token, key, side, price, size, now_ms, expiration_s=None, queue_ahead=None, end_s=None):
        self.calls.append(("place", token, side, price, size))
        self.n += 1
        return f"h{self.n}"

    async def cancel(self, oids, now_ms):
        self.calls.append(("cancel", tuple(oids)))
        return set()

    def is_resting(self, oid):
        return True

    def on_public_trade(self, *a, **kw):
        pass

    def gc(self, now_ms):
        pass


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def bot_at(tmp_path, maker=None, rel=140, lead_bp=5.0):
    over = {"risk": {"state_file": str(tmp_path / "s.json"), "kill_file": str(tmp_path / "STOP")},
            "lock": {"fair_feed": "spot"},                       # the fixture feeds the spot store; the guard does not care which
            "maker": {"gate_bp": 0.0, **(maker or {})}}          # the gate off: only the stale guard can pull on a small move
    cfg, mm = load_maker_config(V2NX, overrides=over)
    j, br = J(), FakeHonest()
    bot = FairMaker(cfg, mm, j, broker=br)
    now = int(time.time() * 1000)
    start = now // 1000 - rel
    w = bot.st.add_window(Window(asset="btc", start=start, slug="s", condition_id="c", token_up="U", token_down="D"))
    px = bot.st.prices["btc"]
    for s in range(start - 70, start):
        px.bn_sec_mid[s] = 100.0
    px.bn_hist.append((now - 5000, 100.0 * math.exp(lead_bp * 1e-4)))
    bot.bsig["btc"].r2.extend([1e-8 * 10] * 360)
    bot.bsig["btc"].last_sec = now // 1000 - 2
    bot.st.books["U"] = Book(bids={0.70: 100.0}, asks={0.90: 50.0})   # Up mid 0.80 above its fair value (~0.68): the bid follows the fair
    bot.st.books["D"] = Book(bids={0.09: 100.0}, asks={0.45: 50.0})
    bot.st.feed_alive["clob"]["btc"] = now
    bot.st.feed_alive["binance"] = now
    return bot, j, br, w, now


def test_v2nx_is_v2n_but_the_futures_signal_and_the_stale_guard():
    cx, mx = load_maker_config(V2NX)
    cn, mn = load_maker_config(V2N)
    assert cx.lock.fair_feed == "futures" and cn.lock.fair_feed == "spot"
    assert cx.lock == dataclasses.replace(cn.lock, fair_feed="futures")
    assert mx.stale_c == 0.005 and mn.stale_c == 0.0 and mx == dataclasses.replace(mn, stale_c=0.005)
    assert cx.execution == cn.execution and cx.execution.paper_honest and cx.execution.paper_latency == "nex"
    assert cx.execution.mode == "paper" and dataclasses.replace(cx.risk, state_file=cn.risk.state_file) == cn.risk
    assert cx.journal_dir == "data/journal-maker-v2nx" and cx.risk.state_file == "data/state/maker_v2nx.json"
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    lists = {k: re.search(rf'^{k}="([^"]*)"', inst, re.M).group(1).split() for k in ("START_ONCE", "RETIRED", "PAUSED")}
    assert UNIT in lists["START_ONCE"] and UNIT in lists["RETIRED"] and UNIT not in lists["PAUSED"]     # 23 Dec: closed (reports/155 section 5)
    svc = open(os.path.join(ROOT, "deploy", f"{UNIT}.service")).read()
    assert "scripts/run_maker.py --config config/maker_v2nx.toml" in svc and "--live" not in svc
    assert "Nice=10" in svc and "CPUWeight=20" in svc                  # the same priority as v2n: a fair A/B
    assert f" {UNIT} " in open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    assert UNIT in ops.BOT_UNITS and not ops.unit_is_live(UNIT) and ops.bot_paths(UNIT) == (cx.journal_dir, cx.risk.state_file, "paper")
    assert UNIT in notify.BOTS and UNIT not in notify.PAPER_MAKERS and UNIT not in notify.TWINS and UNIT not in notify.TWINS.values()


def test_stale_c_is_bounded_and_not_for_the_ladder():
    with pytest.raises(ValueError, match="stale_c"):
        load_maker_config(V2NX, overrides={"maker": {"stale_c": 0.06}})
    with pytest.raises(ValueError, match="stale_c"):
        load_maker_config(V2NX, overrides={"maker": {"stale_c": -0.001}})
    with pytest.raises(ValueError, match="stale_c"):
        load_maker_config(os.path.join(ROOT, "config", "maker_v8n.toml"), overrides={"maker": {"stale_c": 0.005}})
    for name in os.listdir(os.path.join(ROOT, "config")):             # every other maker config is unchanged: the key is off
        if name.startswith("maker_") and name != "maker_v2nx.toml" and "live" not in name:
            assert load_maker_config(os.path.join(ROOT, "config", name))[1].stale_c == 0.0, name


def test_the_stale_guard_pulls_on_the_first_tick_that_leaves_a_bid_too_close(tmp_path):
    bot, j, br, w, now = bot_at(tmp_path)
    run(bot.decide_once(now))
    up = bot.mm_bids[(w.key, "U")]
    p0 = bot._side_fair(w.key, "U", now)
    assert up["price"] <= p0 - 0.005 + 1e-9                           # placed at least stale_c under the fair value
    br.calls.clear()
    px = bot.st.prices["btc"]
    px.bn_hist.append((now + 50, 100.0 * math.exp(4.9e-4)))            # -0.1 bp: the bid is still far enough under the fair value

    async def go(ticks):
        for _ in range(ticks):
            bot._on_tick("btc")
            await asyncio.sleep(0.02)
    run(go(1))
    assert not [c for c in br.calls if c[0] == "cancel"]
    px.bn_hist.append((now + 100, 100.0 * math.exp(3e-4)))             # -2 bp: under the 4+ bp jump pull, the gate is off here
    assert bot._side_fair(w.key, "U", now) < up["price"] + 0.005       # ... but the Up fair value fell to within 0.5 c of our bid
    run(go(1))
    cancels = [c for c in br.calls if c[0] == "cancel"]
    assert cancels == [("cancel", (up["oid"],))]                      # only the Up bid, at once, from the Binance callback
    assert (w.key, "U") not in bot.mm_bids and (w.key, "D") in bot.mm_bids
    assert [x["why"] for x in j.of("mm_cancel")] == ["stale"] and bot.stats["stale"] == 1 and not bot._guard_busy["btc"]
    assert makerreport.cancel_group("stale") == "gate"                  # the hourly record counts it with the gate, not as trouble


def test_off_by_default_the_same_tick_pulls_nothing(tmp_path):
    bot, j, br, w, now = bot_at(tmp_path, maker={"stale_c": 0.0})
    run(bot.decide_once(now))
    br.calls.clear()
    bot.st.prices["btc"].bn_hist.append((now + 100, 100.0 * math.exp(3e-4)))

    async def go():
        bot._on_tick("btc")
        await asyncio.sleep(0.02)
    run(go())
    assert not br.calls and (w.key, "U") in bot.mm_bids and "stale" not in bot.stats


def test_no_bid_rests_closer_than_stale_c_to_the_fair_value(tmp_path):
    bot, j, br, w, now = bot_at(tmp_path, maker={"half_spread": 0.005, "stale_c": 0.02})
    run(bot.decide_once(now))
    p = bot._side_fair(w.key, "U", now)
    up = bot.mm_bids[(w.key, "U")]
    assert up["price"] <= p - 0.02 + 1e-9 and up["price"] == round(math.floor((p - 0.02) * 100 + 1e-9) / 100, 2)
    plain, _, _, w2, now2 = bot_at(tmp_path / "b", maker={"half_spread": 0.005, "stale_c": 0.0})
    run(plain.decide_once(now2))
    assert plain.mm_bids[(w2.key, "U")]["price"] > up["price"]          # without the key the same rule bids closer
