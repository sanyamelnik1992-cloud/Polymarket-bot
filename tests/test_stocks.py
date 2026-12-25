"""PAPER bot of the US stocks on the last session of their market (pmbot/stocks.py, scripts/run_stocks.py, reports/170)."""
import asyncio
import datetime as dt
import importlib.util
import json
import math
import os
import time

import httpx
import numpy as np
import pytest

from pmbot import stocks as S
from pmbot.buys import read_buy

ROOT = os.path.join(os.path.dirname(__file__), "..")
MODEL = os.path.join(ROOT, "config", "stocks_model.npz")


def runner():
    s = importlib.util.spec_from_file_location("run_stocks", os.path.join(ROOT, "scripts", "run_stocks.py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def utc(*a):
    return dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp()


def test_config(tmp_path):
    c = S.load_cfg(os.path.join(ROOT, "config", "stocks.toml"))
    assert (c.chance, c.ask_lo, c.ask_hi, c.edge, c.first_s, c.last_s, c.cheap_lo) == (0.995, 0.95, 0.99, 0.005, 420, 60, 0.5)
    for bad in ("mode = 'live'", "chance = 0.9", "ask_hi = 0.999", "edge = 0", "first_s = 0", "last_s = 5", "min_shares = 1"):
        p = tmp_path / "x.toml"
        p.write_text(bad)
        with pytest.raises(ValueError):
            S.load_cfg(str(p))


def test_the_calendar():
    assert S.session("2026-12-28") == (utc(2026, 12, 28, 14, 30), utc(2026, 12, 28, 21)) and S.session("2027-07-06") == (utc(2027, 7, 6, 13, 30), utc(2027, 7, 6, 20))
    assert S.session("2026-12-24")[1] == utc(2026, 12, 24, 18) and [S.session(d) for d in ("2026-12-25", "2026-12-26", "2027-07-05", "2028-01-03")] == [None] * 4
    assert S.before("2026-12-28") == "2026-12-24" and S.before("2027-01-04") == "2026-12-31"
    assert S.traded("2026-12-28") and not any(map(S.traded, ("2026-12-24", "2027-01-27", "2027-01-01", "2026-12-27")))      # short, a rate decision, closed
    assert S.ny_day(utc(2027, 1, 1, 4, 59)) == "2026-12-31"


def market(q, git, outs=("Yes", "No"), end="2026-12-28T21:00:00Z", src="https://pythdata.app/explore/Equity.US.AAPL%2FUSD", **kw):
    return {"conditionId": "0x" + q, "clobTokenIds": json.dumps([q + "0", q + "1"]), "outcomes": json.dumps(list(outs)), "endDate": end, "resolutionSource": src, "groupItemTitle": git, "question": q, "volumeNum": 5,
            "acceptingOrders": True, "closed": False, "feeSchedule": {"rate": 0.05}, **kw}


def test_which_markets():
    now = utc(2026, 12, 28, 15)
    f = lambda slug, *m: [(x["f"], x["u"], x["lo"], x["hi"]) for x in S.markets({"slug": slug, "markets": list(m)}, now)]        # noqa: E731
    assert f("aapl-up-or-down-on-december-28-2026", market("a", None, ("Up", "Down"))) == [("ud", "aapl", None, None)]
    assert f("aapl-close-above-on-december-28-2026", market("a", "$335"), market("b", "$1,340.5")) == [("cab", "aapl", 335, None), ("cab", "aapl", 1340.5, None)]
    assert f("aapl-week-december-28-2026", market("a", "<$250"), market("b", ">$380"), market("c", "$980-$1,000")) == [("wk", "aapl", None, 250), ("wk", "aapl", 380, None), ("wk", "aapl", 980, 1000)]
    assert f("will-aapl-hit-week-of-december-28-2026", market("a", "↑ $364"), market("b", "↓ $382.50")) == [("hit", "aapl", 364, 1), ("hit", "aapl", 382.5, -1)]
    assert f("usa500-etf-closes-above-on-december-28-2026", market("a", "$740", src="https://pythdata.app/explore/Equity.US.SPY%2FUSD")) == [("cab", "usa500-etf", 740, None)]
    last = "2027-01-01T04:59:00Z"
    assert f("what-price-will-aapl-hit-in-december-2026", market("a", "↑ $400", end=last)) == [("mhit", "aapl", 400, 1)] and f("aapl-week-december-31-2026", market("a", ">$380", end=last)) == []
    x = S.markets({"slug": "what-price-will-aapl-hit-in-december-2026", "markets": [market("a", "↑ $400", end=last)]}, now)[0]
    assert (x["day"], x["T"]) == ("2026-12-31", utc(2026, 12, 31, 21))
    for slug, m in (("rut-up-or-down-on-december-28-2026", market("a", None, ("Up", "Down"))),                                        # no price for it
                    ("aapl-close-above-on-december-28-2026", market("a", "$335", src="https://finance.yahoo.com")),                  # other rules
                    ("aapl-close-above-on-december-28-2026", market("a", "$335 or more")), ("aapl-close-above-on-december-28-2026", market("a", "$335", closed=True)),
                    ("aapl-close-above-on-december-28-2026", market("a", "$335", end="2026-12-28T18:00:00Z")),                       # not the end of a session
                    ("aapl-opens-up-or-down-on-december-28-2026", market("a", None, ("Up", "Down"))), ("aapl-week-december-28-2026", market("a", "$400-$390"))):
        assert f(slug, m) == [], slug
    assert S.markets({"slug": "aapl-close-above-on-december-28-2026", "markets": [market("a", "$335", feeSchedule=None)]}, now)[0]["fee"] == 0.05


def walk(n, seed=1, s0=100.0, sd=5e-4):
    return s0 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, sd, n)))


