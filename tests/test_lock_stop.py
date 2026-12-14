"""lock.stop_price (reports/114 section 8, PAPER): the early 15m sniper sells a held position when the market turns against it
(the best ask of our side <= stop_price), FAK against the bids down to that ask - stop_slip; the unit pmbot-lock-15-early-stop is
the paper twin of the live early rule plus this sale."""
import asyncio
import math
import os
import re
import time
from dataclasses import replace

import pytest

from pmbot.bot.lock import STOP_LAST_S, LockBot, PaperTaker, load_lock_config
from pmbot.bot.state import Book, State, Window
from pmbot.fees import fee_per_share

ROOT = os.path.join(os.path.dirname(__file__), "..")
TWIN = os.path.join(ROOT, "config", "lock15_early.toml")
STOP = os.path.join(ROOT, "config", "lock15_early_stop.toml")
LIVE = os.path.join(ROOT, "config", "lock15_early_live.toml")


class _J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))

    def of(self, kind):
        return [kw for k, kw in self.ev if k == kind]


def test_stop_unit_is_the_twin_of_the_live_early_rule_plus_the_sale():
    from pmbot import notify, ops
    stop, twin, live = load_lock_config(STOP), load_lock_config(TWIN), load_lock_config(LIVE)
    assert stop.execution.mode == "paper" and (stop.lock.stop_price, stop.lock.stop_slip) == (0.80, 0.15)
    # every other number of the rule equal to the paper twin and the live bot, so the two paper units enter the same windows and
    # their difference is what the sale is worth
    assert stop.lock == replace(twin.lock, stop_price=0.80, stop_slip=0.15) == replace(live.lock, stop_price=0.80, stop_slip=0.15,
                                                                                asset_shares=twin.lock.asset_shares)   # live: 5 a coin (reports/138)
    assert not twin.lock.stop_price and not live.lock.stop_price            # the twin and the live bot hold every entry
    assert replace(stop.risk, state_file="") == replace(twin.risk, state_file="")
    assert stop.execution == twin.execution
    assert stop.journal_dir not in (twin.journal_dir, live.journal_dir)
    assert stop.risk.state_file not in ("", twin.risk.state_file, live.risk.state_file)
    text = open(os.path.join(ROOT, "deploy", "pmbot-lock-15-early-stop.service")).read()
    assert "--config config/lock15_early_stop.toml" in text and "--live" not in text and "CPUWeight=20" in text
    assert "pmbot-lock-15-early-stop" in ops.BOT_UNITS and "pmbot-lock-15-early-stop" in notify.BOTS
    assert "pmbot-lock-15-early-stop" not in notify.TWINS        # an experiment next to the twin, not the twin of a live unit
    for f in ("autoupdate.sh", "install_units.sh"):
        assert " pmbot-lock-15-early-stop " in open(os.path.join(ROOT, "deploy", f)).read(), f
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    assert "pmbot-lock-15-early-stop" in re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()


@pytest.mark.parametrize("over", [
    {"execution": {"mode": "live"}, "risk": {"resume_next_day": False}},     # paper only: the live taker has no sale code
    {"lock": {"stop_price": 0.95}},                                          # must be well below the entry prices (0.985-0.99)
    {"lock": {"stop_price": 0.2}},
    {"lock": {"stop_slip": 0.0}},
    {"lock": {"stop_slip": 0.6}},
])
def test_stop_price_validation(over):
    with pytest.raises(ValueError):
        load_lock_config(STOP, overrides=over)


def test_stop_price_needs_the_early_zone():
    with pytest.raises(ValueError):                                          # the closing-minute rules have their insurance instead
        load_lock_config(os.path.join(ROOT, "config", "lock15_tier.toml"), overrides={"lock": {"stop_price": 0.8}})


