""" "Заявки заранее" (pmbot/bot/restbids.py, reports/168): REAL MONEY code. The chance is the one of the research, the money limits hold whatever
the market does, and every bid is pulled when something is wrong."""
import asyncio
import json
import math
import os
import re
import types

import numpy as np
import pytest

from pmbot import notify, ops
from pmbot.bot import restbids as rb
from pmbot.bot.live import CONFIRM_PHRASE
from pmbot.bot.maker_live import MakerLiveBroker, MakerLiveCfg
from test_maker_live import ENV, OK_GEO, FakeClient, J

ROOT = os.path.join(os.path.dirname(__file__), "..")
LIVE = "config/restbids_live.toml"
E = 1798218000                     # 25 Dec 2026 17:00 UTC = 12:00 New York
NOW = E - 3600.0


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------------------------------------ the chance
class PaperTable:
    """The table of the paper bot of 24 Dec (research-2026-12-24/dailymaker/paper), word for word: the live one must give its numbers."""

    def __init__(self, path):
        z = np.load(path)
        self.x, self.cs, self.ms, self.cl, self.ml = (z[k] for k in ("x", "cs", "ms", "cl", "ml"))

    def cdf(self, z, tau):
        if z == math.inf:
            return 1.
        if z == -math.inf:
            return 0.
        m = tau / 60.
        c, mid = (self.cs, self.ms) if m <= 120 else (self.cl, self.ml)
        v = np.array([np.interp(z, self.x, r) for r in c])[::-1]
        md = mid[::-1]
        m = min(max(m, md[0]), md[-1])
        j = int(np.clip(np.searchsorted(md, m) - 1, 0, len(md) - 2))
        w = (m - md[j]) / (md[j + 1] - md[j])
        return float(v[j] * (1 - w) + v[j + 1] * w)

    def p_yes(self, lo, hi, S, sigma, tau):
        d = sigma * math.sqrt(tau)
        zl = math.log(lo / S) / d if lo else -math.inf
        zh = math.log(hi / S) / d if hi else math.inf
        return min(max(self.cdf(zh, tau) - self.cdf(zl, tau), 0.), 1.)


def test_chance_is_the_one_of_the_research():
    path = os.path.join(ROOT, "config", "restbids_table.npz")
    a, b, rng = rb.Table(path), PaperTable(path), np.random.default_rng(1)
    for _ in range(400):
        S, sg, tau = 90000 * math.exp(rng.normal(0, .02)), 10 ** rng.uniform(-5, -4), rng.uniform(100, 28800)
        lo = np.array([0., 88000., 90000., 86000., 92000.])
        hi = np.array([86000., 90000., math.inf, math.inf, 94000.])
        want = [b.p_yes(x or None, None if math.isinf(y) else y, S, sg, tau) for x, y in zip(lo, hi)]
        assert a.p_yes(lo, hi, S, sg, tau) == pytest.approx(want, abs=1e-12)
    closes = 90000 * np.exp(np.cumsum(rng.normal(0, 5e-4, 10081)))
    closes[500] = np.nan
    r = np.diff(np.log(closes))
    v = [np.nansum(r[-w:] ** 2) / np.isfinite(r[-w:]).sum() / 60 for w in (60, 360, 1440, 10080)]
    assert rb.sigma_of(closes, True) == pytest.approx(max(v[1] ** .5, .87 * v[0] ** .5))
    assert rb.sigma_of(closes, False) == pytest.approx(np.prod(v) ** .125)


def test_bid_grid_and_the_end_of_the_day():
    assert [rb.bid_of(p, .03) for p in (.985, .99, .9951, .9979)] == [.95, .96, .96, .96]
    assert [rb.bid_of(p, .08) for p in (.97, .98, .9994)] == [.89, .90, .91]
    assert rb.bid_of(1.0, .02) == .97
    assert rb.noon_end(E - 1) == E and rb.noon_end(E) == E + 86400
    assert rb.noon_end(1785600000 - 1) == 1785600000                      # 1 Aug 2026 16:00 UTC: summer time


