"""lock.zone = "hour" (reports/164, pmbot/bot/hours.py): the hourly "above K" ladders of BTC and ETH priced by history. Offline: synthetic books,
temporary state files (the live order path: test_hours_live.py). Every time is relative to one fixed synthetic hour."""
import asyncio
import json
import math
import os
import time
from pathlib import Path

import pytest

from pmbot import notify, ops
from pmbot.bot import hours as H
from pmbot.bot import lock
from pmbot.bot.above import AbovePaperTaker
from pmbot.bot.state import Book

ROOT = Path(__file__).resolve().parent.parent
END = 1_797_008_400                                     # 2026-12-11 17:00 UTC = noon in New York
assert END % 3600 == 0 and H.HOUR == 3600
START = END - 3600
SIG = 1e-4


class J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        assert "kind" not in kw
        self.ev.append((kind, kw))

    def all(self, kind):
        return [kw for k, kw in self.ev if k == kind]


@pytest.fixture
def clock(monkeypatch):
    now = [float(END - 1200)]                           # 20 min before the end
    monkeypatch.setattr(time, "time", lambda: now[0])
    return now


@pytest.fixture(scope="module")
def table():
    return H.HourTable(ROOT / "config" / "hourly_tables.npz")


def cfg(tmp_path, **over):
    lk = over.pop("lock", {})
    risk = {"state_file": str(tmp_path / "risk.json"), "kill_file": str(tmp_path / "STOP"), **over}
    return lock.load_lock_config(str(ROOT / "config/hour_above.toml"), overrides={"risk": risk, "lock": lk})


def make(tmp_path, clock, **over):
    c, j = cfg(tmp_path, **over), J()
    bot = H.HourBot(c, j, broker=AbovePaperTaker(None, exec_ms=0))
    bot.broker.st = bot.st
    for a in c.lock.assets:
        price(bot, clock, 100.0, a)
    return bot


def price(bot, clock, S, asset="btc"):
    now = int(clock[0] * 1000)
    px = bot.st.prices[asset]
    px.bn_hist.clear()
    px.bn_hist.append((now - 100, S))
    px.bn_last_rx = now
    bot.slow[asset] = (SIG, clock[0])
    bot.st.feed_alive["clob"][asset] = now


def market(bot, K, yes=None, no=None, asset="btc", size=500.0, end=END):
    key = H.above_key(asset, K, end - 3600)
    w = H.HourWindow(asset=asset, start=end - 3600, slug="s", condition_id="c", token_up="y" + key, token_down="n" + key, end=end, tick=0.001, k=K)
    bot.st.add_window(w)
    bot.st.books[w.token_up] = Book(asks={yes: size} if yes else {}, bids={0.01: 5.0})
    bot.st.books[w.token_down] = Book(asks={no: size} if no else {}, bids={0.01: 5.0})
    return w


async def decide(bot, clock):
    await bot.decide_once(int(clock[0] * 1000))
    await asyncio.sleep(0.02)


# ------------------------------------------------------------------------------------------------ markets and the table
def test_slug_follows_new_york_time():
    assert H.hour_slug("btc", END) == "bitcoin-above-on-december-11-2026-12pm-et"
    assert H.hour_slug("eth", END + 3600) == "ethereum-above-on-december-11-2026-1pm-et"
    assert H.hour_slug("btc", END + 12 * 3600) == "bitcoin-above-on-december-12-2026-12am-et"      # midnight belongs to the new date
    assert H.hour_slug("btc", END - 180 * 86400) == "bitcoin-above-on-june-14-2026-1pm-et"         # summer time: one hour later
    assert H.HourBot.ends(END - 1200) == [END] and H.HourBot.ends(END - 600) == [END, END + 3600]
    # hours that start at 8, 9 and 10 in New York are the restless ones: noon's ladder starts at 11
    assert [H.us_hour(END - h * 3600) for h in (0, 1, 2, 3, 4)] == [False, True, True, True, False]


def test_table_is_a_probability_and_symmetric_enough(table):
    for us in (False, True):
        for tau in (30, 120, 300, 1000, 3600, 9000):
            ps = [table.p_yes(100.0, 100.0 * math.exp(z * SIG * math.sqrt(tau)), SIG, tau, us) for z in (-9, -3, -1, 0, 1, 3, 9)]
            assert ps == sorted(ps) and 0 <= ps[0] < 0.02 and 0.98 < ps[-1] <= 1 and 0.46 < ps[3] < 0.54
            assert abs(ps[2] + ps[4] - 1) < 0.03
    # the same distance is less certain in a restless hour, and long tails: 3 sigma is NOT 99.87 %
    far = 100.0 * math.exp(3 * SIG * 60)
    assert table.p_yes(100.0, far, SIG, 3600, False) > table.p_yes(100.0, far, SIG, 3600, True)
    assert table.p_yes(100.0, far, SIG, 3600, False) < 0.995


