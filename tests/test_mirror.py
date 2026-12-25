"""Real money behind a paper bot (pmbot/bot/mirror.py, reports/175): a fake exchange, a fake clock, no network."""
import asyncio
import json
import os
import types

import pytest

from pmbot import buys, notify
from pmbot.bot import mirror as M
from pmbot.bot.live import OrderNotSent

ROOT = os.path.join(os.path.dirname(__file__), "..")
CFG = os.path.join(ROOT, "config", "dips_live.toml")
T0 = 1_800_000_000.0
run = asyncio.run
TOK = "7" * 60


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


class J:
    def __init__(self):
        self.rows = []

    def log(self, kind, **kw):
        self.rows.append({"type": kind, **kw})

    def of(self, kind):
        return [r for r in self.rows if r["type"] == kind]


class Broker:
    """answers: a list of what the next orders bring: a dict, None (then `reject`), or an exception"""
    def __init__(self, answers=(), usd=300.0):
        self.answers, self.usd, self.last_reject, self.sent, self.trades, self.ok, self.have, self.peek = list(answers), usd, "", [], [], {"BUY": True, "SELL": True}, 0.0, None

    async def free_usd(self):
        return self.usd

    async def approved(self, tok, nr):
        return dict(self.ok)

    async def balance_of(self, tok):
        return self.have, True

    async def traded(self, tok, cid, side, since):
        if isinstance(self.trades, Exception):
            raise self.trades
        t = [(n, p) for s, n, p, at in self.trades if s == side and at >= since]
        return sum(n for n, _ in t), sum(n * p for n, p in t)

    async def _answer(self, before_post, row):
        await asyncio.sleep(0)
        why = before_post()
        if why:
            raise OrderNotSent(why)
        if self.peek:
            self.peek()
        self.sent.append(row)
        a = self.answers.pop(0) if self.answers else None
        self.last_reject = ""
        if isinstance(a, Exception):
            raise a
        if isinstance(a, str) or a is None:
            self.last_reject = a or "fak_not_filled"
            return None
        return a

    async def place_fak(self, token, key, side, limit, usd, max_spend=None, *, before_post=None):
        return await self._answer(before_post, ("BUY", token, limit, usd, max_spend))

    async def place_fak_sell(self, token, key, side, floor, shares, *, before_post=None):
        return await self._answer(before_post, ("SELL", token, floor, shares))


def fill(price, usd=None, n=None):
    return {"price": price, "size": n or usd / price}


def make(tmp_path, broker=None, clock=None, **kw):
    cfg = M.load_config(CFG, live_flag=True)
    for k, v in kw.items():
        setattr(cfg.mirror, k, v)
    cfg.mirror.dir, cfg.state_file, cfg.kill_file = str(tmp_path), str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP")
    m = M.Mirror(cfg, J(), broker=broker or Broker(), clock=clock or Clock())
    m.free = m.broker.usd
    return m


def row(i=1, t=T0, **kw):
    kw = {"bid": round((kw.get("ask") or .30) - .02, 4), **kw}
    return {**{"t": t, "id": f"m{i}", "g": "first", "ev": f"e{i}", "cid": f"c{i}", "tok": TOK, "s": 0, "out": "Yes", "q": f"Will {i} happen?", "ask": .30, "cap": .45, "rate": .05, "nr": False, "tgt": .60,
               "end": T0 + 9e6, "ap": .10}, **kw}


def state(m):
    with open(m.cfg.state_file) as f:
        return json.load(f)


# ------------------------------------------------------------------------------------------------ the line of the paper bot
def test_a_purchase_is_noted_and_read_back(tmp_path):
    buys.note_buy(str(tmp_path), **row())
    buys.note_buy(str(tmp_path), **row(2, q="Wird es „kalt“?", tgt=None))
    a, b = (buys.read_buy(x) for x in open(tmp_path / buys.FILE, encoding="utf-8"))
    assert a == row() and b["tgt"] is None and b["q"] == "Wird es „kalt“?"
    buys.note_buy(str(tmp_path / "missing"), **row())                       # a fault there costs the paper bot nothing
    buys.note_buy(str(tmp_path), bad=object())
    for bad in ({"ask": 0}, {"ask": .5}, {"cap": 1.0}, {"s": 2}, {"rate": .5}, {"cid": ""}, {"tok": "0xab"}, {"tgt": .45}, {"tgt": 1.0}, {"t": float("nan")}, {"cap": None}, {"bid": 1.2}, {"ap": -.1}, {"ap": "x"}):
        with pytest.raises(ValueError):
            buys.read_buy(json.dumps(row(**bad)))
    for bad in ("", "[]", "{", '{"t":1}'):
        with pytest.raises(ValueError):
            buys.read_buy(bad)


