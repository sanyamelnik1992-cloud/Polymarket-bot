"""Мейкер v7, the resting ladder (pmbot/bot/laddermaker.py, reports/112; owner 3 Dec: "почему мы не успеваем? ... как успевать?" - "брат
делай"). PAPER on the honest broker: several bids a side that are placed once and rest, one cancel call per pull, Binance perpetuals as
the signal. No real-money path is touched: a live config cannot ask for the ladder."""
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
from pmbot.bot.fairmaker import FairMaker, load_maker_config, load_maker_live_config  # noqa: E402
from pmbot.bot.laddermaker import LadderMaker  # noqa: E402
from pmbot.bot.paper import HONEST_KNOWN_MS, HonestPaperBroker  # noqa: E402
from pmbot.bot.state import Book, Window  # noqa: E402
from test_maker_live import LIVE, V2, J  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
V7 = os.path.join(ROOT, "config", "maker_v7.toml")


def run(coro):
    return asyncio.run(coro)


def ladder_bot(tmp_path, lead_bp=10.0, rel=120, maker=None):
    """A window 120 s old, the perpetual 10 bp over its strike (Up ~0.79 by the model), the Up book's mid 0.725 and the Down book's
    0.17 (both under the model: the reference of each side is its book mid). The fair value's one-second move is ~2.3 c, so the
    rungs rest at their minimum depths 3 / 5 / 7 c: Up 0.69 / 0.67 / 0.65, Down 0.14 / 0.12 / 0.10."""
    over = {"risk": {"state_file": str(tmp_path / "s.json"), "kill_file": str(tmp_path / "STOP")}, "journal_dir": str(tmp_path / "j")}
    if maker:
        over["maker"] = maker
    cfg, mm = load_maker_config(V7, overrides=over)
    j = J()
    bot = LadderMaker(cfg, mm, j)
    now = int(time.time() * 1000)
    start = now // 1000 - rel
    w = bot.st.add_window(Window(asset="btc", start=start, slug="s", condition_id="c", token_up="U", token_down="D"))
    px = bot.sig_px("btc")
    for s in range(start - 70, start):
        px.bn_sec_mid[s] = 100.0
    px.bn_hist.append((now - 5000, 100.0 * math.exp(lead_bp * 1e-4)))
    bot.bsig["btc"].r2.extend([1e-8 * 10] * 360)
    bot.bsig["btc"].last_sec = now // 1000 - 2
    bot.st.books["U"] = Book(bids={0.55: 100.0}, asks={0.90: 50.0})
    bot.st.books["D"] = Book(bids={0.09: 100.0}, asks={0.25: 50.0})
    bot.st.feed_alive["clob"]["btc"] = now
    bot.st.feed_alive["binance"] = bot.st.feed_alive["binance_fut"] = now
    calls = {"sleep": [], "cancel": []}

    async def fast(s):
        calls["sleep"].append(s)
    bot.broker.sleep = fast
    real_cancel = bot.broker.cancel

    async def counted(oids, now_ms):
        calls["cancel"].append(list(oids))
        return await real_cancel(oids, now_ms)
    bot.broker.cancel = counted
    return bot, j, w, now, calls


def prices(bot, w, side):
    return [bot.mm_bids[(w.key, side, i)]["price"] for i in range(3) if (w.key, side, i) in bot.mm_bids]


def set_mid(bot, token, mid):
    bot.st.books[token] = Book(bids={round(mid - 0.175, 3): 100.0}, asks={round(mid + 0.175, 3): 50.0})