# ------------------------------------------------------------------------------------------------ a bot without a network
def cfg(tmp_path, mode="paper", **rest):
    c = rb.load_config(os.path.join(ROOT, LIVE), live_flag=True)
    c.mode, c.state_file, c.kill_file = mode, str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP")
    for k, v in rest.items():
        setattr(c.rest, k, v)
    return c


def market(key, lo, hi, coin="btc", kind="above"):
    return rb.Mkt(key, coin, kind, lo, hi, key + "|Y", key + "|N", "c" + key, "slug-" + key, E)


def minutes_like(px, bp=4.0):
    """A quiet week: every minute moves by bp, up and down in turn."""
    last = int(NOW) // 60 * 60 + 3600
    return {last - 60 * i: px * (1 + (i % 2) * bp / 1e4) for i in range(rb.WEEK_MIN + 200)}


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


def make(tmp_path, strikes=(80000., 84000., 86000., 88000., 89000.), px=90000., mode="paper", broker=None, **rest):
    """One coin, "above K" markets, the price at 90 000."""
    ck, j = Clock(), J()
    c = cfg(tmp_path, mode, **{"coins": ["btc"], **rest})
    b = rb.RestBids(c, j, broker=broker(c, j, ck) if broker else rb.PaperRest(c.live, journal=j, delay_s=0, clock=ck), clock=ck)
    b.set_day(E, [market(f"btc@{k:.10g}-{E - 86400}", k, math.inf) for k in strikes])
    b.minutes["btc"] = minutes_like(px)
    b.on_price("btc", px, ck.t)
    return b, ck, j


async def settle_down(b, n=6):
    for _ in range(n):
        await asyncio.sleep(0)
    await asyncio.sleep(0.01)


async def quote(b, ck, px=None, dt=0.0, passes=3):
    for _ in range(passes):
        ck.t += dt
        if px is not None:
            b.on_price("btc", px, ck.t)
        elif dt:
            b.px_t["btc"] = ck.t
        b.step()
        await settle_down(b)


def chance(b, key, side="U", px=None):
    m = b.M[key]
    p = float(b.table.p_yes([m.lo], [m.hi], px or b.ticks["btc"][-1][1], b.sigma("btc", b.clock()), b.E - b.clock())[0])
    return p if side == "U" else 1 - p


def strike_for(b, p):
    """A strike below the price whose Yes has the chance p now."""
    S, sg, tau = b.ticks["btc"][-1][1], b.sigma("btc", b.clock()), b.E - b.clock()
    lo = np.linspace(S * .9, S, 20001)
    v = b.table.p_yes(lo, np.full(len(lo), math.inf), S, sg, tau)
    return round(float(lo[np.argmin(abs(v - p))]), 2)


def test_bids_stand_under_the_chance_lowest_chance_first(tmp_path):
    b, ck, j = make(tmp_path)
    ks = [strike_for(b, p) for p in (.9998, .997, .990, .975, .95)]
    b.set_day(E, [market(f"btc@{k:.10g}-{E - 86400}", k, math.inf) for k in ks])
    want = b.plan(ck.t)
    key = [f"btc@{k:.10g}-{E - 86400}" for k in ks]
    assert {k: v[0] for k, v in want.items()} == {
        (key[1], "U", 0): .96, (key[1], "U", 1): .91, (key[2], "U", 0): .95 if chance(b, key[2]) < .99 else .96,
        (key[2], "U", 1): rb.bid_of(chance(b, key[2]), .08), (key[3], "U", 1): .89}
    assert next(iter(want)) == (key[3], "U", 1)                            # the lowest chance is served first
    # the No side of a strike above the price
    b.set_day(E, [market(f"btc@95000-{E - 86400}", 95000., math.inf)])
    p = chance(b, f"btc@95000-{E - 86400}", "D")
    assert all(s == "D" for _, s, _ in b.plan(ck.t)) and (p >= .9995 or b.plan(ck.t))