def test_damaged_table_is_refused(tmp_path):
    import numpy as np
    with np.load(ROOT / "config" / "hourly_tables.npz") as d:
        x, nodes, c = d["x"], d["nodes"], d["cdf"].copy()
    c[0, 0, 600] = 0.0
    np.savez(tmp_path / "bad.npz", x=x, nodes=nodes, cdf=c)
    with pytest.raises(ValueError):
        H.HourTable(tmp_path / "bad.npz")


def test_cap_of():
    assert H.cap_of(0.50, 0.03, 0.2, 0.79) == 0.46          # 0.47 would leave 0.0275 after the fee
    assert H.cap_of(0.99, 0.03, 0.2, 0.79) == 0.79 and H.cap_of(0.22, 0.03, 0.2, 0.79) == 0.0
    for f in (0.3, 0.45, 0.6, 0.77):
        p = H.cap_of(f, 0.03, 0.2, 0.79)
        assert f - p - 0.01 * p * (1 - p) >= 0.03 - 1e-9 and f - (p + 0.01) - 0.01 * (p + .01) * (1 - p - .01) < 0.03


# ------------------------------------------------------------------------------------------------ the rule
def rule(tmp_path, table, S, yes=None, no=None, held=None, left=1200, sigma=SIG, us=False, **over):
    c = cfg(tmp_path, lock=over).lock
    return H.decide_hour(c, table, END, 100.0, us, int((END - left) * 1000), S, sigma, (yes, 50) if yes else None, (no, 50) if no else None, held)


def test_rule_buys_the_cheap_side(tmp_path, table):
    S = 100.0 * math.exp(0.5 * SIG * math.sqrt(1200))
    py = table.p_yes(100.0, S, SIG, 1200, False)
    assert 0.70 < py < 0.79
    sig, ctx, caps = rule(tmp_path, table, S, yes=round(py - 0.05, 2), no=0.60)
    assert sig["side"] == "U" and sig["limit"] == caps["U"] == H.cap_of(py, 0.03, 0.2, 0.79) and ctx["edge"] >= 0.03
    sig, ctx, caps = rule(tmp_path, table, S, yes=round(py, 2), no=0.60)
    assert sig is None and ctx["why"] == "edge" and set(caps) == {"U", "D"}
    sig, ctx, _ = rule(tmp_path, table, S, yes=0.9, no=0.20, fair_edge=0.02)      # "No" is worth ~0.23
    assert sig["side"] == "D" and abs(sig["p"] - (1 - py)) < 1e-6
    sig, ctx, caps = rule(tmp_path, table, S, yes=round(py - 0.05, 2), no=0.20, held="D", fair_edge=0.02)      # never the other side of a held strike
    assert sig["side"] == "D" and set(caps) == {"D"}
    sig, ctx, _ = rule(tmp_path, table, S, no=0.10)                       # an ask under the zone, however cheap
    assert sig is None and ctx["why"] == "price"


def test_rule_needs_its_inputs_and_its_time(tmp_path, table):
    for kw, why in ((dict(S=None, yes=0.3), "no_binance"), (dict(S=100.0, yes=0.3, sigma=None), "no_sigma"), (dict(S=100.0, yes=0.3, left=3650), "time"),
                    (dict(S=100.0, yes=0.3, left=110), "time"), (dict(S=100.0), "no_ask")):
        sig, ctx, _ = rule(tmp_path, table, **kw)
        assert sig is None and ctx["why"] == why
    assert rule(tmp_path, table, 100.0, yes=0.3)[0] and rule(tmp_path, table, 100.0, yes=0.3, left=3590)[0]