# ------------------------------------------------------------------------------------------------ sizes and exits
def test_size_is_whole_shares_at_the_highest_price():
    c = M.load_config(CFG, live_flag=True).mirror
    assert M.size({"ask": .30, "cap": .45}, c) == (.45, 2.25)               # 5 shares at worst, 7.5 at the price the paper bot saw
    assert M.size({"ask": .05, "cap": .09}, c) == (.09, 1.08)               # at least $1.05
    assert M.size({"ask": .604, "cap": .6049}, c) == (.604, 3.02)           # a market with prices of three decimals
    assert M.size({"ask": .60, "cap": .6049}, c) == (.60, 3.00)
    assert M.size({"ask": .94, "cap": .949}, c) == (.94, 4.70)
    c.usd = 3.0
    assert M.size({"ask": .94, "cap": .949}, c) is None                     # five shares do not fit into the dollars
    c.shares, c.usd = 10, 10.0
    assert M.size({"ask": .30, "cap": .40}, c) == (.40, 2.80)               # about 10 shares at 0.30, never fewer than 5
    assert M.reserve(4.70, .05) == pytest.approx(4.95) and M.reserve(4.70, 0) == pytest.approx(4.71)


def test_the_sale_follows_the_third_result_of_the_paper_bot():
    c, p = M.load_config(CFG, live_flag=True).mirror, {"t": T0, "tgt": .603}
    h = 3600
    assert M.exit_floor(p, .60, .61, T0 + h, c) is None                     # a cent under what it waits for
    assert M.exit_floor(p, .61, .90, T0 + h, c) == .60                      # any spread
    assert M.exit_floor(p, .40, .45, T0 + 23 * h, c) is None
    assert M.exit_floor(p, .40, .45, T0 + 24 * h, c) == .35                 # a day later: into the bids once the spread is narrow
    assert M.exit_floor(p, .40, .55, T0 + 24 * h, c) is None
    assert M.exit_floor(p, .40, None, T0 + 25 * h, c) is None
    assert M.exit_floor(p, .40, .95, T0 + 72 * h, c) == .35                 # three days later at any
    assert M.exit_floor(p, None, .10, T0 + 99 * h, c) is None and M.exit_floor(p, .03, .9, T0 + 99 * h, c) == .01
    c.exit_h = c.last_h = 0
    assert M.exit_floor({"t": T0, "tgt": None}, .99, .991, T0 + 999 * h, c) is None        # a rule without sales


# ------------------------------------------------------------------------------------------------ purchases
def test_an_order_is_written_down_before_it_leaves(tmp_path):
    b = Broker([fill(.31, 2.25)])
    m = make(tmp_path, b)
    seen = []
    b.peek = lambda: seen.append((state(m)["orders"], m.at_risk(), m.room()))
    run(m.take(row()))
    (orders, risk, room), = seen
    assert orders["m1"]["side"] == "BUY" and risk == pytest.approx(M.reserve(2.25, .05)) and room == pytest.approx(20 - risk)
    assert b.sent == [("BUY", TOK, .45, 2.25, M.reserve(2.25, .05))]
    p, n = m.pos["m1"], 2.25 / .31
    assert p["n"] == pytest.approx(n, abs=1e-5) and p["cost"] == pytest.approx(2.25 + n * .05 * .31 * .69, abs=1e-5) and not m.orders
    assert m.at_risk() == pytest.approx(p["cost"]) and state(m)["positions"]["m1"] == p and m.bets == 1
    f, = m.j.of("fill")
    assert f["price"] == .31 and f["key"] == "Will 1 happen?" and f["side"] == "Yes"
    assert "куплено" in m.j.of("probe")[0]["text"] and notify.event_message("probe", m.j.of("probe")[0], unit="pmbot-dips-live", mode="live")