def test_paper_sale_hits_the_bids_from_the_top_down_to_the_floor_and_never_twice():
    st = State(["btc"])
    st.books["tu"] = Book(bids={0.79: 10.0, 0.75: 15.0, 0.60: 100.0}, asks={0.80: 50.0})
    pt = PaperTaker(st, exec_ms=0)
    px, got, fee = asyncio.run(pt.sell("tu", "btc-1", "U", 0.65, 30.0))
    assert got == pytest.approx(25.0) and px == pytest.approx((10 * 0.79 + 15 * 0.75) / 25)      # 0.60 is under the floor
    assert fee == pytest.approx(10 * fee_per_share(0.79) + 15 * fee_per_share(0.75))
    # the public book still shows those bids (nobody really traded): a second sale must not take them again
    assert asyncio.run(pt.sell("tu", "btc-1", "U", 0.65, 5.0))[1] == 0.0
    st.books["tu"].bids[0.75] = 20.0                                           # 5 new shares bid at 0.75
    px3, got3, _ = asyncio.run(pt.sell("tu", "btc-1", "U", 0.65, 5.0))
    assert got3 == pytest.approx(5.0) and px3 == pytest.approx(0.75)
    assert asyncio.run(pt.sell("nobook", "btc-1", "U", 0.65, 5.0)) == (0.0, 0.0, 0.0)


BUY_FEE = round(30 * fee_per_share(0.99), 6)


def _held(tmp_path, left_s=100.0, cfg_path=STOP, bids=None, ask=0.80):
    """A 15m bot holding 30 Up at 0.99 in a window that ends `left_s` seconds from now; the Up book has the given bids and ask."""
    cfg = load_lock_config(cfg_path, overrides={"risk": {"state_file": str(tmp_path / "s.json"), "kill_file": ""}})
    j = _J()
    st = State(cfg.lock.assets)
    bot = LockBot(cfg, j, broker=PaperTaker(st, exec_ms=0))
    bot.st = st
    now = time.time()
    end = int(now + left_s)
    w = Window(asset="btc", start=end - 900, slug="s", condition_id="c", token_up="tu", token_down="td", end=end)
    st.add_window(w)
    st.books["tu"].bids = dict(bids if bids is not None else {0.79: 20.0, 0.70: 100.0})
    st.books["tu"].asks = {ask: 40.0}
    st.books["td"].asks = {round(1 - max(st.books["tu"].bids or {0.01: 0}), 2): 20.0}
    st.feed_alive["clob"]["btc"] = int(now * 1000)
    bot.entries[w.key] = [{"side": "U", "shares": 30.0, "price": 0.99, "cost": 29.7, "fee": BUY_FEE, "t": now - 60, "limit": 0.99,
                           "p": 0.9999}]
    return bot, j, w, int(now * 1000)


def _pass(bot, now):
    async def go():
        await bot.decide_once(now)
        await asyncio.sleep(0.01)            # the sale task (exec_ms 0) finishes
    asyncio.run(go())


def test_reversal_sells_the_position_and_the_settle_compares_it_with_holding(tmp_path):
    bot, j, w, now = _held(tmp_path)
    _pass(bot, now)
    es = bot.entries[w.key]
    assert len(es) == 2 and es[1]["sale"] and es[1]["side"] == "U"
    proceeds = 20 * 0.79 + 10 * 0.70                                          # floor 0.80 - 0.15 = 0.65: both levels
    sale_fee = 20 * fee_per_share(0.79) + 10 * fee_per_share(0.70)
    assert es[1]["shares"] == -30.0 and es[1]["cost"] == pytest.approx(-proceeds) and es[1]["fee"] == pytest.approx(sale_fee, abs=1e-6)
    (s,) = j.of("lock_stop")
    assert s["key"] == w.key and s["shares"] == 30.0 and s["left"] == 0.0 and s["price"] == pytest.approx(proceeds / 30, abs=1e-4)
    assert (s["ask"], s["bid"], s["floor"]) == (0.80, 0.79, 0.65) and s["first"]["ask"] == 0.80 and 95 <= s["left_s"] <= 100
    # the window keeps its slot until its outcome (as the twin's does): the same windows are entered by both units
    assert bot.open_windows() == 1 and bot.open_cost() == pytest.approx(29.7 + BUY_FEE - proceeds + sale_fee, abs=1e-6)
    _pass(bot, now + 5000)                                                    # sold out: nothing more to sell
    assert len(bot.entries[w.key]) == 2 and len(j.of("lock_stop")) == 1
    net = proceeds - sale_fee - 29.7 - BUY_FEE                                # ~ -7.25: the same whichever side wins
    bot._settle(w.key, "Down")
    (st,) = j.of("settle")
    assert st["pnl"] == pytest.approx(net, abs=1e-4) and st["up"] == 0.0 and st["payoff"] == 0.0
    (r,) = j.of("lock_stop_result")
    assert r["won"] is False and r["sold"] == 30.0 and r["bought"] == 30.0 and r["price"] == pytest.approx(proceeds / 30, abs=1e-4)
    assert r["hold_pnl"] == pytest.approx(-29.7 - BUY_FEE, abs=1e-4) and r["saved"] == pytest.approx(net + 29.7 + BUY_FEE, abs=1e-4)
    # the same sale when the side came back and won: the sale cost the window
    bot2, j2, w2, now2 = _held(tmp_path / "b")
    _pass(bot2, now2)
    bot2._settle(w2.key, "Up")
    (r2,) = j2.of("lock_stop_result")
    assert r2["won"] is True and r2["hold_pnl"] == pytest.approx(30 - 29.7 - BUY_FEE, abs=1e-4) and r2["saved"] < -7