def test_never_more_than_the_budget_even_if_everything_is_filled(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)
        ks = [strike_for(b, p) for p in np.linspace(.9712, .9979, 14)]
        b.set_day(E, [market(f"btc@{k:.10g}-{E - 86400}", k, math.inf) for k in ks])
        await quote(b, ck, dt=.1, passes=5)
        assert len(b.broker.orders) == 8 and b.broker.open_usd() <= 40
        for o in list(b.broker.orders.values()):                           # a crash fills them all before one is pulled
            b.broker.tape(o.token, .5, 100)
        assert sum(x["n"] for x in b.pos.values()) == 40 and b.open_cost() <= 40
        await quote(b, ck, dt=.1, passes=20)
        assert b.open_cost() + b.broker.open_usd() <= 40 + 1e-9
        b.realized = -14.0                                                 # money lost before shrinks what may be at risk now
        assert b.room() == pytest.approx(26 - b.open_cost())
    run(go())


def test_a_falling_price_pulls_at_once_and_a_rise_waits(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)
        k = strike_for(b, .990)
        key = f"btc@{k:.10g}-{E - 86400}"
        b.set_day(E, [market(key, k, math.inf)])
        await quote(b, ck, dt=.1)
        assert len(b.broker.orders) == 2
        await quote(b, ck, px=90000. - 1.2 * (90000 - k), dt=.1, passes=2)       # through the strike
        assert not b.broker.orders and b.slots[(key, "U", 0)].oid is None
        await quote(b, ck, px=90000., dt=.1, passes=3)
        assert not b.broker.orders                                         # the worst price of the last 3 s still counts
        await quote(b, ck, px=90000., dt=1.2, passes=4)
        assert len(b.broker.orders) == 2
        low = {o.price for o in b.broker.orders.values()}
        await quote(b, ck, px=90150., dt=1.0, passes=5)
        assert {o.price for o in b.broker.orders.values()} == low          # a better chance: not before raise_wait_s
        want = {v[0] for v in b.plan(ck.t).values()}
        if want != low:
            await quote(b, ck, px=90150., dt=2.0, passes=9)
            assert {o.price for o in b.broker.orders.values()} == {v[0] for v in b.plan(ck.t).values()}
    run(go())


def test_a_bid_is_not_pulled_because_its_side_got_safer(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)
        k = strike_for(b, .9965)
        key = f"btc@{k:.10g}-{E - 86400}"
        b.set_day(E, [market(key, k, math.inf)])
        await quote(b, ck, dt=.1)
        ids = set(b.broker.orders)
        assert len(ids) == 2
        px = next(x for x in np.arange(90000, 92000, 20.) if chance(b, key, px=x) > .9985)
        await quote(b, ck, px=px, dt=1.0, passes=8)
        assert set(b.broker.orders) == ids                                 # above the upper edge of rung 0: both stay
        c = rb.RestBids(b.cfg, J(), broker=rb.PaperRest(b.cfg.live, journal=J(), delay_s=0, clock=ck), clock=ck)
        c.set_day(E, list(b.M.values()))
        c.minutes, c.ticks, c.px_t = b.minutes, b.ticks, b.px_t
        assert {r for _, _, r in c.plan(ck.t)} == {1}                      # ... but a new rung 0 bid is not placed up there
        for i in range(20000):                                             # a long pause of the quotes keeps the price list short
            b.on_price("btc", 90000. + i % 7, ck.t + i * .01)
        assert len(b.ticks["btc"]) < 310
    run(go())


@pytest.mark.parametrize("what", ["stale", "kill", "early", "late", "health", "stopped"])
def test_every_alarm_pulls_every_bid(tmp_path, what):
    async def go():
        b, ck, j = make(tmp_path)
        b.set_day(E, [market(f"btc@{k:.10g}-{E - 86400}", k, math.inf) for k in (strike_for(b, .990), strike_for(b, .975))])
        await quote(b, ck, dt=.1)
        assert b.broker.orders
        if what == "stale":
            ck.t += 3.5
        elif what == "kill":
            open(b.cfg.kill_file, "w").close()
            ck.t += .6
            b.px_t["btc"] = ck.t
        elif what in ("early", "late"):
            ck.t = E - 28801 if what == "early" else E - 119
            b.px_t["btc"] = ck.t
        elif what == "health":
            b.broker.health = lambda: (False, "heartbeat_down")
        else:
            b.stopped = "x"
        b.step()
        await settle_down(b)
        assert not b.broker.orders and b.why and not b.plan(ck.t)
    run(go())