def test_what_is_not_repeated(tmp_path):
    def why(m, x):
        run(m.take(x))
        r = m.j.of("mirror_seen")
        return r[-1]["why"] if r else None
    a = make(tmp_path / "a", Broker([fill(.30, 2.25)] * 9))
    assert why(a, row(g="small")) is None and not a.broker.sent             # not a group of the exam
    assert why(a, row(t=T0 - 6)) == "late" and why(a, row(t=T0 + 6)) == "late"
    assert why(a, row(2)) == "sent" and why(a, row(2)) == "seen"
    assert why(a, row(3, cid="c2")) == "held" and why(a, row(4, ev="e2")) == "event"
    a.free = 62.0
    assert why(a, row(5)) == "wallet"
    a.free = None
    assert why(a, row(6)) == "wallet"                                       # not known = not bought
    for i, bad, name in ((20, {"bid": .24}, "spread"), (21, {"bid": None}, "spread"), (22, {"ap": .25}, "old_trades"), (23, {"ap": None}, "old_trades")):
        assert why(a, row(i, **bad)) == name                               # on real books only the others earned (reports/171 section 11)
    a.free, a.c.open_max = 300.0, 1
    assert why(a, row(7)) == "open_max"
    a.c.open_max, a.c.orders_hour = 12, 1
    assert why(a, row(8)) == "orders_hour"
    a.clock.t += 3601
    assert why(a, row(9, t=a.clock.t)) == "sent"
    a.c.orders_hour, a.ok = 30, {"std": {"BUY": True, "SELL": False, "t": 0}}
    assert why(a, row(10, t=a.clock.t)) == "no_approval"
    a.c.sells = False
    assert why(a, row(11, t=a.clock.t)) == "sent"                           # a rule without sales does not need it
    open(a.cfg.kill_file, "w").close()
    assert why(a, row(12, t=a.clock.t)) == "kill_file"
    os.remove(a.cfg.kill_file)
    a.stop.set()
    assert why(a, row(13, t=a.clock.t)) == "stopping" and len(a.broker.sent) == 3


def test_two_purchases_at_once_cannot_use_the_same_dollars(tmp_path):
    b = Broker([fill(.90, 4.70)] * 9)
    m = make(tmp_path, b)

    async def go():
        await asyncio.gather(*[m.take(row(i, ask=.93, cap=.949, tgt=None)) for i in range(9)])
    run(go())
    assert len(b.sent) == 4 and m.at_risk() <= 20 and [r["why"] for r in m.j.of("mirror_seen")] == ["sent"] * 4 + ["room"] * 5
    assert not m.over                                                       # what is open may still win


def test_the_stop_is_asked_again_right_before_the_order(tmp_path):
    m = make(tmp_path)

    async def go():
        t = asyncio.create_task(m.take(row()))
        await asyncio.sleep(0)
        assert m.orders
        open(m.cfg.kill_file, "w").close()
        await t
    run(go())
    assert not m.broker.sent and not m.orders and not m.pos and m.at_risk() == 0 and m.j.of("order_suppressed")[0]["reason"] == "kill_file"


def test_a_clean_miss_costs_nothing(tmp_path):
    m = make(tmp_path, Broker([None]))
    run(m.take(row()))
    assert len(m.broker.sent) == 1 and not m.orders and not m.pos and m.room() == 20 and state(m)["seen"] == ["m1"]


@pytest.mark.parametrize("answer", [TimeoutError("no answer"), "pending:delayed", "some_new_code"])
def test_an_order_without_a_clear_answer_keeps_its_dollars(tmp_path, answer):
    m = make(tmp_path, Broker([answer]))
    run(m.take(row()))
    kept = M.reserve(2.25, .05)
    assert m.at_risk() == pytest.approx(kept) and not m.pos and m.j.of("order_unclear")
    assert state(m)["orders"]["m1"]["usd"] == pytest.approx(kept)
    for dt in (1, 1.5, 3, 5, 10):
        m.clock.t += dt
        run(m.look_up())
    assert m.at_risk() == pytest.approx(kept)
    m.broker.trades = [("BUY", 5.0, .30, T0 + 1), ("BUY", 2.0, .35, T0 + 1), ("SELL", 9.0, .3, T0), ("BUY", 50, .3, T0 - 60)]
    m.clock.t += 30
    run(m.look_up())
    p = m.pos["m1"]
    assert p["n"] == 7 and p["price"] == pytest.approx(2.2 / 7, abs=1e-6) and not m.orders and m.j.of("order_found")