def test_provisional_result_counts_the_sale(tmp_path):
    bot, j, w, now = _held(tmp_path)
    _pass(bot, now)
    Tc = bot.anchor(w.start)
    bot.strikes[w.key] = 100.0
    for s in range(Tc + 238, Tc + 298):
        bot.st.prices["btc"].cl_by_sec[s] = 99.9                              # Down wins by the closing prints
    bot._provisional(w.key)
    es = bot.entries[w.key]
    assert bot.risk["provisional"][w.key] == pytest.approx(-sum(e["cost"] + e["fee"] for e in es), abs=1e-4)


@pytest.mark.parametrize("case", ["ask_above", "bids_pulled", "last_seconds", "stale_book", "no_bids"])
def test_no_sale(tmp_path, case):
    kw = {"ask_above": dict(ask=0.85), "bids_pulled": dict(bids={0.50: 100.0}, ask=0.99), "last_seconds": dict(left_s=STOP_LAST_S - 1),
          "stale_book": {}, "no_bids": dict(bids={})}[case]
    bot, j, w, now = _held(tmp_path, **kw)
    if case == "stale_book":
        bot.st.feed_alive["clob"]["btc"] = now - bot.cfg.lock.book_max_age_ms - 1
    _pass(bot, now)
    assert len(bot.entries[w.key]) == 1 and not j.of("lock_stop")
    if case == "no_bids":                                                     # tried, nothing to sell into: retried a second later
        assert len(j.of("lock_stop_miss")) == 1 and bot.stop_next[w.key] > now
        _pass(bot, now + 100)
        assert len(j.of("lock_stop_miss")) == 1
    else:
        assert not j.of("lock_stop_miss")


def test_partial_sale_sells_the_rest_a_second_later_without_taking_the_same_bids(tmp_path):
    bot, j, w, now = _held(tmp_path, bids={0.79: 10.0, 0.50: 100.0})        # 0.50 is under the floor 0.65
    _pass(bot, now)
    assert j.of("lock_stop")[0]["shares"] == 10.0 and j.of("lock_stop")[0]["left"] == 20.0
    _pass(bot, now + 200)                                                     # retry_ms not over yet
    assert len(j.of("lock_stop")) == 1
    _pass(bot, now + 2000)                                                    # the same 10 shares are still shown: not sold again
    assert len(j.of("lock_stop")) == 1 and len(j.of("lock_stop_miss")) == 1
    bot.st.books["tu"].bids[0.79] = 30.0                                      # 20 new shares bid at 0.79
    bot.st.feed_alive["clob"]["btc"] = now + 4000
    _pass(bot, now + 4000)
    assert [s["shares"] for s in j.of("lock_stop")] == [10.0, 20.0] and j.of("lock_stop")[1]["left"] == 0.0
    assert sum(e["shares"] for e in bot.entries[w.key]) == pytest.approx(0.0)


def test_the_twin_holds_where_the_stop_unit_sells(tmp_path):
    bot, j, w, now = _held(tmp_path, cfg_path=TWIN)
    _pass(bot, now)
    assert len(bot.entries[w.key]) == 1 and not j.of("lock_stop") and not bot.stop_next