def test_v7_is_a_paper_ladder_on_the_honest_broker_with_the_futures_signal(tmp_path):
    cfg, mm = load_maker_config(V7)
    assert cfg.execution.mode == "paper" and cfg.execution.paper_honest and cfg.lock.fair_feed == "futures" and cfg.lock.assets == ["btc"]
    assert cfg.risk.daily_loss_limit >= 1e4          # reports/115: a paper test has no daily stop (it froze v7 for 20 h on 4 Dec)
    assert mm.ladder_k == [1.0, 1.75, 2.5] and mm.ladder_min == [0.03, 0.05, 0.07] and cfg.lock.rel_lo == 20.0
    assert (mm.gate_bp, mm.ladder_look_s, mm.max_side_shares, mm.max_unpaired, mm.shares) == (0.0, 1.0, 20, 15, 5)
    bot, j, w, now, calls = ladder_bot(tmp_path)
    assert isinstance(bot.broker, HonestPaperBroker) and bot.timed and not bot.live and bot.fut
    # the ladder needs the honest broker, cannot be live, and the old makers are not ladders
    with pytest.raises(ValueError):
        load_maker_config(V7, overrides={"execution": {"paper_honest": False}})
    with pytest.raises(ValueError):
        load_maker_live_config(LIVE, live_flag=True, overrides={"maker": {"ladder_k": [1.0], "ladder_min": [0.03]}})
    with pytest.raises(ValueError):
        load_maker_config(V7, overrides={"maker": {"ladder_min": [0.05, 0.03, 0.07]}})
    c2, m2 = load_maker_config(V2)
    assert not m2.ladder_k
    with pytest.raises(ValueError):
        LadderMaker(c2, m2, J())
    assert "LadderMaker" in open(os.path.join(ROOT, "scripts", "run_maker.py")).read()


def test_three_rungs_a_side_are_placed_once_at_their_depths(tmp_path):
    bot, j, w, now, calls = ladder_bot(tmp_path)
    d = bot.depths(bot.one_sec_move("btc", 0.8, 118.0))
    assert d == [0.03, 0.05, 0.07]                                       # ~2.3 c a second: the minimum depths rule here
    assert [round(x, 4) for x in bot.depths(0.05)] == [0.05, 0.0875, 0.125]   # a fast market: 1.0 / 1.75 / 2.5 one-second moves
    run(bot.decide_once(now))
    assert prices(bot, w, "U") == [0.69, 0.67, 0.65] and prices(bot, w, "D") == [0.14, 0.12, 0.10]
    assert len(calls["sleep"]) == 2 and not calls["cancel"]              # six bids in two requests: one a side
    q = j.of("mm_quote")
    assert [(r["side"], r["rung"], r["depth"]) for r in q] == [("U", 0, 0.03), ("U", 1, 0.05), ("U", 2, 0.07),
                                                              ("D", 0, 0.03), ("D", 1, 0.05), ("D", 2, 0.07)]
    assert all(bot.broker.is_resting(b["oid"]) for b in bot.mm_bids.values()) and bot.stats["rungs"] == 6
    oids = {k: b["oid"] for k, b in bot.mm_bids.items()}
    run(bot.decide_once(now + 200))                                      # nothing changed: nothing is sent
    assert {k: b["oid"] for k, b in bot.mm_bids.items()} == oids and len(calls["sleep"]) == 2


def test_the_rungs_rest_while_the_price_wiggles_inside_their_band(tmp_path):
    bot, j, w, now, calls = ladder_bot(tmp_path)
    run(bot.decide_once(now))
    oids = {k: b["oid"] for k, b in bot.mm_bids.items()}
    for step, mid in enumerate((0.735, 0.715, 0.745, 0.71, 0.725)):      # +-1.5 c around 0.725: the live maker requoted every cent
        set_mid(bot, "U", mid)
        run(bot.decide_once(now + 200 * (step + 1)))
    assert {k: b["oid"] for k, b in bot.mm_bids.items()} == oids and not calls["cancel"] and len(j.of("mm_quote")) == 6


def test_rungs_the_price_came_to_are_pulled_in_one_call_and_cool(tmp_path):
    bot, j, w, now, calls = ladder_bot(tmp_path)
    run(bot.decide_once(now))
    up = [bot.mm_bids[(w.key, "U", i)]["oid"] for i in range(3)]
    set_mid(bot, "U", 0.70)                                              # 1 c over rung 0 (depth 3 c): nearer than half its depth
    run(bot.decide_once(now + 200))
    assert calls["cancel"] == [[up[0]]] and prices(bot, w, "U") == [0.67, 0.65] and prices(bot, w, "D") == [0.14, 0.12, 0.10]
    assert [(r["rung"], r["why"]) for r in j.of("mm_cancel")] == [(0, "near")] and bot.stats["near"] == 1
    run(bot.decide_once(now + 400))                                      # not placed again at once (ladder_refill_s)
    assert (w.key, "U", 0) not in bot.mm_bids and len(j.of("mm_quote")) == 6
    set_mid(bot, "U", 0.68)                                              # the price fell to the other two: both in ONE call
    run(bot.decide_once(now + 600))
    assert calls["cancel"][1] == [up[1], up[2]] and len(calls["cancel"]) == 2 and not prices(bot, w, "U")
    bot._cool.clear()                                                    # ... and after the pause the ladder is laid again, lower
    run(bot.decide_once(now + 800))
    assert prices(bot, w, "U") == [0.65, 0.63, 0.61]