def test_a_fill_blocks_its_level_and_the_other_side(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)
        k = strike_for(b, .990)
        above, rng = f"btc@{k:.10g}-{E - 86400}", f"btc#{k:.10g}_{2 * k:.10g}-{E - 86400}"
        b.set_day(E, [market(above, k, math.inf), market(rng, k, 2 * k, kind="range")])
        await quote(b, ck, dt=.1)
        assert len(b.broker.orders) == 4                                   # two rungs on both markets: the same level
        o = next(o for o in b.broker.orders.values() if o.key == above and o.price > .93)
        b.broker.tape(o.token, o.price - .01, 3)                           # a part of rung 0
        await quote(b, ck, dt=.1)
        x = b.pos[f"{above}|U|0"]
        assert (x["n"], x["price"], x["levels"]) == (3, o.price, [[k, -1]])
        left = {(q.key, q.price > .93): q.remaining for q in b.broker.orders.values()}
        assert left == {(above, True): 2, (above, False): 5, (rng, False): 5}      # rung 0 of the other market is gone, rung 1 stays
        b.broker.tape(o.token, o.price - .01, 9)
        await quote(b, ck, dt=.1, passes=30)
        assert b.pos[f"{above}|U|0"]["n"] == 5 and b.bets == 1 and b.slots[(above, "U", 0)].done
        assert sum(q.price > .93 for q in b.broker.orders.values()) == 0           # one bet: no second order
        assert not any(s == "D" for _, s, _ in b.plan(ck.t))
        # a restart: the bet is known, not placed again, and its level stays blocked
        c = rb.RestBids(b.cfg, J(), broker=rb.PaperRest(b.cfg.live, journal=J(), delay_s=0, clock=ck), clock=ck)
        c.set_day(E, list(b.M.values()))
        c.minutes, c.ticks, c.px_t = b.minutes, b.ticks, b.px_t
        assert c.pos == b.pos and c.bets == 1 and {r for _, _, r in c.plan(ck.t)} == {1}
    run(go())


def test_fills_are_told_and_results_counted(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)
        ks = [strike_for(b, p) for p in (.990, .975)]
        keys = [f"btc@{k:.10g}-{E - 86400}" for k in ks]
        b.set_day(E, [market(a, k, math.inf) for a, k in zip(keys, ks)])
        await quote(b, ck, dt=.1)
        for o in list(b.broker.orders.values()):
            b.broker.tape(o.token, .5, 100)
        text = j.of("probe")[0]["text"]
        assert "куплено 5 шт" in text and "BTC выше" in text and "«Да»" in text and "Держим до конца" in text
        assert notify.event_message("probe", {"text": text}, unit="pmbot-restbids-live", mode="live")
        cost = b.open_cost()
        assert b.settle_market(keys[0], "U") > 0
        s = j.of("settle")[0]
        assert s["up"] == 10 and s["down"] == 0 and s["winner"] == "U" and s["pnl"] == pytest.approx(10 - s["cost"], abs=1e-3)
        msg = notify.event_message("settle", s, unit="pmbot-restbids-live", mode="live")
        assert "✅" in msg and "Заявки заранее" in msg and "BTC выше" in msg and "Да 10" in msg
        pnl = b.settle_market(keys[1], "D")
        assert pnl < 0 and b.lost == len(j.of("settle")[1]["bets"]) and not b.pos
        assert b.realized == pytest.approx(10 - cost, abs=1e-6)
        d = json.load(open(b.cfg.state_file))
        assert sum(d["realized_by_day"].values()) == pytest.approx(b.realized, abs=1e-4) and not d["positions"]
    run(go())