def test_an_order_nobody_knows_frees_its_dollars_and_is_looked_up_once_more(tmp_path):
    m = make(tmp_path, Broker([TimeoutError()]))
    run(m.take(row()))
    m.broker.trades = OSError("down")
    for _ in range(4):                                                      # the list cannot be read: nothing is decided
        m.clock.t += 31
        run(m.look_up())
    assert m.at_risk() > 0 and len(m.j.of("mirror_error")) == 4
    m.broker.trades = []
    for _ in range(3):
        m.clock.t += 31
        run(m.look_up())
    assert m.at_risk() == 0 and m.orders["m1"]["freed"]
    run(m.take(row(2, cid="c1", t=m.clock.t)))
    assert m.j.of("mirror_seen")[-1]["why"] == "held"                       # not a second time while it is not settled
    late = [("BUY", 7.5, .30, T0 + 2)]
    m.broker.trades = late
    m.clock.t += 700
    run(m.look_up())
    assert m.pos["m1"]["n"] == 7.5 and not m.orders
    b = make(tmp_path / "b", Broker([TimeoutError()]))
    run(b.take(row()))
    for _ in range(12):
        b.clock.t += 100
        run(b.look_up())
    assert not b.orders and not b.pos and b.room() == 20


def test_a_closed_door_ends_all_orders(tmp_path):
    e = RuntimeError("no")
    e.status = 403
    m = make(tmp_path, Broker([e, fill(.3, 2.25)]))
    run(m.take(row()))
    run(m.take(row(2)))
    assert m.halt == "auth" and len(m.broker.sent) == 1 and not m.orders and m.j.of("mirror_seen")[-1]["why"] == "auth" and m.j.of("broker_fatal")


# ------------------------------------------------------------------------------------------------ sales and payouts
def books(m, bids, asks):
    async def f(toks):
        return {t: {"bids": bids, "asks": asks} for t in toks}
    m.books = f


def held(tmp_path, broker=None, **kw):
    m = make(tmp_path, broker or Broker([fill(.30, n=8.0)]), **kw)
    run(m.take(row()))
    assert m.pos["m1"]["n"] == 8
    m.clock.t += 61
    return m


def test_sold_when_somebody_bids_enough(tmp_path):
    m = held(tmp_path)
    cost = m.pos["m1"]["cost"]
    books(m, [(.59, 100)], [(.62, 9)])
    run(m.exits())
    assert len(m.broker.sent) == 1
    books(m, [(.61, 4), (.55, 100)], [(.62, 9)])
    run(m.exits())
    assert len(m.broker.sent) == 1                                          # four shares only: not worth an order
    books(m, [(.63, 3), (.60, 3), (.55, 100)], [(.70, 9)])
    m.broker.answers = [fill(.615, n=6)]
    run(m.exits())
    assert m.broker.sent[-1] == ("SELL", TOK, .60, 6)
    p = m.pos["m1"]
    assert p["n"] == 2 and p["got"] == pytest.approx(6 * .615 - 6 * .05 * .615 * .385, abs=1e-5) and m.at_risk() == pytest.approx(max(0, cost - p["got"]))
    run(m.exits())
    assert len(m.broker.sent) == 2                                          # a few seconds between two orders
    m.clock.t += 6
    m.broker.answers = [fill(.60, n=2)]
    run(m.exits())
    assert m.broker.sent[-1][3] == 2 and not m.pos                          # the rest may be fewer than five
    s, = m.j.of("settle")
    assert s["pnl"] == pytest.approx(m.realized, abs=1e-4) and m.realized > 0 and m.lost == 0 and sum(state(m)["realized_by_day"].values()) == pytest.approx(m.realized)
    msg = notify.event_message("settle", s, unit="pmbot-dips-live", mode="live")
    assert "Will 1 happen?" in msg and "✅" in msg