def test_the_usual_day():
    days = [walk(390, k, sd=5e-4 * (1 + k % 3)) for k in range(12)]
    c = S.Curve(np.zeros(390), np.zeros(390), 0)
    for x in days[:6]:
        c.add(x)
    assert math.isnan(c.sigma(days[7][:100]))                                      # too few days yet
    for x in days[6:]:
        c.add(x)
    today, a = walk(390, 99), 0.5 ** (1 / S.HL)
    r2 = np.minimum(np.diff(np.log(np.array(days)), axis=1, prepend=np.log(np.array(days)[:, :1])) ** 2, S.CAP)
    w = a ** np.arange(11, -1, -1)
    for m in (6, 60, 89, 90, 91, 200, 388):
        rest = (r2[:, m + 1:].sum(axis=1) * w).sum() / w.sum()
        usual = (r2[:, max(0, m - 89):m + 1].sum(axis=1) * w).sum() / w.sum()
        t2 = np.diff(np.log(today[:m + 1]), prepend=np.log(today[0])) ** 2
        assert c.sigma(list(today[:m + 1])) == pytest.approx(math.sqrt(rest * (t2[max(0, m - 89):].sum() / usual) ** S.G), rel=1e-9), m


def test_the_chance():
    m = S.Model(MODEL)
    assert set(m.curves) == {S.CURVE.get(u, u) for u in S.STOCKS} and all(c.n > 10 and c.r[0] > c.r[300] > 0 == c.r[389] for c in m.curves.values()) and m.close_day == "2026-12-24"
    assert m.beyond(0, 100, 0) == pytest.approx(0.5, abs=0.01) and m.beyond(-3, 100, 0) == pytest.approx(1 - m.beyond(3, 100, 0)) and 0.001 < m.beyond(3, 100, 0) < 0.01
    k = lambda f, lo, hi, u="aapl": {"f": f, "u": u, "lo": lo, "hi": hi}         # noqa: E731
    ch = lambda f, lo, hi, prev=None: m.chance(k(f, lo, hi), 100.0, 0.01, 60, prev)      # noqa: E731
    p, way = ch("cab", 97, None)
    assert p == pytest.approx(1 - m.beyond(math.log(100 / 97) / 0.01, 60, 0)) and way == 1 and ch("ud", None, None, 97) == (p, 1) and ch("ud", None, None) is None
    assert ch("cab", 103, None)[1] == -1 and ch("cab", 103, None)[0] < 0.01
    p, way = ch("wk", 97, 104)
    assert p == pytest.approx(ch("cab", 97, None)[0] - m.beyond(math.log(1.04) / 0.01, 60, 0)) and way == 1 and ch("wk", 103, 105)[1] == -1 and ch("wk", 95, 97)[1] == 1
    q, way = ch("hit", 104, 1)
    assert 0 < q < 0.02 and way == -1 and ch("hit", 96, -1)[1] == 1 and ch("hit", 100, 1)[0] == 1.0 and q > 1.5 * (1 - ch("wk", None, 104)[0])        # a touch is likelier than a close beyond


