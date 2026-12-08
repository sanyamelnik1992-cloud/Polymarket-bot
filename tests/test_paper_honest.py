"""The honest paper broker (pmbot/bot/paper.py HonestPaperBroker, reports/110, owner 3 Dec: "на бумаге мы тоже зарабатываем, но почему то
когда выходим в лайф только теряем"). The plain paper broker earned +1.7 c a share with the rule that lost 1.6 c a share on real money;
this one copies what the live exchange did to 7 667 real orders. Paper only: no real-money path is touched."""
import asyncio
import dataclasses as dc
import math
import os
import random
import re
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import notify, ops  # noqa: E402
from pmbot.bot.fairmaker import FairMaker, load_maker_config, load_maker_live_config  # noqa: E402
from pmbot.bot.paper import (HONEST_CANCEL_MS, HONEST_KNOWN_MS, HONEST_PLACE_MS, HONEST_Q, HONEST_STRESS_BP,  # noqa: E402
                             HonestPaperBroker, PaperBroker, sample_q)
from pmbot.bot.state import Book, Window  # noqa: E402
from test_maker_live import LIVE, V2, J  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
V2H = os.path.join(ROOT, "config", "maker_v2h.toml")
V3 = os.path.join(ROOT, "config", "maker_v3.toml")
V3H = os.path.join(ROOT, "config", "maker_v3h.toml")
OTHER = lambda t: "DOWN" if t == "UP" else "UP"  # noqa: E731


def run(coro):
    return asyncio.run(coro)


class World:
    """What the broker asks the bot for, a clock the test moves, and a sleep that only moves that clock."""

    def __init__(self, seed=1):
        self.now = 1_000_000
        self.stress_bp = 0.0
        self.levels = {}          # (token, price) -> displayed size
        self.asks = {}            # token -> best ask
        self.fills = []
        self.slept = []
        self.br = HonestPaperBroker(on_fill=self.fills.append, stress=lambda key: self.stress_bp,
                                    level=lambda tok, px: self.levels.get((tok, round(px, 2)), 0.0),
                                    ask=lambda tok: self.asks.get(tok), seed=seed, sleep=self.sleep, clock=lambda: self.now)

    async def sleep(self, s):
        self.slept.append(s)
        self.now += int(round(s * 1000))

    def place(self, price=0.50, size=5, queue=0.0, token="UP", side="U"):
        return run(self.br.place(token, "btc-1", side, price, size, self.now, queue_ahead=queue))


def test_the_tables_are_the_live_measurements_and_grow_with_the_binance_move():
    assert len(HONEST_PLACE_MS) == len(HONEST_CANCEL_MS) == len(HONEST_STRESS_BP) + 1
    assert all(len(row) == len(HONEST_Q) for row in HONEST_PLACE_MS + HONEST_CANCEL_MS) and len(HONEST_KNOWN_MS) == len(HONEST_Q)
    med = HONEST_Q.index(0.5)
    assert [r[med] for r in HONEST_CANCEL_MS] == [195, 306, 435, 428, 743]          # a cancel: calm ... after a 2.5 bp move
    assert HONEST_CANCEL_MS[0][med] < 250 < HONEST_CANCEL_MS[2][med]                # the taker hold is 250 ms: lost after a move
    r = random.Random(7)
    xs = sorted(sample_q(HONEST_CANCEL_MS[2], r.random()) for _ in range(20000))
    assert 400 < xs[10000] < 470 and 760 < xs[15000] < 860 and xs[0] > 0 and xs[-1] <= HONEST_CANCEL_MS[2][-1]
    assert sample_q((10, 20, 30, 40, 50, 60, 70), 0.5) == 30 and sample_q((10, 20, 30, 40, 50, 60, 70), 0.999) == 70


def test_a_call_takes_the_exchanges_time_and_longer_after_a_move():
    w = World(seed=3)
    calm = []
    for _ in range(300):
        w.slept.clear()
        w.place()
        calm.append(w.slept[-1])
    w.stress_bp = 1.0
    hot = []
    for _ in range(300):
        w.slept.clear()
        w.place()
        hot.append(w.slept[-1])
    calm.sort(), hot.sort()
    assert 0.12 < calm[150] < 0.25 and 0.24 < hot[150] < 0.42 and hot[225] > calm[225] * 1.3
    # the plain broker returns at once and its order is live after a constant
    b = PaperBroker(150, 190)
    oid = run(b.place("UP", "k", "U", 0.5, 5, 0))
    assert b.orders[oid].live_from == 150