def test_a_sale_that_did_not_come_about(tmp_path):
    m = held(tmp_path)
    books(m, [(.61, 50)], [(.62, 9)])
    m.broker.answers = [None, TimeoutError(), "not_enough_balance", "no_allowance"]
    run(m.exits())
    assert m.pos["m1"]["n"] == 8 and not m.orders and len(m.broker.sent) == 2
    run(m.exits())
    assert len(m.broker.sent) == 2                                          # a minute later
    m.clock.t += 61
    run(m.exits())
    assert "S|m1" in m.orders and m.at_risk() == pytest.approx(m.pos["m1"]["cost"])
    run(m.exits())
    assert len(m.broker.sent) == 3                                          # nobody knows: no second order
    t = m.clock.t
    m.broker.trades = [("SELL", 5.0, .61, t)]
    m.clock.t += 3
    run(m.look_up())
    assert m.pos["m1"]["n"] == 3 and not m.orders and m.pos["m1"]["got"] == pytest.approx(5 * .61 - 5 * .05 * .61 * .39, abs=1e-5)
    m.clock.t += 61
    m.broker.have = 3.0
    run(m.exits())
    assert m.pos["m1"]["n"] == 3 and m.j.of("mirror_recount")               # the numbers of the exchange agree
    m.clock.t += 61
    run(m.exits())
    assert m.ok["std"]["SELL"] is False and m.pos["m1"]["tries"] == M.MAX_SALES
    m.clock.t += 999
    run(m.exits())
    assert len(m.broker.sent) == 5                                          # it waits for the payout


def test_a_sale_the_bot_never_heard_of_is_counted(tmp_path):
    m = held(tmp_path)
    books(m, [(.61, 50)], [(.62, 9)])
    m.broker.answers, m.broker.trades, m.broker.have = ["not_enough_balance"], [("SELL", 8.0, .62, m.clock.t)], 0.0
    run(m.exits())
    s, = m.j.of("settle")
    assert not m.pos and s["payoff"] == pytest.approx(8 * .62 - 8 * .05 * .62 * .38, abs=1e-4)


def test_an_unknown_sale_is_tried_again_only_when_the_exchange_knows_none(tmp_path):
    m = held(tmp_path)
    books(m, [(.61, 50)], [(.62, 9)])
    m.broker.answers = [TimeoutError(), fill(.61, n=8)]
    run(m.exits())
    for dt in (3, 5, 10, 15, 20):
        m.clock.t += dt
        run(m.look_up())
        run(m.exits())
    assert not m.orders and len(m.broker.sent) == 2
    m.clock.t += 61
    run(m.exits())
    assert len(m.broker.sent) == 3 and not m.pos


def test_the_kill_file_stops_sales_too(tmp_path):
    m = held(tmp_path)
    books(m, [(.70, 50)], [(.72, 9)])
    open(m.cfg.kill_file, "w").close()
    run(m.exits())
    assert len(m.broker.sent) == 1 and m.pos


class Http:
    def __init__(self, rows):
        self.rows, self.asked = rows, []

    async def get(self, url, params=None, timeout=None):
        self.asked.append(params)
        return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: self.rows)


def test_a_decided_market_is_counted(tmp_path):
    m = held(tmp_path)
    m.http = Http([{"conditionId": "c1", "closed": False, "outcomePrices": '["1", "0"]'}, {"conditionId": "c1", "closed": True, "outcomePrices": '["0.7", "0.3"]'}])
    run(m.results())
    assert m.pos and m.http.asked[0]["condition_ids"] == ["c1"]
    m.http.rows = [{"conditionId": "c1", "closed": True, "outcomePrices": '["0", "1"]'}]
    m.orders["S|m1"] = {"side": "SELL", "pid": "m1", "usd": 0.0}
    run(m.results())
    assert m.pos                                                            # a sale without an answer first
    m.orders.clear()
    run(m.results())
    assert not m.pos and m.lost == 1 and m.realized == pytest.approx(-m.j.of("settle")[0]["cost"], abs=1e-4)
    b = held(tmp_path / "b")
    b.http = Http([{"conditionId": "c1", "closed": True, "outcomePrices": ["0.5", "0.5"]}])
    run(b.results())
    assert b.j.of("settle")[0]["payoff"] == 4


# ------------------------------------------------------------------------------------------------ the test money, restarts
def test_the_test_ends_when_its_money_is_gone(tmp_path):
    m = make(tmp_path, Broker([fill(.90, 4.70)] * 9))
    for i in range(4):
        run(m.take(row(i, ask=.93, cap=.949, tgt=None)))
    for k in list(m.pos):
        assert not m.over
        m.close(k, "проиграла")
    assert -20 <= m.realized < -18 and not m.pos
    run(m.take(row(9, ask=.93, cap=.949, tgt=None)))                        # too little is left for another one
    assert m.over and len(m.j.of("kill")) == 1 and "деньги теста" in m.j.of("kill")[0]["reason"]
    run(m.take(row(10, ask=.1, cap=.2, tgt=None)))
    assert m.j.of("mirror_seen")[-1]["why"] == "test_over" and len(m.broker.sent) == 4 and len(m.j.of("kill")) == 1
    n = M.Mirror(m.cfg, J(), broker=Broker(), clock=m.clock)
    assert n.over and n.realized == m.realized
    run(n.run())
    assert n.j.of("mirror_refused") and not n.j.of("start")
    m.cfg.mirror.test_since = "2027-02-01"                                  # a human wrote a new test
    o = M.Mirror(m.cfg, J(), broker=Broker(), clock=m.clock)
    assert not o.over and o.realized == 0 and o.room() == 20 and sum(o.by_day.values()) == pytest.approx(m.realized)