def test_prices_offers_and_results():
    c = S.Cfg()
    assert S.blend(100, 100.05, c) == (pytest.approx(100.025, abs=1e-4), 3e-4) and S.blend(100, 100.2, c) == (None, "gap") and S.blend(None, 100, c) == (100, 6e-4) and S.blend(None, None, c) == (None, "none")
    assert S.worth(0.997, 0.99, 0.05, c) and not S.worth(0.9954, 0.99, 0.05, c) and not S.worth(0.9949, 0.96, 0.05, c) and not S.worth(0.9999, 0.995, 0.05, c)
    a = [("0.99", "100"), ("0.97", "3.5"), ("0.995", "9")]
    assert S.offers(a, 0.998, 0.05, c) == ("main", [(0.97, 3.5), (0.99, 100.0)]) and S.offers(a, 0.9953, 0.05, c) == ("main", [(0.97, 3.5)]) and S.offers([], 0.998, 0.05, c) == (None, [])
    assert S.offers([("0.90", "5"), *a], 0.998, 0.05, c) == ("cheap", [(0.90, 5.0)]) and S.offers([("0.40", "5"), *a], 0.998, 0.05, c) == (None, [])
    r = lambda f, side, lo, hi, close=101.0, prev=100.0, h=103.0, w=99.0: S.payout({"f": f, "lo": lo, "hi": hi}, side, close, prev, h, w)                 # noqa: E731
    assert (r("ud", 0, None, None), r("ud", 1, None, None), r("ud", 0, None, None, prev=None)) == (1, 0, None)
    assert (r("cab", 1, 101, None), r("wk", 0, 100, 102), r("wk", 0, None, 101), r("hit", 1, 103, 1), r("hit", 1, 98, -1), r("cab", 0, 100, None, close=None)) == (1, 1, 0, 0, 1, None)


def position(k, pay=1.0, day=None, way=1, n=20, ask=0.98, **kw):
    cost = n * (ask + 0.05 * ask * (1 - ask))
    return {"cid": str(k), "g": "main", "t": float(k), "T": k + 3600.0, "day": day or f"d{k // 40}", "f": "cab", "u": f"u{k % 9}", "dir": way, "n": n, "cost": cost, "ask": ask, "rate": 0.05, "ch": 0.998, "pay": pay, "own": None,
            "off": [(ask, 30.0)], "q": "Will X?", "out": "Yes", **kw}