def _signal_bot(tmp_path, cfg_path):
    """An early 15m bot at window second 100 of its anchor (200 s before the end) with a 60 bp lead (z ~4.8 at sigma 1 bp / s):
    the rule buys Up at 0.993 (BTC buys only at 0.991-0.995, reports/127)."""
    cfg = load_lock_config(cfg_path, overrides={"risk": {"state_file": str(tmp_path / "s.json"), "kill_file": ""}})
    j = _J()
    st = State(cfg.lock.assets)
    bot = LockBot(cfg, j, broker=PaperTaker(st, exec_ms=0))
    bot.st = st
    now_s = int(time.time())
    start = now_s - 700                                                       # anchor end - 300 = start + 600: rel 100
    w = Window(asset="btc", start=start, slug="s", condition_id="c", token_up="tu", token_down="td", end=start + 900)
    st.add_window(w)
    K = 100.0
    bot.strikes[w.key] = K
    v = K * math.exp(60e-4)
    px = st.prices["btc"]
    px.cl_by_sec[now_s - 1] = v
    px.cl_last = (v, (now_s - 1) * 1000, now_s * 1000 - 300)
    for k in range(40):
        px.bn_hist.append((now_s * 1000 - 4000 + k * 100, 75000.0))
    st.feed_alive["binance"] = now_s * 1000
    h = bot.hsig["btc"]
    h.last_sec, h.last_v = now_s - 1, v
    h.buckets = {(now_s - 1) // 60: [3600 * 1e-8, 3600]}                    # sigma 1 bp / s over the last hour
    st.books["tu"].asks = {0.993: 300.0}
    st.books["tu"].bids = {0.98: 300.0}
    st.books["td"].asks = {0.02: 300.0}
    st.feed_alive["clob"]["btc"] = now_s * 1000
    return bot, j, w, now_s * 1000


def test_stop_unit_enters_like_the_twin_and_only_then_sells(tmp_path):
    out = {}
    for name, path in (("twin", TWIN), ("stop", STOP)):
        bot, j, w, now = _signal_bot(tmp_path / name, path)
        _pass(bot, now)
        _pass(bot, now + 50)
        es = bot.entries.get(w.key)
        assert es and len(es) == 1 and es[0]["side"] == "U" and es[0]["price"] == 0.993 and es[0]["shares"] == 30
        bot.st.books["tu"].asks = {0.78: 50.0}                               # the market turns: Up offered at 0.78, bid 0.77
        bot.st.books["tu"].bids = {0.77: 50.0}
        _pass(bot, now + 100)
        out[name] = (bot.entries[w.key], j)
    assert len(out["twin"][0]) == 1 and not out["twin"][1].of("lock_stop")
    assert len(out["stop"][0]) == 2 and out["stop"][1].of("lock_stop")[0]["shares"] == 30.0
    assert out["stop"][0][1]["price"] == 0.77


def test_run_report_shows_the_sales_against_holding(tmp_path):
    """The hourly server report (runs/<unit>.txt = scripts/report_journal.py) prints the sales and what they did against holding."""
    import contextlib
    import importlib.util
    import io
    spec = importlib.util.spec_from_file_location("rj", os.path.join(ROOT, "scripts", "report_journal.py"))
    rj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rj)
    ev = []
    for name, winner in (("a", "Down"), ("b", "Up")):
        bot, j, w, now = _held(tmp_path / name)
        _pass(bot, now)
        bot._settle(w.key, winner)
        ev += [{"type": k, **kw} for k, kw in j.ev]
    ev.append({"type": "lock_stop_miss", "key": "eth-1", "ask": 0.8})
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rj.stop_report(ev)
    text = out.getvalue()
    assert "sales 2, tries that found no bid >= the floor 1" in text
    assert "sold 60 shares at 0.760" in text and "the side won after all 1" in text and "it lost 1" in text
    saved = sum(e["saved"] for e in ev if e["type"] == "lock_stop_result")
    assert f"net against holding ${saved:+.2f}" in text
    with contextlib.redirect_stdout(io.StringIO()) as quiet:
        rj.stop_report([{"type": "lock_entry", "key": "btc-1"}])
    assert quiet.getvalue() == ""