def test_winnings_do_not_raise_the_money_in_the_market(tmp_path):
    m = make(tmp_path)
    m.realized = 100.0
    assert m.room() == 40
    m.realized = -15.0
    assert m.room() == 5


def test_a_restart_goes_on_where_it_was(tmp_path):
    m = make(tmp_path, Broker([fill(.3, 2.25)]))
    run(m.take(row()))
    m.orders["m2"] = {**{k: v for k, v in row(2).items() if k not in ("id", "t", "cap")}, "side": "BUY", "limit": .45, "usd": 2.4, "t": T0, "empty": 0}            # the process was killed while this one was on its way
    m.save()
    n = M.Mirror(m.cfg, J(), broker=Broker(), clock=Clock(T0 + 20))
    assert n.pos == m.pos and n.at_risk() == pytest.approx(m.at_risk()) and n.bets == 1
    n.broker.trades = [("BUY", 5, .4, T0)]
    run(n.look_up())
    assert n.pos["m2"]["n"] == 5 and not n.orders
    os.remove(n.cfg.state_file)
    with pytest.raises(RuntimeError):
        M.Mirror(m.cfg, J(), broker=Broker())                               # a lost history is not a fresh start


def test_only_new_lines_are_read(tmp_path):
    m = make(tmp_path, Broker([fill(.3, 2.25)] * 3))
    path = tmp_path / buys.FILE
    buys.note_buy(str(tmp_path), **row(1))

    async def go():
        t = asyncio.create_task(m.tail())
        await asyncio.sleep(.02)
        with open(path, "ab") as f:
            f.write(b"rubbish\n" + json.dumps(row(2)).encode()[:40])
            f.flush()
            await asyncio.sleep(.08)
            assert not m.broker.sent
            f.write(json.dumps(row(2)).encode()[40:] + b"\n" + json.dumps(row(3)).encode() + b"\n")
        await asyncio.sleep(.12)
        os.remove(path)
        await asyncio.sleep(.08)
        buys.note_buy(str(tmp_path), **row(4))                              # a new file
        await asyncio.sleep(.12)
        m.stop.set()
        await t
    run(go())
    assert [r["id"] for r in m.j.of("mirror_seen")] == ["m2", "m3", "m4"] and m.j.of("mirror_error")[0]["where"] == "line" and len(m.pos) == 3
    assert m.ok["std"]["BUY"]


def test_the_whole_process_starts_and_stops(tmp_path):
    b = Broker([fill(.3, 2.25)])
    b.start = lambda: asyncio.sleep(0)
    m = make(tmp_path, b)
    m.http = Http([])
    books(m, [], [])

    async def go():
        t = asyncio.create_task(m.run())
        await asyncio.sleep(.05)
        buys.note_buy(str(tmp_path), **row(1))
        await asyncio.sleep(.15)
        m.stop.set()
        await t
    run(go())
    assert [x for x in ("start", "status", "fill", "stopped") if m.j.of(x)] == ["start", "status", "fill", "stopped"] and state(m)["positions"] and m.j.of("status")[0]["open_worst"] == 0


# ------------------------------------------------------------------------------------------------ paper rehearsal, the wallet's questions
def test_the_rehearsal_trades_against_the_book():
    async def go():
        async def bk(toks):
            return {TOK: {"asks": [(.40, 3), (.30, 5), (.50, 99)], "bids": [(.20, 5), (.25, 3), (.10, 50)]}}
        p = M.PaperTaker(bk, delay_s=0)
        f = await p.place_fak(TOK, "", "BUY", .45, 2.5, before_post=lambda: "")
        assert f["size"] == pytest.approx(5 + 1 / .4) and f["price"] == pytest.approx(2.5 / f["size"])
        assert await p.place_fak(TOK, "", "BUY", .25, 2.5) is None and p.last_reject == "fak_not_filled"
        f = await p.place_fak_sell(TOK, "", "Yes", .20, 7)
        assert f["size"] == 7 and f["price"] == pytest.approx((3 * .25 + 4 * .2) / 7)
        assert await p.place_fak_sell(TOK, "", "Yes", .30, 7) is None
        with pytest.raises(OrderNotSent):
            await p.place_fak(TOK, "", "BUY", .45, 2.5, before_post=lambda: "kill_file")
        assert await M.PaperTaker(lambda t: asyncio.sleep(0, {})).place_fak(TOK, "", "BUY", .45, 2.5) is None
    run(go())