def test_an_order_cannot_fill_before_it_arrived_and_the_bot_learns_of_a_fill_late():
    w = World(seed=5)
    t0 = w.now
    oid = w.place(0.50)
    o = w.br.orders[oid]
    assert t0 < o.live_from <= w.now and w.br.is_resting(oid)
    w.br.on_public_trade("UP", OTHER, "SELL", 0.49, 5, o.live_from - 1)          # matched before our bid was in the book
    assert o.remaining == 5
    ts = w.now + 10
    w.br.on_public_trade("UP", OTHER, "SELL", 0.49, 5, ts)                       # through our price: filled at the exchange
    assert o.remaining == 0 and w.fills == [] and w.br.is_resting(oid)           # ... and the bot does not know yet
    w.br.pump(ts)
    assert w.fills == []
    w.br.pump(ts + HONEST_KNOWN_MS[-1] + 1)
    assert [f["order_id"] for f in w.fills] == [oid] and w.fills[0]["ts"] == ts and not w.br.is_resting(oid)


def test_a_cancel_that_came_too_late_says_so_and_brings_the_fill_with_it():
    w = World(seed=6)
    oid = w.place(0.50)
    w.br.on_public_trade("UP", OTHER, "SELL", 0.49, 5, w.now + 1)
    assert w.fills == []
    late = run(w.br.cancel([oid], w.now))
    assert late == {oid} and [f["order_id"] for f in w.fills] == [oid] and w.br.stats["cancel_late"] == 1
    # in time: nothing is late, the order is gone for later trades
    oid2 = w.place(0.50)
    assert run(w.br.cancel([oid2], w.now)) == set()
    w.br.on_public_trade("UP", OTHER, "SELL", 0.49, 5, w.now + 5)
    assert len(w.fills) == 1 and not w.br.is_resting(oid2)
    # a trade DURING the cancel's flight still fills (the plain broker's rule, with the live time instead of 190 ms)
    oid3 = w.place(0.50)
    o3 = w.br.orders[oid3]

    async def hit_in_flight(s, w=w):
        w.br.on_public_trade("UP", OTHER, "SELL", 0.49, 5, w.now + 1)
        w.now += int(round(s * 1000))
    w.br.sleep = hit_in_flight
    assert run(w.br.cancel([oid3], w.now)) == {oid3} and o3.remaining == 0 and len(w.fills) == 2


def test_a_taker_who_clears_our_level_takes_our_bid_although_we_are_last_in_the_queue():
    w = World(seed=8)
    w.levels[("UP", 0.50)] = 400.0
    oid = w.place(0.50, queue=400.0)
    o = w.br.orders[oid]
    ts = w.now + 10
    w.br.on_public_trade("UP", OTHER, "SELL", 0.50, 60, ts)                      # a print AT our price: 60 of the 400 ahead
    assert o.remaining == 5 and o.q_ahead == 340 and o.touched == ts
    w.levels[("UP", 0.50)] = 340.0
    w.br.pump(ts + 400)                                                          # the level still stands: not ours
    assert o.remaining == 5 and o.touched is None and w.br.stats["cleared"] == 0
    ts2 = ts + 1000
    w.br.on_public_trade("UP", OTHER, "SELL", 0.50, 40, ts2)                     # the makers ahead pulled, the taker took the rest
    w.levels[("UP", 0.50)] = 0.0
    w.br.pump(ts2 + 100)
    assert o.remaining == 5                                                      # the book is read 300 ms after the print
    w.br.pump(ts2 + 400)
    assert o.remaining == 0 and w.br.stats["cleared"] == 1
    w.br.pump(ts2 + 400 + HONEST_KNOWN_MS[-1])
    assert [(f["order_id"], f["size"], f["ts"]) for f in w.fills] == [(oid, 5, ts2)]
    # the plain broker: the same two prints leave the bid untouched for ever (the queue of 400 never shortens)
    got = []
    b = PaperBroker(0, 0, on_fill=got.append, queue=True)
    run(b.place("UP", "k", "U", 0.50, 5, 0, queue_ahead=400.0))
    b.on_public_trade("UP", OTHER, "SELL", 0.50, 60, 10)
    b.on_public_trade("UP", OTHER, "SELL", 0.50, 40, 1010)
    assert got == []