def test_the_test_stops_for_good_at_its_loss(tmp_path):
    b, ck, j = make(tmp_path)
    keys = list(b.M)
    for i, k in enumerate(keys[:4]):
        b.on_fill({"key": k, "side": "U", "price": .90, "size": 5, "order_id": f"x{i}"})
    for k in keys[:3]:
        b.settle_market(k, "D")
        assert not b.stopped
    b.settle_market(keys[3], "D")
    assert b.stopped and b.realized == pytest.approx(-18) and len(j.of("kill")) == 1 and "потерял 18.00$" in j.of("kill")[0]["reason"]
    assert not b.plan(ck.t) and b.why == "test_stopped"
    c = rb.RestBids(b.cfg, J(), clock=ck)
    assert c.stopped and c.realized == pytest.approx(-18)
    run(c.run())                                                          # refuses to start: no broker, no order
    assert c.journal.of("rb_refused") and not c.journal.of("start")
    b.cfg.rest.test_since = "2027-01-01"                                   # a human wrote a new test
    assert not rb.RestBids(b.cfg, J(), clock=ck).stopped


def test_the_hourly_report_lists_the_bets_of_all_runs(tmp_path, capsys):
    """runs/pmbot-restbids-live.txt (scripts/report_journal.py) broke off at the first fill: these fills carry no exchange time, these results no rebate."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("rj", os.path.join(ROOT, "scripts", "report_journal.py"))
    rj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rj)
    a, b = "btc@90000-1798131600", "eth#1500_1550-1798131600"
    first = [{"t": 1798100000, "type": "start", "mode": "live"}, {"t": 1798100001, "type": "rb_day"}, {"t": 1798100002, "type": "order_placed"},
             {"t": 1798100003, "type": "fill", "key": a, "side": "U", "price": .95, "size": 3, "chance": .985, "left_s": 7200, "first": True},
             {"t": 1798100004, "type": "fill", "key": a, "side": "U", "price": .95, "size": 2, "chance": .985, "left_s": 7200, "first": False},
             {"t": 1798100005, "type": "rb_error", "where": "plan", "error": "x"}]
    second = [{"t": 1798110000, "type": "start", "mode": "live"}, {"t": 1798110001, "type": "rb_day"},
              {"t": 1798110003, "type": "fill", "key": b, "side": "D", "price": .9, "size": 5, "chance": None, "left_s": 3600, "first": True},
              {"t": 1798132000, "type": "settle", "key": a, "winner": "U", "up": 5, "down": 0, "cost": 4.75, "pnl": .25},
              {"t": 1798132001, "type": "settle", "key": b, "winner": "U", "up": 0, "down": 5, "cost": 4.5, "pnl": -4.5}]
    for name, ev in (("20261224-080000", first), ("20261224-110000", second)):
        os.makedirs(tmp_path / name)
        (tmp_path / name / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev) + '{"cut')         # a killed process
    rj.bids_report(str(tmp_path / "20261224-110000"), second)
    out = capsys.readouterr().out
    assert "поставлено 1" in out and "ставок 2, закрыто 2, проиграно 1, итог -4.25$" in out and "rb_error plan" in out
    assert out.count("btc@90000") == 2 and out.count("выиграла") == 2 and "ПРОИГРАЛА" in out
    (tmp_path / "20261224-110000" / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in second))
    rj.main(str(tmp_path / "20261224-110000"))                         # the general part no longer needs `ts` and `rebate`
    assert "TOTAL pnl $-4.25" in capsys.readouterr().out
    rj.bids_report(str(tmp_path / "20261224-110000"), [{"type": "start"}])
    assert capsys.readouterr().out == ""                               # other bots: nothing


def test_result_comes_from_the_closed_market_only():
    def ev(closed, prices):
        return {"slug": "s", "endDate": "2026-12-25T17:00:00Z", "markets": [
            {"outcomes": '["Yes", "No"]', "clobTokenIds": '["1", "2"]', "groupItemTitle": "90,000", "conditionId": "c1", "closed": closed,
             "outcomePrices": prices}]}
    f = lambda e: (lambda slug: e)  # noqa: E731
    assert rb.fetch_winner("s", "c1", "above", f(ev(True, '["1", "0"]'))) == "U"
    assert rb.fetch_winner("s", "c1", "above", f(ev(True, '["0", "1"]'))) == "D"
    assert rb.fetch_winner("s", "c1", "above", f(ev(False, '["1", "0"]'))) is None
    assert rb.fetch_winner("s", "c1", "above", f(ev(True, '["0.9995", "0.0005"]'))) is None
    assert rb.fetch_winner("s", "c2", "above", f(ev(True, '["1", "0"]'))) is None and rb.fetch_winner("s", "c1", "above", f(None)) is None
    ms = rb.fetch_markets(["btc"], E, lambda slug: ev(False, '["0.5", "0.5"]') if "above" in slug else None)
    assert [(m.key, m.lo, m.hi, m.yes, m.no) for m in ms] == [(f"btc@90000-{E - 86400}", 90000., math.inf, "1", "2")]
    assert not rb.fetch_markets(["btc"], E + 86400, lambda slug: ev(False, "[]"))                 # another day's end
    assert not rb.fetch_markets(["btc"], E, lambda slug: ev(True, "[]"))


# ------------------------------------------------------------------------------------------------ the live broker
class Client(FakeClient):
    """Bids are signed and posted in two steps: place_limit_order could answer a refusal with an on-chain approval of the wallet."""
    async def create_limit_order(self, **kw):
        return kw

    async def post_order(self, signed):
        return await FakeClient.place_limit_order(self, **signed)

    async def place_limit_order(self, **kw):
        raise AssertionError("the library's own approval path must stay out of reach")


def live(c, j, ck):
    b = rb.RestBroker(c.live, journal=j, client=Client(), geoblock_get=OK_GEO, env=ENV, clock=ck)
    b.stream_ok, b.hb_ok_at = True, b.mono()
    b.balance_usd = 300.0
    return b


def test_live_orders_are_small_post_only_and_short(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, mode="live", broker=live)
        b.set_day(E, [market(f"btc@{k:.10g}-{E - 86400}", k, math.inf) for k in [strike_for(b, p) for p in np.linspace(.9712, .9979, 14)]])
        await quote(b, ck, dt=.1, passes=4)
        cl = b.broker.client
        assert len(cl.open) == 8 and sum(float(o["price"]) * float(o["size"]) for o in cl.open.values()) <= 40
        for o in cl.open.values():
            assert o["side"] == "BUY" and o["post_only"] and o["size"] == "5.00" and re.fullmatch(r"0\.\d\d", o["price"]) and .85 <= float(o["price"]) <= .97
            assert 180 <= o["expiration"] - ck.t <= 186                    # dies by itself two minutes later, not at the end of the day
        ck.t += 3.5                                                        # Binance silent
        b.step()
        await settle_down(b)
        assert not cl.open and not b.broker.orders
        assert not hasattr(cl, "cancel_all") and all("cancel_all" not in str(c) for c in cl.calls)
    run(go())


def test_broker_refuses_what_the_bot_must_not_ask(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, mode="live", broker=live)
        x = b.broker
        t = int(ck.t * 1000)
        assert await x.place("t1", "k", "U", .98, 5, t) is None and await x.place("t1", "k", "U", .84, 5, t) is None
        assert await x.place("t1", "k", "U", .90, 10, t) is None
        got = await asyncio.gather(*(x.place(f"t{i}", "k", "U", .90, 5, t) for i in range(12)))    # all at once: the money in flight counts
        assert sum(o is not None for o in got) == 8 and x.open_usd() == pytest.approx(36)
        await x.cancel(list(x.orders), t)
        assert [await x.place("t1", "k", "U", p, 5, t) is not None for p in (.95, .89, .88)] == [True, True, False]    # one a rung
        await x.cancel(list(x.orders), t)
        x.room = lambda: 9.0
        assert await x.place("t1", "k", "U", .90, 5, t) and await x.place("t2", "k", "U", .90, 5, t)
        assert await x.place("t3", "k", "U", .90, 5, t) is None
    run(go())


def test_no_heartbeat_when_nobody_watches_the_bids(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, mode="live", broker=live)
        await b.broker._heartbeat_once()
        b.beat -= 10
        await b.broker._heartbeat_once()                                   # no bids: nothing to watch
        assert await b.broker.place("t", "k", "U", .9, 5, 0)
        with pytest.raises(RuntimeError):
            await b.broker._heartbeat_once()
    run(go())


def test_leftovers_of_a_dead_run_are_cancelled_by_id(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, mode="live", broker=live)
        cl = b.broker.client
        cl.open = {"mine": {"asset_id": "tok-a"}, "other": {"asset_id": "tok-z"}}
        assert await b.broker.clear_leftovers({"tok-a", "tok-b"}) == 1 and set(cl.open) == {"other"}
    run(go())


def test_the_maker_keeps_its_own_limits():
    assert (MakerLiveBroker.MAX_PER_TOKEN, MakerLiveBroker.MAX_ORDERS, MakerLiveBroker.PRICE_LO, MakerLiveBroker.PRICE_HI) == (1, 2, .05, .95)
    b = MakerLiveBroker(MakerLiveCfg(), client=FakeClient(), env=ENV)
    assert b.expiry(1000, 5000) == 5060 and b.expiry(1000, 1000) == 1185


# ------------------------------------------------------------------------------------------------ config, unit, texts
def test_live_config_is_a_small_test(tmp_path):
    with pytest.raises(ValueError):
        rb.load_config(os.path.join(ROOT, LIVE))                           # without --live
    c = rb.load_config(os.path.join(ROOT, LIVE), live_flag=True)
    assert (c.rest.shares, c.rest.max_usd, c.rest.test_stop, c.rest.test_limit, c.rest.max_orders) == (5, 40, 15, 40, 8)
    assert c.live.max_resting_usd == 40 and c.live.reserve_usd == 60 and c.kill_file == "STOP"
    text = open(os.path.join(ROOT, LIVE)).read()
    for a, bad in (("shares = 5", "shares = 10"), ("max_usd = 40.0 ", "max_usd = 80.0 "), ("test_stop = 15.0", "test_stop = 30.0"),
                   ("test_limit = 40.0", "test_limit = 60.0"), ("reserve_usd = 60.0", "reserve_usd = 10.0"), ("ttl_s = 185", "ttl_s = 3600"),
                   ("[0.985, 0.998, 0.03]", "[0.985, 0.998, 0.005]"), ("[0.985, 0.998, 0.03]", "[0.80, 0.998, 0.03]"), ("max_orders = 8", "max_orders = 30"),
                   ("stop_s = 120", "stop_s = 5"), ("raise_wait_s", "raise_wat_s"), ('kill_file = "STOP"', "")):
        assert a in text
        p = tmp_path / "x.toml"
        p.write_text(text.replace(a, bad, 1))
        with pytest.raises(ValueError):
            rb.load_config(str(p), live_flag=True)


def test_unit_is_known_everywhere():
    u = "pmbot-restbids-live"
    svc = open(os.path.join(ROOT, "deploy", u + ".service")).read()
    assert "scripts/run_restbids.py --config config/restbids_live.toml --live" in svc and "KillSignal=SIGINT" in svc
    assert f"ConditionPathExists=!__REPO__/data/state/off-{u}" in svc      # a Telegram /off survives a reboot
    assert u in ops.BOT_UNITS and notify.BOTS[u][1] == "Заявки заранее" and ops.unit_is_live(u)
    assert ops.bot_paths(u) == ("data/journal-restbids-live", "data/state/restbids_live/risk.json", "live")
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    for f in ("install_units.sh", "autoupdate.sh"):
        assert f" {u} " in open(os.path.join(ROOT, "deploy", f)).read()
    once = re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()
    assert u in [x.split("@")[0] for x in once] and u in re.search(r'(?m)^AUTOSTART="([^"]*)"', inst).group(1).split()
    lim = notify.limits(u)
    assert "5 акций" in lim and "40$" in lim and "15$" in lim


def test_env_gate_is_the_same_as_for_every_live_bot():
    assert ENV["PMBOT_LIVE_CONFIRM"] == CONFIRM_PHRASE

    async def go():
        x = rb.RestBroker(MakerLiveCfg(), client=Client(), geoblock_get=OK_GEO, env={})
        with pytest.raises(Exception):
            await x.start()
        y = rb.RestBroker(MakerLiveCfg(max_resting_usd=40), client=Client(balance_usd=90), geoblock_get=OK_GEO, env=ENV)
        with pytest.raises(Exception):
            await y.start()                                                # 40 + the reserve of 60 for the other bots
    run(go())


def test_types_used_by_the_fakes():
    assert isinstance(OK_GEO("x", 1), types.SimpleNamespace)