def test_the_wallet_is_asked_about_the_right_contract():
    from polymarket.environments import PRODUCTION
    c = PRODUCTION._config
    std, nr, v2 = str(7 ** 90), str(7 ** 90 + 2), str((1 << 248) + (12345 << 104) + 1)
    assert [M.Mirror.kind({"tok": t, "nr": n}) for t, n in ((std, False), (nr, True), (v2, False), (v2, True))] == ["std", "nr", "v2", "v2"]
    asked = []

    class Client:
        wallet = "w"

        async def get_balance_allowance(self, asset_type, token_id=None):
            asked.append((asset_type, token_id))
            a = {c.standard_exchange: 10 ** 30, c.neg_risk_exchange.upper().replace("X", "x"): 10 ** 30} if asset_type == "COLLATERAL" else {c.standard_exchange: 1, c.neg_risk_exchange: 0}
            return types.SimpleNamespace(balance=123_000_000, allowances=a)

        def list_account_trades(self, **kw):
            assert kw == {"asset_id": std, "market": "c1", "maker_address": "w"}
            at = types.SimpleNamespace(timestamp=lambda: 100.0)
            old = types.SimpleNamespace(timestamp=lambda: 10.0)
            r = [("BUY", "TAKER", "5", "0.4", "MATCHED", at), ("BUY", "TAKER", "2000000", "0.5", "CONFIRMED", at), ("BUY", "TAKER", "7", "0.5", "FAILED", at), ("BUY", "MAKER", "7", "0.5", "MATCHED", at),
                 ("SELL", "TAKER", "7", "0.5", "MATCHED", at), ("BUY", "TAKER", "7", "0.5", "MATCHED", old)]

            class P:
                async def iter_items(self):
                    for s, w, n, p, st, t in r:
                        yield types.SimpleNamespace(asset_id=std, side=s, trader_side=w, size=n, price=p, status=st, matched_at=t)
            return P()

    async def go():
        b = M.MirrorTaker(M.MirrorCfg(), J(), client=Client(), env={})
        assert b.max_exposure == 100 and await b.free_usd() == 123
        assert await b.approved(std, False) == {"BUY": True, "SELL": True}
        assert await b.approved(nr, True) == {"BUY": True, "SELL": False}
        assert await b.approved(v2, False) == {"BUY": True, "SELL": True}   # the exchange says nothing about that contract: the order itself will tell
        assert ("CONDITIONAL", nr) in asked
        assert await b.traded(std, "c1", "BUY", 50) == (7.0, 3.0)
        b.log("order_pending", key="x")
        assert b.journal.of("order_held")
    run(go())


def test_the_approvals_are_asked_once(tmp_path):
    m = make(tmp_path)
    n = []

    async def ask(tok, nr):
        n.append(nr)
        return {"BUY": True, "SELL": not nr}
    m.broker.approved = ask
    run(m.approvals(row()))
    run(m.approvals(row()))
    run(m.approvals(row(nr=True)))
    run(m.approvals(row(nr=True)))
    assert n == [False, True]
    m.clock.t += 3601
    run(m.approvals(row()))
    run(m.approvals(row(nr=True)))
    assert n == [False, True, True]                                         # only a "no" is asked again