def test_a_rung_left_behind_follows_only_after_the_wait(tmp_path):
    bot, j, w, now, calls = ladder_bot(tmp_path)
    run(bot.decide_once(now))
    up = [bot.mm_bids[(w.key, "U", i)]["oid"] for i in range(3)]
    set_mid(bot, "U", 0.85)                                              # Up's reference 0.725 -> the model's ~0.80: 11 c over rung 0
    run(bot.decide_once(now + 200))
    assert not calls["cancel"] and prices(bot, w, "U") == [0.69, 0.67, 0.65] and (w.key, "U", 0) in bot._far   # not at once: no chasing
    for k in bot._far:
        bot._far[k] -= 3100                                              # ... it stayed away for more than ladder_up_s
    run(bot.decide_once(now + 400))
    assert calls["cancel"] == [up] and [r["why"] for r in j.of("mm_cancel")] == ["far"] * 3 and bot.stats["far"] == 3
    run(bot.decide_once(now + 600))
    assert len(prices(bot, w, "U")) == 3 and 0.75 <= prices(bot, w, "U")[0] <= 0.78 and prices(bot, w, "D") == [0.14, 0.12, 0.10]


def test_a_fast_move_against_a_side_pulls_its_rungs_before_the_price_is_there(tmp_path):
    """The perpetual fell 2 bp within the last second: ~4.7 c of Up's fair value at this moment of the window. The book has not moved
    yet, but the move is taken as still coming: Up's rungs (3 / 5 / 7 c under the book) go in ONE call; Down, which the move favours,
    rests. A slow drift of the same size would not touch them (test_the_rungs_rest_while_the_price_wiggles...)."""
    bot, j, w, now, calls = ladder_bot(tmp_path)
    run(bot.decide_once(now))
    up = [bot.mm_bids[(w.key, "U", i)]["oid"] for i in range(3)]
    px = bot.sig_px("btc")
    t = int(time.time() * 1000)
    px.bn_hist.append((t - 50, px.bn_hist[-1][1] * math.exp(-2e-4)))
    assert not bot.gate_blocks("btc", "U") and bot.jump_bp("btc", t) < bot.pull_limit_bp("btc")     # no fixed gate, not a jump
    run(bot.decide_once(t))
    assert calls["cancel"] == [up] and not prices(bot, w, "U") and prices(bot, w, "D") == [0.14, 0.12, 0.10]
    assert {(r["side"], r["why"]) for r in j.of("mm_cancel")} == {("U", "near")}
    # a 0.3 bp tick (0.7 c) does nothing: the first smoke run's fixed gate pulled resting rungs on every such tick
    bot2, j2, w2, now2, calls2 = ladder_bot(tmp_path / "b")
    run(bot2.decide_once(now2))
    px2 = bot2.sig_px("btc")
    t2 = int(time.time() * 1000)
    px2.bn_hist.append((t2 - 50, px2.bn_hist[-1][1] * math.exp(-0.3e-4)))
    run(bot2.decide_once(t2))
    assert not calls2["cancel"] and prices(bot2, w2, "U") == [0.69, 0.67, 0.65]