# ------------------------------------------------------------------------------------------------ the bot
def test_sigma_is_the_one_of_the_table(tmp_path, clock, monkeypatch):
    """reports/164_tools/build_hour_table.py: max(60 s returns of 6 h, 0.87 x those of the last hour), not the 1 s sigma of the other lock bots."""
    calm, wild = [100.0], [100.0]
    for i in range(360):
        calm.append(calm[-1] * math.exp(0.0006 * (-1) ** i))
        wild.append(wild[-1] * math.exp((0.0006 if i < 300 else 0.003) * (-1) ** i))
    bot = make(tmp_path, clock)

    async def go(closes):
        monkeypatch.setattr(H, "fetch_minute_closes", lambda a, n: closes if n == 361 else 1 / 0)
        bot.slow.clear()
        t = asyncio.create_task(bot.slow_sigma_loop())
        for _ in range(200):
            await asyncio.sleep(0.005)
            if len(bot.slow) == 2:
                break
        t.cancel()
        return bot.sigma("btc", clock[0])
    assert asyncio.run(go(calm)) == pytest.approx(0.0006 / math.sqrt(60))
    assert asyncio.run(go(wild)) == pytest.approx(0.87 * 0.003 / math.sqrt(60))
    assert bot.sigma("btc", clock[0] + 700) is None


def test_buys_tops_up_and_never_the_other_side(tmp_path, clock):
    async def go():
        bot = make(tmp_path, clock)
        w = market(bot, 100.0, yes=0.40, no=0.40, size=6.0)
        await decide(bot, clock)
        es = bot.entries[w.key]
        assert len(es) == 1 and es[0]["shares"] == 6 and es[0]["price"] == pytest.approx(0.40)
        side = es[0]["side"]
        tok, other = (w.token_up, w.token_down) if side == "U" else (w.token_down, w.token_up)
        e = bot.j.all("lock_entry")[0]
        assert e["bid"] == 0.01 and e["fair"] - e["ask"] > 0.03
        # 4 of the 10 shares are left: under the exchange's minimum of 5, so nothing more is bought here
        clock[0] += 60
        price(bot, clock, 100.0)
        bot.st.books[tok] = Book(asks={0.41: 100.0}, bids={0.3: 5.0})
        await decide(bot, clock)
        assert len(bot.entries[w.key]) == 1
        # a second strike: 5 shares first, the rest after fair_gap_s, both on one side
        w2 = market(bot, 100.02, yes=0.9, no=0.40, size=5.0)
        await decide(bot, clock)
        assert [x["shares"] for x in bot.entries[w2.key]] == [5]
        clock[0] += 5
        price(bot, clock, 100.0)
        bot.st.books[w2.token_down] = Book(asks={0.41: 100.0}, bids={0.3: 5.0})
        await decide(bot, clock)
        assert len(bot.entries[w2.key]) == 1                                # fair_gap_s = 10
        clock[0] += 6
        price(bot, clock, 100.0)
        bot.st.books[w2.token_up] = Book(asks={0.21: 100.0}, bids={0.1: 5.0})    # much cheaper, but the other side
        await decide(bot, clock)
        assert [(x["side"], x["shares"]) for x in bot.entries[w2.key]] == [("D", 5), ("D", 5)]
        clock[0] += 60
        price(bot, clock, 100.0)
        await decide(bot, clock)
        assert len(bot.entries[w2.key]) == 2
    asyncio.run(go())


def test_budget_and_best_margin_first(tmp_path, clock):
    async def go():
        bot = make(tmp_path, clock, max_open_usd=8.0)
        a = market(bot, 100.0, yes=0.42)
        b = market(bot, 100.0, yes=0.36, asset="eth")
        await decide(bot, clock)
        assert b.key in bot.entries and a.key not in bot.entries             # the larger margin took the $8
        assert bot.j.all("lock_state")[-1]["why"] == "risk:max_open"
        assert not bot.busy and not bot.pending
    asyncio.run(go())


def test_stale_inputs_mean_no_order(tmp_path, clock):
    async def go():
        bot = make(tmp_path, clock)
        market(bot, 100.0, yes=0.30)
        bot.st.prices["btc"].bn_last_rx -= 5000
        await decide(bot, clock)
        assert not bot.entries and bot.j.all("lock_state")[-1]["why"] == "bn_stale"
        price(bot, clock, 100.0)
        bot.slow["btc"] = (SIG, clock[0] - 700)                              # the sigma is 11 min old
        await decide(bot, clock)
        assert not bot.entries and bot.j.all("lock_state")[-1]["why"] == "no_sigma"
        price(bot, clock, 100.0)
        (tmp_path / "STOP").write_text("x")
        bot._stop_seen = None
        await decide(bot, clock)
        assert not bot.entries
    asyncio.run(go())