def test_exam_and_wallet():
    r = [position(k) for k in range(600)]
    assert S.exam(r[:300])[0] == "running" and S.exam(r[:500])[:3] == ("running", 500, 0) and S.exam(r)[0] == "running"                            # 13 days only
    r = [position(k, day=f"d{k // 30}") for k in range(1000)]
    assert S.exam(r) == ("passed", 500, 0, 17)
    r[7]["pay"] = r[8]["pay"] = r[9]["pay"] = 0.0
    assert S.exam(r)[:3] == ("passed", 1000, 3) and S.exam(r[:800])[:2] == ("running", 800)
    r[10]["pay"] = r[11]["pay"] = 0.0
    assert S.exam(r[:60])[:3] == ("failed", 60, 5)                                 # five: at once
    u, worst, n, days, left = S.wallet([position(0), position(1, way=-1), position(2, pay=None)], 300.0)
    x = 0.98 + 0.05 * 0.98 * 0.02
    assert n == 2 and days == 1 and left == 0 and u == pytest.approx(2 * 15 * (1 - x)) and worst == 0                                         # 5 % of $300 = 15 shares
    u, worst, n, days, left = S.wallet([position(k, pay=0.0, day="d") for k in range(20)], 300.0)
    assert n == 10 and worst == pytest.approx(-10 * 15 * x) and left == pytest.approx(10 * 15 * x)                                             # half of the wallet on one direction
    pos = {str(k): p for k, p in enumerate([position(0), position(1, pay=0.0, own=1), position(2, pay=None), position(3, f="mab"), position(4, g="cheap", ask=0.8)])}
    s = S.summarize(pos, 1e6)
    assert (s["exam_f"]["bought"], s["exam_f"]["lost"], s["month"]["closed"], s["cheap"]["closed"], s["own_wrong"], s["exam"]["n"]) == (3, 1, 1, 1, 1, 2)
    t = S.text(s, pos)
    assert "экзамен: идёт" in t and "ПРОИГРАЛА" in t and "[дешёвая]" in t


class World:
    """Gamma, two price sources, the books: Apple at 100 since yesterday's close, a market above 95 whose Yes is offered at 0.97"""

    def __init__(self, day, T):
        self.day, self.T, self.p, self.gap, self.asks, self.closed, self.calls, self.fail = day, T, 100.0, 0.0, {"a0": [["0.97", "8"], ["0.99", "50"]]}, {}, [], set()
        end = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T))
        self.m = [market("a", "$95", end=end), market("b", "$100", end=end), market("c", "$105", end=end)]

    def __call__(self, r):
        u = r.url.path
        body = json.loads(r.content) if r.content else None
        self.calls.append(u if u != "/info" else body["type"])
        if u in self.fail:
            return httpx.Response(500, text="no")
        if u == "/events/keyset":
            return httpx.Response(200, json={"events": [{"slug": "aapl-close-above-on-january-5-2030", "markets": self.m}], "next_cursor": None})
        if u == "/v1/info/tickers":
            return httpx.Response(200, json=[{"symbol": "AAPL-USD", "index_price": str(self.p), "timestamp": time.time() * 1000}])
        if u == "/info" and body["type"] == "metaAndAssetCtxs":
            return httpx.Response(200, json=[{"universe": [{"name": "xyz:AAPL"}]}, [{"oraclePx": str(self.p * math.exp(self.gap / 1e4))}]])
        if u == "/info":
            q = body["req"]
            x = walk(400, 5, 100.0, 2e-4) if q["coin"] == "xyz:AAPL" else []
            t0 = q["startTime"]
            return httpx.Response(200, json=[{"t": t0 + 60000 * i, "c": str(v), "h": str(v * 1.0001), "l": str(v * 0.9999)} for i, v in enumerate(x) if t0 + 60000 * i < q["endTime"]])
        if u == "/prices":
            return httpx.Response(200, json={x["token_id"]: {"SELL": min(self.asks[x["token_id"]])[0]} for x in body if self.asks.get(x["token_id"])})
        if u == "/books":
            return httpx.Response(200, json=[{"asset_id": x["token_id"], "asks": [{"price": p, "size": n} for p, n in self.asks.get(x["token_id"], [])], "bids": [{"price": "0.96", "size": "9"}]} for x in body])
        if u == "/markets":
            return httpx.Response(200, json=[{"conditionId": k, "closed": True, "outcomePrices": json.dumps(v)} for k, v in self.closed.items() if k in r.url.params.get_list("condition_ids")])
        raise AssertionError(u)