def test_a_configured_gate_still_pulls_the_whole_side_with_one_call(tmp_path):
    bot, j, w, now, calls = ladder_bot(tmp_path, maker={"gate_bp": 0.3, "gate_s": 1.0, "gate_hold_s": 2.0})
    run(bot.decide_once(now))
    up = [bot.mm_bids[(w.key, "U", i)]["oid"] for i in range(3)]
    px = bot.sig_px("btc")
    t = int(time.time() * 1000)
    px.bn_hist.append((t - 50, px.bn_hist[-1][1] * math.exp(-0.5e-4)))   # the perpetual fell 0.5 bp within the last second
    assert bot.gate_blocks("btc", "U") and not bot.gate_blocks("btc", "D")
    run(bot.decide_once(t))
    assert calls["cancel"] == [up] and not prices(bot, w, "U") and prices(bot, w, "D") == [0.14, 0.12, 0.10]
    assert {(r["side"], r["why"]) for r in j.of("mm_cancel")} == {("U", "gate")}


def test_the_honest_broker_takes_several_bids_in_one_request():
    slept = []
    now = [1_000_000]

    async def sleep(s):
        slept.append(s)
        now[0] += int(round(s * 1000))
    asks = {"UP": 0.60}
    br = HonestPaperBroker(seed=4, sleep=sleep, clock=lambda: now[0], ask=lambda tok: asks.get(tok))
    oids = run(br.place_many([("UP", "btc-1", "U", 0.50, 5, 100.0), ("UP", "btc-1", "U", 0.48, 5, 0.0), ("UP", "btc-1", "U", 0.60, 5, 0.0)], now[0]))
    assert len(slept) == 1 and oids[0] and oids[1] and oids[2] is None    # one answer time; the bid at the ask was refused
    assert br.orders[oids[0]].live_from == br.orders[oids[1]].live_from and br.is_resting(oids[0]) and br.stats["crossed"] == 1
    assert run(br.place_many([("UP", "btc-1", "U", 0.47, 5, 0.0)], now[0])) == [None]      # the token pauses 300 ms after a refusal
    with pytest.raises(ValueError):
        run(br.place_many([], now[0]))


def test_a_fill_is_booked_to_its_rung_which_then_cools(tmp_path):
    bot, j, w, now, calls = ladder_bot(tmp_path)
    run(bot.decide_once(now))
    b0 = bot.mm_bids[(w.key, "U", 0)]
    ts = bot.broker.orders[b0["oid"]].live_from + 1
    bot.broker.on_public_trade("U", lambda t: "D" if t == "U" else "U", "SELL", 0.68, 5, ts)     # through rung 0 (0.69) only
    bot.broker.pump(ts + HONEST_KNOWN_MS[-1] + 1)
    f = j.of("mm_fill")
    assert len(f) == 1 and (f[0]["side"], f[0]["price"], f[0]["size"]) == ("U", 0.69, 5) and bot.held(w.key) == (5.0, 0)
    assert (w.key, "U", 0) not in bot.mm_bids and (w.key, "U") not in bot.mm_bids and (w.key, "U", 0) in bot._cool
    assert prices(bot, w, "U") == [0.67, 0.65] and len(bot.entries[w.key]) == 1 and bot.entries[w.key][0]["p"] is not None
    run(bot.decide_once(now + 200))                                      # the filled rung is not refilled at once
    assert (w.key, "U", 0) not in bot.mm_bids


def test_the_unit_is_registered_paper_only_and_starts_once():
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    start_once = re.search(r'^START_ONCE="([^"]*)"', inst, re.M).group(1).split()
    paused = re.search(r'^PAUSED="([^"]*)"', inst, re.M).group(1).split()
    u = "pmbot-maker-v7"
    svc = open(os.path.join(ROOT, "deploy", f"{u}.service")).read()
    assert "scripts/run_maker.py --config config/maker_v7.toml" in svc and "--live" not in svc and "CPUWeight=20" in svc and "Nice=10" in svc
    assert u in start_once and u not in paused and f" {u} " in inst and f" {u} " in open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    assert u in ops.BOT_UNITS and not ops.unit_is_live(u)
    assert ops.bot_paths(u) == ("data/journal-maker-v7", "data/state/maker_v7.json", "paper")
    assert u in notify.BOTS and u in notify.PAPER_MAKERS and u not in notify.TWINS and u not in notify.TWINS.values()
    # the old makers are still FairMaker: nothing of theirs changed
    cfg, mm = load_maker_config(V2)
    assert not mm.ladder_k and FairMaker is not LadderMaker