def test_a_cheap_ask_wakes_the_loop(tmp_path, clock):
    async def go():
        bot = make(tmp_path, clock)
        w = market(bot, 100.0, yes=0.60, no=0.60)
        await decide(bot, clock)
        cap = bot._caps[w.token_up]
        assert 0.4 < cap < 0.5 and not bot._wake.is_set()
        bot._on_book(w.token_up, cap + 0.01)
        assert not bot._wake.is_set()
        bot._on_book(w.token_up, cap)
        assert bot._wake.is_set() and bot._wake_cause == "book"
        clock[0] = END - 60                                                  # out of the zone: no caps, nothing wakes
        await decide(bot, clock)
        assert w.token_up not in bot._caps
    asyncio.run(go())


def test_mark_and_settlement(tmp_path, clock, monkeypatch):
    async def go():
        bot = make(tmp_path, clock)
        w = market(bot, 100.0, yes=0.40)
        await decide(bot, clock)
        assert bot.entries[w.key][0]["side"] == "U"
        real = asyncio.sleep

        async def fast(s):
            clock[0] += s
            price(bot, clock, 100.0)
            await real(0)
        monkeypatch.setattr(H.asyncio, "sleep", fast)
        bot.st.books[w.token_up] = Book(asks={0.55: 5.0}, bids={0.47: 5.0})
        await bot._mark(w, "U", 0.40, 10)
        monkeypatch.setattr(H.asyncio, "sleep", real)
        ms = bot.j.all("hour_mark")
        assert [m["off"] for m in ms] == [10, 60, 300, 900] and ms[0]["bid"] == 0.47 and ms[0]["ask"] == 0.55 and 0.4 < ms[0]["fair"] < 0.6
        # Yes iff the close is ABOVE K: a close exactly on K is No
        bot._provisional_close(w.key, 100.0)
        assert bot.risk["provisional"][w.key] < 0
        bot._settle_markets([w.key], [{"k": 100.0, "winner": "Yes"}])        # the exchange has the last word
        assert w.key not in bot.entries and bot.j.all("settle")[0]["winner"] == "Up" and bot.day_pnl() > 0
    asyncio.run(go())


def test_the_later_price_leaves_our_own_paper_purchase_out(tmp_path, clock):
    """Paper buys nothing from the real book: the ask it "bought" still stands there and would pull the middle of the book down."""
    async def go():
        bot = make(tmp_path, clock)
        w = market(bot, 100.0, yes=0.40, size=8.0)
        bot.st.books[w.token_up].asks[0.52] = 30.0
        await decide(bot, clock)
        assert bot.entries[w.key][0]["shares"] == 8.0 and min(bot.st.books[w.token_up].asks) == 0.40 and bot._others_ask(w.token_up) == 0.52
        bot.st.books[w.token_up].asks[0.40] = 20.0                               # a new offer at the same price: not ours
        assert bot._others_ask(w.token_up) == 0.40
        bot.st.books[w.token_up].asks.clear()
        assert bot._others_ask(w.token_up) is None
    asyncio.run(go())


def test_discovery_and_window_life(tmp_path, clock, monkeypatch):
    async def go():
        bot = make(tmp_path, clock)
        ev = {"markets": [{"groupItemTitle": "100", "slug": "m", "conditionId": "0xc", "question": "Bitcoin above 100 on December 11, 12PM ET?",
                           "clobTokenIds": '["1","2"]', "outcomes": '["Yes","No"]', "outcomePrices": '["0.5","0.5"]', "acceptingOrders": True, "closed": False,
                           "endDate": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(END)), "orderPriceMinTickSize": 0.001, "orderMinSize": 5,
                           "feeSchedule": {"rate": 0.01}}]}
        asked = []
        monkeypatch.setattr(H, "fetch_event", lambda slug: asked.append(slug) or ev)
        assert await bot._discover_event("btc", H.hour_slug("btc", END), clock[0])
        key = H.above_key("btc", 100.0, START)
        assert list(bot.meta) == [key]
        bot._sync_windows(clock[0])
        assert bot.st.windows[key].token_up == "1" and bot.st.windows[key].end == END and bot.st.windows[key].k == 100.0
        bot._sync_windows(END + 6)
        assert key not in bot.st.windows and key in bot.meta
        bot._sync_windows(END + 700)
        assert not bot.meta
        # a dearer fee or an end off the full hour is not our market
        for bad in ({"fee_rate": 0.05, "end": END}, {"fee_rate": 0.01, "end": END + 60}, {"fee_rate": 0.01, "end": None}):
            assert not bot._tradable(bad)
    asyncio.run(go())