# ------------------------------------------------------------------------------------------------ report, unit, config
def test_the_hourly_report(tmp_path, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("rj", os.path.join(ROOT, "scripts", "report_journal.py"))
    rj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rj)
    m = held(tmp_path / "x", Broker([fill(.31, n=8.0), None]))
    run(m.take(row(2, t=m.clock.t)))                                        # nobody sold any more
    run(m.take(row(3, t=T0 - 99)))
    m.j.log("start", mode="live", mirror="data/dips")
    m.close("m1", "проиграла")
    os.makedirs(tmp_path / "j" / "20261224-080000")
    os.makedirs(tmp_path / "j" / "20261224-090000")
    rows = [json.dumps({"t": T0, **r}) for r in m.j.rows]
    (tmp_path / "j" / "20261224-080000" / "events.jsonl").write_text("\n".join(rows) + '\n{"cut')
    (tmp_path / "j" / "20261224-090000" / "events.jsonl").write_text(json.dumps({"t": T0, "type": "start", "mode": "live", "mirror": "data/dips"}) + "\n")
    rj.main(str(tmp_path / "j" / "20261224-090000"))
    out = capsys.readouterr().out
    assert "его покупок 3, отправлено заявок 2, исполнено 1 (50 %); не повторены: {'late': 1}" in out and "в среднем +1.0 ц" in out
    assert "закрыто 1, в минус 1, итог -2.57$" in out and "Will 1 happen? · Yes" in out and "проиграла" in out
    assert rj.mirror_report(str(tmp_path), [{"type": "start"}]) is False


def test_the_unit_is_installed_but_not_started(tmp_path, monkeypatch):
    import re
    from pmbot import ops
    u = "pmbot-dips-live"
    text, inst = (open(os.path.join(ROOT, "deploy", x)).read() for x in (u + ".service", "install_units.sh"))
    assert "scripts/run_mirror.py --config config/dips_live.toml --live" in text and "Nice=" not in text and f"off-{u}" in text
    assert u in ops.BOT_UNITS and notify.BOTS[u][1] == "Резкий провал" and ops.unit_is_live(u) and ops.bot_paths(u) == ("data/journal-dips-live", "data/state/dips_live/risk.json", "live")
    for f in ("install_units.sh", "autoupdate.sh"):
        assert re.search(rf"(?m)^ *for u in pmbot-5m .* {u} ", open(os.path.join(ROOT, "deploy", f)).read()), f
    for name in ("START_ONCE", "AUTOSTART", "RESUME_ONCE", "RETIRED", "PAUSED"):
        got = re.search(rf'(?m)^{name}="([^"]*)"', inst)
        assert not got or u not in [e.split("@")[0] for e in got.group(1).split()], name
    lim = notify.limits(u)
    assert "около 5 акций" in lim and "до 40$" in lim and "−20$" in lim
    m = held(tmp_path)
    m.save()
    monkeypatch.setattr(ops, "risk_state", lambda p: state(m))
    line = ops.own_budget_line({"config": "config/dips_live.toml"})
    assert "итог +0.00$" in line and "из 40$" in line and f"до остановки теста {20 - m.at_risk():.2f}$" in line
    m.over = True
    m.save()
    assert "тест остановлен по потерям" in ops.own_budget_line({"config": "config/dips_live.toml"})
    monkeypatch.setattr(ops, "risk_state", lambda p: {})
    assert ops.own_budget_line({"config": "config/dips_live.toml"}) == ""


def test_a_live_config_is_a_small_test(tmp_path):
    with pytest.raises(ValueError):
        M.load_config(CFG)                                                  # without --live
    c = M.load_config(CFG, live_flag=True)
    assert (c.mirror.shares, c.mirror.usd, c.mirror.max_usd, c.mirror.test_stop, c.kill_file) == (5, 5.0, 40.0, 20.0, "STOP")
    text = open(CFG).read()
    for a, bad in (("shares = 5 ", "shares = 20 "), ("usd = 5.0 ", "usd = 20.0 "), ("max_usd = 40.0", "max_usd = 80.0"), ("test_stop = 20.0", "test_stop = 60.0"), ("reserve_usd = 60.0", "reserve_usd = 5.0"),
                   ("open_max = 20", "open_max = 50"), ("max_age_s = 5 ", "max_age_s = 600 "), ('test_since = "2027-01-05"', 'test_since = "soon"'), ('test_since = "2027-01-05"', ""), ("min_shares = 5", "min_shares = 1"),
                   ("per_event = 1", "per_event = 5"), ("exit_h = 24", "exit_h = 99"), ("max_spread = 0.05", "max_spread = 5"), ("slip = 0.05", "slipp = 0.05"), ('kill_file = "STOP"', ""), ('mode = "live"', 'mode = "paper"')):
        assert text.count(a) >= 1, a
        p = tmp_path / "x.toml"
        p.write_text(text.replace(a, bad, 1))
        with pytest.raises(ValueError):
            M.load_config(str(p), live_flag=True)