@pytest.fixture
def world(tmp_path, monkeypatch):
    R = runner()
    now = time.time()
    clock = {"o": now - 3 * 3600, "T": now + 3.5 * 3600}
    monkeypatch.setattr(S, "ny_day", lambda t: "2030-01-05")
    monkeypatch.setattr(S, "session", lambda d: (clock["o"], clock["T"]) if d == "2030-01-05" else (clock["o"] - 86400, clock["T"] - 86400))
    monkeypatch.setattr(S, "before", lambda d: "2030-01-04")
    monkeypatch.setattr(S, "traded", lambda d: True)
    monkeypatch.setattr(S, "STOCKS", {"aapl": S.STOCKS["aapl"]})
    c = S.Cfg(out_dir=str(tmp_path / "out"), model=MODEL, order_s=1.0)
    w = World("2030-01-05", int(clock["T"]))
    clock["T"] = float(w.T)
    clock["o"] = w.T - 390 * 60.0
    monkeypatch.setattr(R.Bot, "_sleep", lambda self, s: asyncio.sleep(0))
    return R, c, w, clock


def drive(w, bot, fn):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(w)) as cl:
            return await fn(cl)
    return asyncio.run(go())


def test_a_day_of_the_bot(world):
    R, c, w, clock = world
    b = R.Bot(c)
    drive(w, b, b.listing)
    assert [m["lo"] for m in b.mk.values()] == [95, 100, 105]
    drive(w, b, b.poll)
    m = int((time.time() - clock["o"]) // 60)
    assert sum(v is not None for v in b.bars["aapl"]) == m + 1 and b.prev["aapl"][0] == "2030-01-04" and 98 < b.prev["aapl"][1] < 102          # the missed morning and yesterday's close
    p = b.pos["0xa|main"]
    assert (p["n"], p["out"], p["ask"], p["dir"], p["depth"], p["day"]) == (20, "Yes", 0.982, 1, 58.0, "2030-01-05") and p["ch"] > 0.999 and p["cost"] == pytest.approx(8 * 0.97 + 12 * 0.99 + p["fee"])
    assert len(b.pos) == 1 and "/books" in w.calls and w.calls.count("candleSnapshot") == 2
    x = json.loads(open(os.path.join(c.out_dir, "buys.jsonl")).read())             # one line for the version with money (reports/174)
    assert read_buy(json.dumps(dict(x, tok="7"))) and [x[k] for k in ("ask", "cap", "tgt", "g", "s", "ev", "tok", "end")] == [0.97, 0.99, None, "main", 0, "aapl|2030-01-05|1", "a0", w.T]
    drive(w, b, b.poll)
    assert len(b.pos) == 1 and b.offer[("0xa", 0)]["polls"] == 2                 # one purchase a market; the offer is still counted
    w.asks["a0"], w.asks["c1"] = [["0.80", "7"], ["0.97", "100"]], [["0.98", "4"]]
    drive(w, b, b.poll)
    assert b.pos["0xa|cheap"]["n"] == 7 and "0xc|main" not in b.pos              # the cheap one goes apart; four shares are too few
    b.save()
    b2 = R.Bot(c)
    assert b2.pos == json.loads(json.dumps(b.pos)) and b2.bars == b.bars and b2.prev == b.prev
    k = {k: (x.n, x.r.copy()) for k, x in b2.model.curves.items()}
    clock["T"], clock["o"] = clock["T"] - 3.5 * 3600 - 30, clock["o"] - 3.5 * 3600 - 30       # the close was half a minute ago
    b2.bars["aapl"] = [100.0 + 0.1 * (i % 2) for i in range(389)] + [101.0]
    drive(w, b2, b2.poll)
    assert b2.ended == "2030-01-05" and b2.prev["aapl"] == ["2030-01-05", 101.0, 3.0] and b2.pos["0xa|main"]["own"] == 1
    assert b2.model.curves["aapl"].n == pytest.approx(k["aapl"][0] * 0.5 ** (1 / 15) + 1) and b2.model.curves["msft"].n == k["msft"][0]
    b3 = R.Bot(c)
    assert b3.model.curves["aapl"].n == b2.model.curves["aapl"].n                  # the new usual day survives a restart
    for p in b2.pos.values():
        p["T"] = time.time() - 1000
    drive(w, b2, b2.slow)
    assert b2.pos["0xa|main"]["pay"] is None
    w.closed["0xa"] = ["1", "0"]
    drive(w, b2, b2.slow)
    assert [p["pay"] for p in b2.pos.values()] == [1.0, 1.0]
    b2.save()
    d = json.load(open(os.path.join(c.out_dir, "status.json")))
    assert "ставок 1, закрыто 1 (проиграно 0)" in d["note"]
    rows = [json.loads(x)["k"] for f in os.listdir(os.path.join(c.out_dir, "rows")) if f.endswith(".jsonl") for x in open(os.path.join(c.out_dir, "rows", f))]
    assert sorted(set(rows)) == ["b", "d", "p"] and rows.count("b") == 2 and "own" in open(os.path.join(c.out_dir, "positions.csv")).readline()


def test_when_it_does_not_trade(world):
    R, c, w, clock = world

    def fresh(**kw):
        b = R.Bot(c)
        b.pos = {}
        drive(w, b, b.listing)
        for k, v in kw.items():
            setattr(w, k, v)
        drive(w, b, b.poll)
        return b
    assert len(fresh().pos) == 1
    assert not fresh(gap=12.0).pos and w.calls[-1] != "/books"                     # the two prices disagree
    b = fresh(gap=0.0, p=94.9)
    assert not b.pos                                                              # the other side of the level: nobody sells No
    b = fresh(p=200.0)
    assert not b.pos                                                              # twice yesterday's price: a split
    w.p = 100.0
    b = fresh()
    b.pos, b.moved["aapl"] = {}, time.time() - 400
    assert not b.likely(b.running(time.time()), time.time())                       # a frozen price
    b.moved["aapl"] = time.time()
    assert b.likely(b.running(time.time()), time.time())
    b.bars["aapl"][20:60] = [None] * 40
    assert not b.likely(b.running(time.time()), time.time())                       # too little known about today
    w.fail = {"/v1/info/tickers", "/info"}
    b = R.Bot(c)
    drive(w, b, b.listing)
    drive(w, b, b.poll)
    assert not b.pos and b.n["errors"] >= 2
    b.save()
    clock["o"] = time.time() + 7200
    clock["T"] = clock["o"] + 390 * 60
    w.fail, n = set(), len(w.calls)
    b = R.Bot(c)
    assert 0 < drive(w, b, b.poll) <= 60 and len(w.calls) == n                     # no session: no requests


def test_a_touch_market(world):
    R, c, w, clock = world
    end = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(w.T))
    ev = {"slug": "will-aapl-hit-week-of-january-5-2030", "markets": [market("u", "↑ $106", end=end), market("d", "↓ $94", end=end)]}
    b = R.Bot(c)
    b.mk = {m["cid"]: m for m in S.markets(ev, time.time())}
    w.asks = {"u1": [["0.98", "30"]], "d1": [["0.98", "30"]], "u0": [["0.98", "30"]]}
    drive(w, b, b.poll)
    assert set(b.pos) == {"0xu|main", "0xd|main"} and {p["out"] for p in b.pos.values()} == {"No"} and [p["dir"] for p in b.pos.values()] == [-1, 1]
    b.pos, b.hi["aapl"] = {}, 105.98                                              # today it was already two basis points under the level
    drive(w, b, b.poll)
    assert set(b.pos) == {"0xd|main"}