# ------------------------------------------------------------------------------------------------ config and registration
def test_paper_config_cannot_go_live_as_it_is_and_is_checked(tmp_path):
    c = cfg(tmp_path)
    assert c.execution.mode == "paper" and c.lock.zone == "hour" and c.risk.max_open_usd == 40 and c.lock.shares == 10
    for sec, bad in (("execution", {"mode": "live"}), ("lock", {"assets": ["btc", "sol"]}), ("lock", {"duration": 86400}), ("lock", {"rel_lo": -4000}),
                     ("lock", {"rel_hi": 250}), ("lock", {"fair_edge": 0.0}), ("lock", {"shares": 4}), ("lock", {"stop_price": 0.8}),
                     ("lock", {"fair_gap_s": 0}), ("lock", {"slow_sigma_h": 24}), ("lock", {"day_table": ""})):
        with pytest.raises((ValueError, KeyError)):
            lock.load_lock_config(str(ROOT / "config/hour_above.toml"), overrides={sec: bad})


def test_unit_is_registered():
    assert "pmbot-hour-above" in ops.BOT_UNITS and "pmbot-hour-above" in notify.BOTS
    inst, upd = (ROOT / "deploy" / "install_units.sh").read_text(), (ROOT / "deploy" / "autoupdate.sh").read_text()
    assert "pmbot-hour-above" in inst and "pmbot-hour-above" in upd
    unit = (ROOT / "deploy" / "pmbot-hour-above.service").read_text()
    assert "config/hour_above.toml" in unit and "--live" not in unit


def test_exam_lines_of_the_hourly_report(tmp_path, capsys):
    """runs/pmbot-hour-above.txt (scripts/report_journal.py): the exam of reports/164 section 6 over all runs, not only the newest."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("rj", os.path.join(ROOT, "scripts", "report_journal.py"))
    rj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rj)
    runs = {"20261224-100000": [
        {"t": 1, "type": "lock_entry", "key": f"btc@100-{START}", "side": "U", "price": 0.40, "shares": 10.0, "ask": 0.40, "bid": 0.38},
        {"t": 2, "type": "lock_miss", "key": f"btc@101-{START}", "side": "U"},
        {"t": 3, "type": "hour_mark", "key": f"btc@100-{START}", "side": "U", "off": 60, "price": 0.40, "shares": 10.0, "bid": 0.42, "ask": 0.44},
        {"t": 4, "type": "settle", "key": f"btc@100-{START}", "pnl": 5.9, "up": 10, "down": 0, "cost": 4.0, "rebate": 0.0}],
        "20261224-120000": [
        {"t": 10, "type": "start", "mode": "paper"}, {"t": 11, "type": "hour_event", "slug": "x"},
        {"t": 12, "type": "lock_entry", "key": f"eth@50-{START + 3600}", "side": "D", "price": 0.60, "shares": 10.0, "ask": 0.60, "bid": 0.50},
        {"t": 13, "type": "hour_mark", "key": f"eth@50-{START + 3600}", "side": "D", "off": 60, "price": 0.60, "shares": 10.0, "bid": 0.50, "ask": 0.55, "ask_net": 0.60},
        {"t": 13.5, "type": "hour_mark", "key": f"eth@50-{START + 3600}", "side": "D", "off": 300, "price": 0.60, "shares": 10.0, "bid": 0.5, "ask": 0.6, "ask_net": None},
        {"t": 14, "type": "settle", "key": f"eth@50-{START + 3600}", "pnl": -6.1, "up": 0, "down": 10, "cost": 6.0, "rebate": 0.0}]}
    for name, rows in runs.items():
        (tmp_path / name).mkdir()
        # as pmbot/bot/journal.py writes them, and a last line cut short by a killed process
        (tmp_path / name / "events.jsonl").write_text("\n".join(json.dumps(r, separators=(",", ":")) for r in rows) + '\n{"type":"hour_mark","key":"b')
    rows = runs["20261224-120000"]
    rj.hour_report(str(tmp_path / "20261224-120000"), rows)
    out = capsys.readouterr().out
    assert "заявок 3, исполнено 2 (67 %)" in out and "с итогом    2: акций     20,    -0.20$, на акцию  -1.0 c" in out
    assert "все          60 с -1.0 / -4.0 (2)" in out                                     # +3 and -5 to the middle, +2 and -10 to the bid
    assert "книга до 3 c 60 с +3.0 / +2.0 (1)" in out and "300 с" not in out            # nobody else sold then: no price
    rj.hour_report(str(tmp_path / "20261224-120000"), [{"type": "start"}])                # not an hourly bot: nothing
    assert capsys.readouterr().out == ""