def test_the_challengers_v7e_v7f_change_only_how_early_a_rung_is_pulled():
    """reports/115: the same ladder, rungs pulled earlier (and, for v7f, deeper): nothing else may differ from v7."""
    cb, mb = load_maker_config(V7)
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    start_once = re.search(r'^START_ONCE="([^"]*)"', inst, re.M).group(1).split()
    paused = re.search(r'^PAUSED="([^"]*)"', inst, re.M).group(1).split()
    retired = re.search(r'^RETIRED="([^"]*)"', inst, re.M).group(1).split()     # reports/124: the maker is closed (8 Dec)
    upd = open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    for name, want in (("v7e", {"ladder_in": 0.7, "ladder_min": [0.04, 0.06, 0.08]}),
                       ("v7f", {"ladder_in": 0.85, "ladder_k": [1.5, 2.25, 3.0], "ladder_min": [0.05, 0.07, 0.09]})):
        c, m = load_maker_config(os.path.join(ROOT, "config", f"maker_{name}.toml"))
        assert c.execution.mode == "paper" and c.execution.paper_honest and c.lock == cb.lock
        a, b = dataclasses.asdict(m), dataclasses.asdict(mb)
        assert {k for k in a if a[k] != b[k]} == set(want) and all(a[k] == v for k, v in want.items())
        ra, rb = dataclasses.asdict(c.risk), dataclasses.asdict(cb.risk)
        assert {k for k in ra if ra[k] != rb[k]} == {"state_file"}
        assert c.journal_dir == f"data/journal-maker-{name}" and c.risk.state_file == f"data/state/maker_{name}.json"
        u = f"pmbot-maker-{name}"
        svc = open(os.path.join(ROOT, "deploy", f"{u}.service")).read()
        assert f"scripts/run_maker.py --config config/maker_{name}.toml" in svc and "--live" not in svc and "CPUWeight=20" in svc and "Nice=10" in svc
        assert u in start_once and u in retired and f" {u} " in inst and f" {u} " in upd   # paused 5 Dec (reports/116-117), retired 8 Dec
        assert u in ops.BOT_UNITS and not ops.unit_is_live(u)
        assert ops.bot_paths(u) == (f"data/journal-maker-{name}", f"data/state/maker_{name}.json", "paper")
        assert u in notify.BOTS and u in notify.PAPER_MAKERS and u not in notify.TWINS and u not in notify.TWINS.values()
        with pytest.raises(ValueError):                  # the ladder still cannot be live
            load_maker_live_config(LIVE, live_flag=True, overrides={"maker": {"ladder_k": [1.0], "ladder_min": [0.03]}})


def test_v7e_pulls_a_rung_at_70_percent_of_its_depth_where_v7_still_rests(tmp_path):
    over = {"ladder_in": 0.7, "ladder_min": [0.04, 0.06, 0.08]}
    bot, j, w, now, calls = ladder_bot(tmp_path / "e", maker=over)
    run(bot.decide_once(now))
    assert prices(bot, w, "U") == [0.68, 0.66, 0.64]                    # reference 0.725 less 4 / 6 / 8 c
    set_mid(bot, "U", 0.715)                                             # rung 0 keeps 3.5 c: more than 0.7 x 4 c = 2.8 c
    run(bot.decide_once(now + 200))
    assert not calls["cancel"]
    set_mid(bot, "U", 0.706)                                             # 2.6 c left: under 2.8 c -> pulled
    run(bot.decide_once(now + 400))
    assert [(r["rung"], r["why"]) for r in j.of("mm_cancel")] == [(0, "near")] and prices(bot, w, "U") == [0.66, 0.64]
    v7, j7, w7, now7, calls7 = ladder_bot(tmp_path / "v7")               # v7 at the same market: its 3 c rung (0.69) keeps 1.6 c > 0.5 x 3 c
    run(v7.decide_once(now7))
    set_mid(v7, "U", 0.706)
    run(v7.decide_once(now7 + 400))
    assert not calls7["cancel"] and prices(v7, w7, "U") == [0.69, 0.67, 0.65]