def test_the_queue_ahead_shortens_when_the_makers_ahead_cancel():
    w = World(seed=9)
    w.levels[("UP", 0.50)] = 400.0
    oid = w.place(0.50, queue=400.0)
    o = w.br.orders[oid]
    w.levels[("UP", 0.50)] = 30.0                                                # 370 of the 400 ahead of us were cancelled
    w.br.pump(w.now + 1)
    assert o.q_ahead == 30
    w.levels[("UP", 0.50)] = 500.0                                               # new orders join BEHIND us
    w.br.pump(w.now + 2)
    assert o.q_ahead == 30
    w.br.on_public_trade("UP", OTHER, "SELL", 0.50, 33, w.now + 3)               # 30 ahead, then 3 of ours
    assert o.remaining == 2 and w.br.is_resting(oid)


def test_a_post_only_bid_that_meets_the_ask_is_refused_and_the_token_pauses():
    w = World(seed=10)
    w.asks["UP"] = 0.50
    assert w.place(0.50) is None and w.br.stats["crossed"] == 1 and not w.br.orders
    assert w.place(0.49) is None                                                 # 300 ms pause of the token
    w.now += 301
    w.asks["UP"] = 0.52
    oid = w.place(0.50)
    assert oid and w.br.is_resting(oid)


def test_the_honest_units_are_v2_and_v3_with_the_honest_broker_and_nothing_else():
    for plain, honest, name in ((V2, V2H, "v2h"), (V3, V3H, "v3h")):
        cp, mp = load_maker_config(plain)
        ch, mh = load_maker_config(honest)
        assert ch.execution.mode == "paper" and ch.execution.paper_honest and not cp.execution.paper_honest
        assert ch.lock == cp.lock and mh == mp                                   # every [lock] and [maker] number
        rp, rh = dc.asdict(cp.risk), dc.asdict(ch.risk)                          # reports/115: a paper test has no daily stop (the plain
        assert {k for k in rp if rp[k] != rh[k]} == {"state_file", "daily_loss_limit"}   # twin keeps its own)
        assert ch.risk.daily_loss_limit >= 1e4
        ep, eh = dc.asdict(cp.execution), dc.asdict(ch.execution)
        assert {k for k in ep if ep[k] != eh[k]} == {"paper_honest"}
        assert ch.journal_dir == f"data/journal-maker-{name}" and ch.risk.state_file == f"data/state/maker_{name}.json"
    assert load_maker_config(V3H)[1].k_time == 1.5 and load_maker_config(V2H)[1].k_time == 0.0


def test_a_live_maker_config_cannot_ask_for_the_paper_broker():
    with pytest.raises(ValueError):
        load_maker_live_config(LIVE, live_flag=True, overrides={"execution": {"paper_honest": True}})
    cfg, mm, lc = load_maker_live_config(LIVE, live_flag=True)
    assert not cfg.execution.paper_honest


def honest_bot(tmp_path, lead_bp=10.0, rel=120):
    over = {"risk": {"state_file": str(tmp_path / "s.json"), "kill_file": str(tmp_path / "STOP")}, "journal_dir": str(tmp_path / "j")}
    cfg, mm = load_maker_config(V2H, overrides=over)
    j = J()
    bot = FairMaker(cfg, mm, j)
    now = int(time.time() * 1000)
    start = now // 1000 - rel
    w = bot.st.add_window(Window(asset="btc", start=start, slug="s", condition_id="c", token_up="U", token_down="D"))
    px = bot.st.prices["btc"]
    for s in range(start - 70, start):
        px.bn_sec_mid[s] = 100.0
    px.bn_hist.append((now - 5000, 100.0 * math.exp(lead_bp * 1e-4)))
    bot.bsig["btc"].r2.extend([1e-8 * 10] * 360)
    bot.bsig["btc"].last_sec = now // 1000 - 2
    bot.st.books["U"] = Book(bids={0.55: 100.0}, asks={0.90: 50.0})
    bot.st.books["D"] = Book(bids={0.09: 100.0}, asks={0.45: 50.0})
    bot.st.feed_alive["clob"]["btc"] = now
    bot.st.feed_alive["binance"] = now
    return bot, j, w, now


def test_the_maker_runs_on_the_honest_broker_like_on_the_live_one(tmp_path):
    bot, j, w, now = honest_bot(tmp_path)
    br = bot.broker
    assert isinstance(br, HonestPaperBroker) and bot.timed and not bot.live and br.mode == "paper"
    assert j.of("mm_config")[0]["honest"] is True and j.of("mm_config")[0]["mode"] == "paper"
    slept = []

    async def fast(s):
        slept.append(s)
    br.sleep = fast
    assert br.stress("btc-1") >= 0 and br.level("U", 0.55) == 100.0 and br.level("U", 0.31) == 0.0 and br.ask("U") == 0.90
    run(bot.decide_once(now))
    assert len(bot.mm_bids) >= 1 and len(slept) == len(bot.mm_bids)              # every bid waited for the exchange's answer
    (key, side), bid = next(iter(bot.mm_bids.items()))
    oid, tok = bid["oid"], bid["token"]
    assert br.is_resting(oid) and br.orders[oid].q_ahead == bot.st.books[tok].bids.get(bid["price"], 0.0)
    # a trade through our bid: matched now, known to the maker only when the broker delivers it (pump in decide_once)
    ts = br.orders[oid].live_from + 1
    br.on_public_trade(tok, lambda t: w.token_down if t == w.token_up else w.token_up, "SELL", round(bid["price"] - 0.01, 2), 5, ts)
    assert not j.of("mm_fill") and bot.held(w.key) == (0, 0)
    br.pump(ts + HONEST_KNOWN_MS[-1] + 1)
    f = j.of("mm_fill")
    assert len(f) == 1 and f[0]["side"] == side and f[0]["size"] == 5 and sum(bot.held(w.key)) == 5
    # the plain paper maker is not "timed": no urgent guard, no late hold
    over = {"risk": {"state_file": str(tmp_path / "p.json")}, "journal_dir": str(tmp_path / "jp")}
    plain = FairMaker(*load_maker_config(V2, overrides=over), J())
    assert isinstance(plain.broker, PaperBroker) and not isinstance(plain.broker, HonestPaperBroker) and not plain.timed


def test_the_units_are_registered_paper_only_and_start_once():
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    start_once = re.search(r'^START_ONCE="([^"]*)"', inst, re.M).group(1).split()
    paused = re.search(r'^PAUSED="([^"]*)"', inst, re.M).group(1).split()
    retired = re.search(r'^RETIRED="([^"]*)"', inst, re.M).group(1).split()
    auto = open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    for name in ("v2h", "v3h"):
        u = f"pmbot-maker-{name}"
        svc = open(os.path.join(ROOT, "deploy", f"{u}.service")).read()
        assert f"scripts/run_maker.py --config config/maker_{name}.toml" in svc and "--live" not in svc
        assert "CPUWeight=20" in svc and "Nice=10" in svc
        assert u in start_once and f" {u} " in inst and f" {u} " in auto
        # 5 Dec (reports/116-117, owner: "Делай все эти пункты"): v3h (the wide rule, rejected) was paused, v2h ran on;
        # 8 Dec (reports/124, owner: the maker topic is closed): both retired
        assert u in retired and u not in paused
        assert u in ops.BOT_UNITS and not ops.unit_is_live(u)
        assert ops.bot_paths(u) == (f"data/journal-maker-{name}", f"data/state/maker_{name}.json", "paper")
        assert u in notify.BOTS and u in notify.PAPER_MAKERS
        assert u not in notify.TWINS and u not in notify.TWINS.values()
    # the unit v2h is measured against keeps running (3 Dec evening, owner: "сосредотачиваемся ... на рабочих стратегиях": the other
    # plain-broker makers v2f / v5 / v6 are paused, v2 stays as the pair of v2h)
    assert {"pmbot-maker-v2", "pmbot-maker-v2f"} <= set(retired) and not paused          # 8 Dec (reports/124): all retired
