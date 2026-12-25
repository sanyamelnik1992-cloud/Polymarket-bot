"""PAPER bot of the sudden dips in quiet markets (pmbot/dips.py, scripts/run_dips.py, reports/171)."""
import asyncio
import importlib.util
import json
import os
import time

import httpx
import pytest

from pmbot import dips as P
from pmbot.buys import read_buy

ROOT = os.path.join(os.path.dirname(__file__), "..")
DAY = 86400


def runner():
    s = importlib.util.spec_from_file_location("run_dips", os.path.join(ROOT, "scripts", "run_dips.py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def test_config(tmp_path):
    c = P.load_cfg(os.path.join(ROOT, "config", "dips.toml"))
    assert c == P.Cfg() and (c.drop, c.quiet, c.wait_s, c.expire_s, c.back, c.exit_h) == (0.20, 10, 60, 3600, 0.03, 24)
    for bad in ("mode = 'live'", "look_s = 1", "apart = 0", "fell = 0", "again_s = 0", "ends_s = 5", "small = 0.2", "small = 0.02", "drop = 0.01", "wait_s = 0", "back = 0.3", "min_shares = 1", "exit_h = 100"):
        p = tmp_path / "x.toml"
        p.write_text(bad)
        with pytest.raises(ValueError):
            P.load_cfg(str(p))


def test_the_families():
    f = {"which-bills-will-become-law-in-2026": "politics", "elon-musk-of-tweets-december-24": "tweets", "nvda-close-above-on-december-24-2026": "price", "mu-week-december-25-2026": "price", "bitcoin-price-on-december-3": "price",
         "will-xauusd-hit-week-of-december-21-2026": "price", "h100-average-rental-price-in-december-2026": "price", "government-shutdown-by": "politics", "which-cities-will-russia-enter-by-december-31": "geopolitics", "epstein-files-released-by": "other",
         "1-spotify-song-this-week-december-25": "culture", "will-ukraine-and-russia-sign": "geopolitics", "will-amd-amd-beat-q4-2026-quarterly-earnings": "earnings", "dota-2-winner": "esports", "fed-decision-in-january": "economy"}
    assert {k: P.fam(k) for k in f} == f


def event(now, slug="which-bills-pass", vol=5000, tags=("politics",), **kw):
    end = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 10 * DAY))
    m = {"id": "7", "conditionId": "0xa", "clobTokenIds": json.dumps(["y", "n"]), "outcomes": json.dumps(["Yes", "No"]), "question": "Will the bill pass?", "endDate": end, "acceptingOrders": True, "closed": False, "feeSchedule": {"rate": 0.05}, **kw}
    return {"id": "1", "slug": slug, "volume": vol, "tags": [{"slug": t} for t in tags], "markets": [m]}


def test_the_markets_of_an_event():
    now, c = time.time(), P.Cfg()
    m, = P.markets(event(now), c, now)
    assert (m["cid"], m["ev"], m["f"], m["toks"], m["fee"], m["outs"]) == ("0xa", "1", "politics", ["y", "n"], 0.05, ["Yes", "No"]) and abs(m["T"] - now - 10 * DAY) < 2
    soon = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 20 * 3600))
    for e in (event(now, vol=3e6), event(now, "nvda-close-above-on-december-24-2026"), event(now, "x", tags=("hit-price",)), event(now, closed=True), event(now, acceptingOrders=False), event(now, clobTokenIds="[]"), event(now, endDate=soon)):
        assert P.markets(e, c, now) == []


def tr(t, p, o=0, side="BUY", n=20, h=None):
    return {"timestamp": int(t), "price": p, "size": n, "outcome_index": o, "side": side, "transaction_hash": h or f"{t}{p}{o}{side}", "condition_id": "0xa"}


def test_the_signal():
    c, T = P.Cfg(), 1_000_000
    tp = P.Tape()
    assert tp.add([tr(T, 0.60), tr(T + 60, 0.44, 1), tr(T + 7300, 0.35)]) == [T, T + 60, T + 7300] and tp.add([tr(T, 0.60)]) == []       # an ask of Yes at 0.60; No bought at 0.44 = a bid of Yes at 0.56
    assert tp.value(T + 7300) == pytest.approx(0.58) and tp.dip(2, c) == (0, pytest.approx(0.58), 0.35) and tp.burst(T + 7300) == 1
    assert tp.value(T + 3600) == 0.60 and tp.value(T + 3599) is None                                                                  # an hour old, one of the two is enough
    tp.add([tr(T + 7400, 0.80, 0, "BUY"), tr(T + 7500, 0.80, 0, "SELL"), tr(T + 7600, 0.20, 1, "BUY", 4), tr(T + 7700, 0.21, 1)])
    d = [tp.dip(i, c) for i in range(len(tp.t))]
    assert d[3] is None and d[4] == (1, pytest.approx(0.42), pytest.approx(0.20)) and d[5] is None and d[6] == (1, pytest.approx(0.42), pytest.approx(0.21))      # who sells Yes at 0.80 gives No at 0.20; four shares are too few
    x = P.Tape()
    x.add([tr(T, 0.24), tr(T + 4000, 0.04), tr(T + 4001, 0.05)])
    assert x.dip(1, c) is None and x.dip(2, c) is None                              # under 5 cents; 19 cents under the value
    n = len(tp.t)
    tp.trim(T + 3 * 3600 + 200)
    assert len(tp.t) == n and tp.value(T + 7300) == pytest.approx(0.58)             # the last ask and bid of long ago stay
    tp.trim(T + 9 * 3600)
    assert len(tp.t) == 2 and tp.value(T + 9 * 3600) == pytest.approx((0.80 + 0.79) / 2) and len(tp.seen) == 0
    assert tp.above(0, T + 7300, 0.78, c) == [(T + 7400, 20)] and tp.above(0, T + 7400, 0.78, c) == [] and tp.above(1, T, 0.20, c) == [(T + 7700, 20)]


def test_offers_and_sales():
    c = P.Cfg()
    a = [("0.40", "30"), ("0.37", "3"), ("0.38", "4"), ("0.02", "9")]
    assert P.offers(a, 0.58, c) == [(0.37, 3.0), (0.38, 4.0)] and P.offers(a, 0.575, c) == [] and P.offers(a, 0.60, c)[-1] == (0.40, 30.0)
    assert P.target(0.58, c) == 0.55 and P.target(1.0, c) == 0.97
    usd, n = P.sell([("0.50", "10"), ("0.52", "4.5"), ("0.10", "99")], 12, 0.05)
    assert n == 12 and usd == pytest.approx(4 * 0.52 + 8 * 0.50 - 0.05 * (4 * 0.52 * 0.48 + 8 * 0.25))


def position(k, r=0.05, ev=None, day=None, g="quiet", left=0, **kw):
    t = (day if day is not None else k // 12) * DAY + k
    return {"cid": f"c{k}", "id": str(k), "ev": ev or f"e{k}", "f": "politics", "g": g, "s": 0, "out": "Yes", "q": "Will X?", "t": t, "t_out": t + DAY, "h_out": t + 2 * DAY, "n": 20, "cost": 7.0, "got": 7.0 + 20 * r, "held": 7.0 + 20 * r, "left": left, "hleft": left,
            "tleft": left, "taker": 7.0 + 10 * r, "k_out": t + 3600, "how": "target", "v": 0.6, "tg": 0.57, "burst": 2, "mid": 0.4, **kw}


def test_exam_and_wallet():
    r = [position(k, 0.20 if k % 3 else -0.20) for k in range(400)]
    m, t = P.stats(r[:200])
    assert m == pytest.approx(100 * (0.20 * 133 - 0.20 * 67) / 200) and 4 < t < 6
    assert P.exam(r[:150])[:2] == ("running", 150) and P.exam(r)[:2] == ("passed", 200) and P.exam([dict(p, t=p["t"] % DAY) for p in r])[0] != "passed"        # not within one day
    assert P.exam([position(k, -0.01) for k in range(100)])[:2] == ("failed", 100)
    assert P.exam([position(k, 0.10 if k % 2 else -0.09) for k in range(400)])[:2] == ("failed", 200)       # +0.5 cents: too little
    same = [position(k, 0.20 if (k // 10) % 3 else -0.20, ev=f"e{k // 10}") for k in range(200)]      # ten purchases of an event end the same way: they count as one
    assert P.stats(same)[0] > 5 and P.stats(same)[1] < 2 < P.stats([dict(p, ev=str(k), t=k * DAY) for k, p in enumerate(same)])[1] and P.exam(same)[0] == "running"
    usd, low, n, days = P.wallet([position(0), position(1, -0.35), position(2, left=5)], start=300, frac=0.03)
    assert n == 2 and usd == pytest.approx(20 * 0.05 - 20 * 0.35) and low == pytest.approx(-7.0) and 1 <= days < 1.1                           # 3 % of $300 = 25 shares, the paper bot got 20
    assert P.wallet([position(k, ev="e") for k in range(5)])[2] == 2                # two of an event at once
    pos = {str(k): p for k, p in enumerate([position(0), position(1, -0.35, how="bid"), position(2, left=20, got=0.0), position(3, g="loud")])}
    s = P.summarize(pos, 5e5)
    q = s["groups"]["quiet"]
    assert (q["bought"], q["closed"], q["lost"], q["target"], q["bid"], q["open"], q["usd"], q["open_mark"]) == (3, 2, 1, 1, 1, 1, -6.0, 1.0) and s["groups"]["loud"]["closed"] == 1 and s["fams"] == {"politics": [2, -15.0]}
    assert P.text(s, pos).count("идёт, закрыто") == 2 and "[новости]" in P.text(s, pos)              # an exam each: who is first, who comes after somebody
    pos = {str(k): position(k, 0.20 if k % 3 else -0.20, g="first") for k in range(220)}
    e = P.summarize(pos, 5e5)["exam"]
    assert (e["first"]["verdict"], e["first"]["n"], e["quiet"]["verdict"], e["quiet"]["n"]) == ("passed", 200, "running", 0)


class World:
    """Gamma, the feed of all trades, the trades of a market, the books"""

    def __init__(self, now):
        self.now, self.trades, self.books, self.closed, self.calls, self.fail, self.other = now, [], {}, {}, [], set(), []
        self.prices, self.next = {}, {}                                            # token -> (best bid, best ask); token -> the books of the next looks
        self.ev = [event(now)]

    def __call__(self, r):
        u, q = r.url.path, r.url.params
        self.calls.append(u + ("?condition" if q.get("condition") else ""))
        if u in self.fail:
            return httpx.Response(500, text="no")
        if u == "/events/keyset":
            assert q.get_list("exclude_tag_id") == [str(x) for x in P.EXCLUDE_TAGS]
            return httpx.Response(200, json={"events": self.ev, "next_cursor": None})
        if u == "/v2/trades":
            assert q["taker_only"] == "true"
            x = sorted(self.trades + ([] if q.get("condition") else self.other), key=lambda z: -z["timestamp"])
            i, n = int(q.get("cursor") or 0), int(q["limit"])
            more = i + n < len(x)
            return httpx.Response(200, json={"data": x[i:i + n], "pagination": {"has_more": more, "next_cursor": str(i + n) if more else None}})
        if u == "/prices":
            q, d = json.loads(r.content), {}
            assert len(q) <= 400
            for k in q:
                x = self.prices.get(k["token_id"], (0, 0))["BUY SELL".split().index(k["side"])]
                if x:
                    d.setdefault(k["token_id"], {})[k["side"]] = str(x)
            self.asked = q
            return httpx.Response(200, json=d)
        if u == "/books":
            for k in json.loads(r.content):
                if self.next.get(k["token_id"]):
                    self.books[k["token_id"]] = self.next[k["token_id"]].pop(0)
            return httpx.Response(200, json=[{"asset_id": k["token_id"], **self.books[k["token_id"]]} for k in json.loads(r.content) if k["token_id"] in self.books])
        if u == "/markets":
            return httpx.Response(200, json=[{"conditionId": k, "closed": True, "outcomePrices": json.dumps(v), "closedTime": None} for k, v in self.closed.items() if k in q.get_list("condition_ids")])
        raise AssertionError(u)


def book(bids, asks):
    f = lambda x: [{"price": str(p), "size": str(n)} for p, n in x]             # noqa: E731
    return {"bids": f(bids), "asks": f(asks)}


@pytest.fixture
def world(tmp_path, monkeypatch):
    R = runner()
    monkeypatch.setattr(R.Bot, "_sleep", lambda self, s: asyncio.sleep(0))
    clock = {"now": time.time()}

    class T:
        def __getattr__(self, k):
            return getattr(time, k)

        def time(self):
            return clock["now"]
    monkeypatch.setattr(R, "time", T())
    monkeypatch.setattr(R.base, "time", T())
    w = World(clock["now"])
    c = P.Cfg(out_dir=str(tmp_path / "out"))
    b = R.Bot(c)

    def go(fn, *a):
        async def f():
            async with httpx.AsyncClient(transport=httpx.MockTransport(w)) as cl:
                return await fn(cl, *a)
        return asyncio.run(f())
    return R, c, w, clock, b, go


def half_hour(b, go, clock):
    """The best prices are looked at for half an hour (and once more)."""
    for _ in range(4):
        go(b.look)
        clock["now"] += 600


def rows(c, k=None):
    d = os.path.join(c.out_dir, "rows")
    x = [json.loads(z) for f in sorted(os.listdir(d)) for z in open(os.path.join(d, f))]
    return [z for z in x if k is None or z["k"] == k]


def test_a_purchase_and_the_sale_at_our_price(world):
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    go(b.poll)
    assert w.calls == []                                                           # no list yet
    go(b.listing)
    w.trades = [tr(t - 9000, 0.60), tr(t - 8000, 0.56, 0, "SELL"), tr(t - 20, 0.35)]
    w.other = [dict(tr(t - 5, 0.5), condition_id="0xsport", transaction_hash=str(k)) for k in range(30)]
    w.books["y"] = book([(0.30, 50)], [(0.36, 8), (0.38, 100), (0.45, 9)])
    go(b.poll)
    s, = rows(c, "s")
    assert (s["v"], s["a0"], s["g"], s["burst"], s["out"]) == (0.58, 0.35, "quiet", 1, "Yes") and not b.pos and len(rows(c, "f")) == 1         # not within the first minute
    clock["now"] += 50
    go(b.poll)
    p, = b.pos.values()
    assert (p["n"], p["ask"], p["tg"], p["spread"], p["g"]) == (50, 0.36, 0.55, 0.06, "quiet") and p["cost"] == pytest.approx(8 * 0.36 + 42 * 0.38 + 0.05 * (8 * 0.36 * 0.64 + 42 * 0.38 * 0.62))
    x = json.loads(open(os.path.join(c.out_dir, "buys.jsonl")).read())             # one line for the version with money (reports/184)
    assert read_buy(json.dumps(dict(x, tok="7"))) and [x[k] for k in ("ask", "cap", "tgt", "g", "s", "out", "tok", "rate", "nr", "t", "bid", "ap")] == [0.36, 0.38, 0.53, "quiet", 0, "Yes", "y", 0.05, False, round(clock["now"], 3), 0.30, 0.04]
    w.trades.append(tr(clock["now"] + 5, 0.34))                                   # cheap again: we already hold it
    clock["now"] += 45
    go(b.poll)
    assert len(b.pos) == 1 and not b.sig and w.calls.count("/v2/trades?condition") == 1
    w.trades += [tr(clock["now"] + 5, 0.56, 0, "BUY", 30), tr(clock["now"] + 6, 0.60, 0, "SELL", 30), tr(clock["now"] + 7, 0.55, 0, "BUY", 30)]      # only the first is a buyer above our 0.55
    clock["now"] += 60
    go(b.poll)
    go(b.slow)
    assert (p["left"], p["hleft"], p["got"]) == (20, 20, pytest.approx(30 * 0.55)) and p["how"] == "target"
    go(b.slow)
    assert p["left"] == 20                                                         # a trade counts once
    b.save()
    b2 = R.Bot(c)
    assert b2.pos == json.loads(json.dumps(b.pos)) and b2.free == b.free and b2.last == b.last
    w.trades.append(tr(clock["now"] + 5, 0.70, 0, "BUY", 500))
    w.books["y"] = book([(0.54, 30), (0.53, 15), (0.52, 99)], [(0.57, 8)])         # the third result sells to every bid of 0.53 and more
    clock["now"] += 60
    go(b2.listing)
    go(b2.poll)
    go(b2.slow)
    q, = b2.pos.values()
    assert (q["left"], q["hleft"], q["got"], q["held"]) == (0, 0, pytest.approx(27.5), pytest.approx(27.5)) and q["t_out"] == int(clock["now"] - 60) + 5
    assert q["tleft"] == 5 and q["taker"] == pytest.approx(30 * 0.54 + 15 * 0.53 - 0.05 * (30 * 0.54 * 0.46 + 15 * 0.53 * 0.47)) and b2.open() == [q]
    go(b2.slow)                                                                    # (the book of this test is not used up)
    assert q["tleft"] == 0 and not b2.open() and P.summarize(b2.pos, clock["now"])["groups"]["quiet"]["taker"]["closed"] == 1
    b2.save()
    d = json.load(open(os.path.join(c.out_dir, "status.json")))
    assert "первым: куплено 0, закрыто 0; вслед: куплено 1, закрыто 1 (+" in d["note"] and "quiet" in open(os.path.join(c.out_dir, "positions.csv")).read()
    w.trades.append(tr(clock["now"] + 3700, 0.30))                                 # after the end of the purchase a new signal counts; the value is now that of the last trades
    clock["now"] += 3710
    go(b2.poll)
    assert len(rows(c, "s")) == 2 and [x["a"] for x in rows(c, "o")] == ["got", "held"] * 2 + ["taker"] * 2


def test_no_buyer_then_the_bids_after_a_day(world):
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    go(b.listing)
    w.trades = [tr(t - 9000, 0.40, 1), tr(t - 300, 0.15, 1)]                       # No bought at 0.40, now at 0.15: the side is No
    w.books["n"] = book([(0.10, 50)], [(0.18, 20)])
    b.last = t - 400
    go(b.poll)
    p, = b.pos.values()
    assert (p["out"], p["n"], p["tg"], p["ask"]) == ("No", 20, 0.37, 0.18)
    for h, bids, asks, left in ((2, [(0.30, 50)], [(0.33, 9)], 20), (25, [(0.20, 50)], [(0.33, 9)], 20), (26, [(0.28, 3), (0.25, 9), (0.10, 99)], [(0.33, 9)], 8), (27, [(0.28, 4)], [(0.33, 9)], 8), (73, [(0.20, 50)], [(0.60, 9)], 0)):
        clock["now"] = t + h * 3600
        w.books["n"] = book(bids, asks)
        go(b.slow)
        assert p["left"] == left, h                                                # before a day; the spread too wide; at most 5 cents under the best bid; four of eight shares wait; 72 h: at any spread
    assert p["hleft"] == 20 and p["how"] == "bid" and p["h1"] == p["mid"] - p["mid"] + 0.315 and p["h24"] == 0.265
    assert p["got"] == pytest.approx(3 * 0.28 + 9 * 0.25 + 8 * 0.20 - 0.05 * (3 * 0.28 * 0.72 + 9 * 0.25 * 0.75 + 8 * 0.2 * 0.8), abs=1e-4)
    assert (p["taker"], p["tleft"], p["k_out"]) == (p["got"], 0, p["t_out"])        # nobody bid 0.35 or more: the third result went the same way
    w.closed["0xa"] = ["0", "1"]
    clock["now"] += 3600
    go(b.slow)
    assert p["hleft"] == 0 and p["held"] == 20.0 and not b.open()                  # the second result: kept until the payout


def test_what_is_not_bought(world):
    R, c, w, clock, b, go = world
    c.small = 0
    t = int(clock["now"])
    go(b.listing)
    w.trades = [tr(t - 9000, 0.60)] + [tr(t - 60 * k, 0.60) for k in range(1, 11)] + [tr(t - 5, 0.35)]
    w.books["y"] = book([(0.30, 50)], [(0.41, 100)])
    b.last = t - 60
    go(b.poll)
    assert rows(c, "s")[0]["g"] == "loud"                                          # eleven trades in the last hour
    clock["now"] += 90
    go(b.poll)
    assert not b.pos and b.sig                                                     # nothing far enough under the value
    clock["now"] += 3700
    go(b.poll)
    assert not b.sig and rows(c, "x")[0]["best"] == 0.41
    w.trades.append(tr(clock["now"], 0.20))
    clock["now"] += 90
    go(b.poll)
    assert len(rows(c, "s")) == 1                                                  # the side rests for a day after a signal
    b.free.clear()
    b.pos = {str(k): position(k, ev="1", left=20, seen=0, tok="z", tg=0.9) for k in range(2)}
    w.trades.append(tr(clock["now"], 0.10))                                        # the value is 0.35 now
    w.books["y"] = book([(0.08, 50)], [(0.10, 100)])
    clock["now"] += 90
    go(b.poll)
    assert len(rows(c, "s")) == 2 and len(rows(c, "k")) == 1 and len(b.pos) == 2 and not b.sig                  # two purchases of this event are open


def test_small_dips_stay_apart(world):
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    go(b.listing)
    w.trades = [tr(t - 9000, 0.60), tr(t - 300, 0.45)]                             # 15 cents under
    w.books["y"] = book([(0.40, 50)], [(0.46, 20), (0.52, 90)])
    b.last = t - 400
    go(b.poll)
    p, = b.pos.values()
    assert (p["g"], p["n"], p["ask"], p["tg"]) == ("small", 20, 0.46, 0.57) and [k.count("|small") for k in b.free] == [1] and rows(c, "s")[0]["g"] == "small"
    w.trades.append(tr(clock["now"] + 5, 0.38))                                    # now 22 cents: the rule of the exam buys, whatever the small ones did
    w.books["y"] = book([(0.33, 50)], [(0.39, 30)])
    for _ in range(3):
        clock["now"] += 45
        go(b.poll)
    q = [x for x in b.pos.values() if x["g"] == "quiet"]
    assert len(b.pos) == 2 and len(q) == 1 and (q[0]["n"], q[0]["ask"]) == (30, 0.39) and [x["g"] for x in rows(c, "s")] == ["small", "quiet"]
    w.trades += [tr(clock["now"] + 5, 0.36), tr(clock["now"] + 6, 0.47)]           # both sides of the bot are taken
    clock["now"] += 45
    go(b.poll)
    assert len(rows(c, "s")) == 2
    b.save()
    s = json.load(open(os.path.join(c.out_dir, "summary.json")))
    assert (s["groups"]["quiet"]["bought"], s["groups"]["small"]["bought"], s["exam"]["quiet"]["n"]) == (1, 1, 0) and "[10-20 ц]" in open(os.path.join(c.out_dir, "summary.txt")).read()


def test_a_small_dip_after_news_is_nothing(world):
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    go(b.listing)
    w.trades = [tr(t - 9000, 0.60)] + [tr(t - 60 * k, 0.60) for k in range(1, 11)] + [tr(t - 5, 0.45)]
    b.last = t - 60
    go(b.poll)
    assert b.tape and not b.sig and not b.free


def test_being_first(world):
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    w.trades = [tr(t - 9000, 0.60), tr(t - 8000, 0.56, 0, "SELL")]
    w.prices["y"] = (0.50, 0.55)
    go(b.look)
    go(b.listing)
    go(b.look)
    assert "/prices" not in w.calls                                                # the value is not known yet
    go(b.fill)
    assert b.fair("0xa", t)[0] == pytest.approx(0.58) and b.fair("0xa", t)[1] == pytest.approx(0.04) and len(rows(c, "z")) == 1
    go(b.look)
    assert not b.offered and b.low == {("0xa", 0): [clock["now"], 0.55, None, clock["now"]], ("0xa", 1): [clock["now"], 0.50, None, clock["now"]]}
    half_hour(b, go, clock)
    assert not b.offered and b.lowest(("0xa", 0), clock["now"]) == 0.55
    w.prices["y"] = (0.30, 0.35)                                                   # the ask falls 20 cents, nobody has bought
    w.next["y"] = [book([(0.30, 50)], [(0.35, 30), (0.37, 20), (0.45, 9)]), book([(0.31, 5)], [(0.35, 10), (0.37, 25), (0.38, 1)])]
    go(b.look)
    p, = b.pos.values()
    assert (p["g"], p["s"], p["n"], p["ask"], p["v"], p["tg"], p["bid"]) == ("first", 0, 30, 0.35, 0.58, 0.55, 0.31)                 # only what stood in both books
    assert p["cost"] == pytest.approx(10 * 0.35 + 20 * 0.37 + 0.05 * (10 * 0.35 * 0.65 + 20 * 0.37 * 0.63)) and not b.jobs and not b.trying
    for _ in range(3):
        clock["now"] += 10
        go(b.look)
    x, = rows(c, "a")
    assert len(b.pos) == 1 and b.n["offers"] == 1 and (x["fell"], x["ap"], x["n"]) == (0.2, pytest.approx(0.04), 30)                 # we hold the side
    w.trades.append(tr(clock["now"] - 3, 0.36))                                    # now somebody else buys: a signal of its own, and we had seen the offer 27 s before
    w.books["y"] = book([(0.30, 50)], [(0.37, 9)])
    go(b.poll)
    assert rows(c, "s")[0]["seen"] in (26, 27) and rows(c, "s")[0]["g"] == "quiet" and not rows(c, "e")
    clock["now"] += 61
    w.prices["y"] = (0.50, 0.55)
    go(b.look)
    e, = rows(c, "e")
    assert (e["stood"], e["low"], e["v"], e["fell"], e["s"]) == (30, 0.35, 0.58, 0.2, 0)
    go(b.poll)
    assert sorted(x["g"] for x in b.pos.values()) == ["first", "quiet"]
    w.trades.append(tr(clock["now"] + 5, 0.70, 0, "BUY", 500))
    w.books["y"] = book([(0.53, 99)], [(0.60, 9)])
    clock["now"] += 900
    go(b.look)
    go(b.poll)
    go(b.slow)
    assert not b.open() and p["how"] == "target" and p["got"] == pytest.approx(30 * 0.55) and not b.offered


def test_the_other_side_and_small_ones_first(world):
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    w.trades = [tr(t - 9000, 0.60), tr(t - 8000, 0.56, 0, "SELL")]
    go(b.listing)
    go(b.fill)
    w.prices["y"] = (0, 0.70)                                                      # nobody bids: No is not for sale; for No somebody bids 0.30
    half_hour(b, go, clock)
    assert (b.lowest(("0xa", 0), clock["now"]), b.lowest(("0xa", 1), clock["now"])) == (0.70, 1.0)
    w.prices["y"] = (0.73, 0.90)                                                   # somebody bids 0.73 for Yes: No costs 0.27, its value is 0.42
    w.books["n"] = book([(0.10, 9)], [(0.27, 40)])
    go(b.look)
    p, = b.pos.values()
    assert (p["g"], p["out"], p["n"], p["tg"], p["tok"], p["b0"]) == ("first10", "No", 40, 0.39, "n", 0.3)
    w.prices["y"] = (0.80, 0.90)                                                   # and now 0.80: the deep group buys too
    w.books["n"] = book([(0.10, 9)], [(0.20, 12)])
    clock["now"] += 10
    go(b.look)
    assert sorted(x["g"] for x in b.pos.values()) == ["first", "first10"] and b.n["offers"] == 1


def test_when_not_to_be_first(world):
    R, c, w, clock, b, go = world
    go(b.listing)
    dip, quiet = (0.30, 0.35), (0.50, 0.55)
    w.books["y"] = book([(0.30, 50)], [(0.35, 30)])
    two = lambda t: [tr(t - 9000, 0.60), tr(t - 8000, 0.56, 0, "SELL")]          # noqa: E731

    def start(trades, before, *more):
        """a new market with these trades; half an hour of the prices `before`, a look at each of `more`, then the dip"""
        for x in (b.tape, b.val, b.low, b.offered, b.pos, b.free):
            x.clear()
        b.mk["0xa"]["T"] = int(clock["now"]) + 90 * 86400
        w.trades = trades(int(clock["now"]))
        go(b.fill)
        w.prices["y"] = before
        half_hour(b, go, clock)
        for q in (*more, dip):
            w.prices["y"] = q
            go(b.look)
            clock["now"] += 10
        return [x["g"] for x in b.pos.values()]
    assert start(two, dip) == [] and b.offered[("0xa", 0)][4] is None              # it stood there when we came
    assert start(two, (0.30, 0.44)) == [] and b.offered[("0xa", 0)][4] is None     # an offer already
    assert start(two, quiet) == ["first"]
    assert start(two, quiet, (0.50, 0.41)) == ["first10", "first"]                 # it falls in two steps
    assert start(two, quiet, (0.50, 0.49), (0.50, 0.455), (0.50, 0.44)) == ["first10", "first"] and b.offered[("0xa", 0)][4] == 0.49         # 9 cents under the value is no offer yet
    assert start(two, quiet, *[(0.50, 0.44)] * 15) == ["first10"] and b.offered[("0xa", 0)][4] == 0.55           # it has stood at 0.44 for more than two minutes: only 9 cents more
    assert start(two, quiet, *[(0.50, 0.46)] * 15) == ["first10", "first"]         # ... eleven
    low = lambda t: [tr(t - 9000, 0.60), tr(t - 8000, 0.50, 0, "SELL")]          # noqa: E731
    assert start(low, (0.36, 0.46)) == ["first"] and next(iter(b.pos.values()))["b0"] == 0.36                   # 20 cents under 0.55, eleven of them just now
    assert start(low, (0.35, 0.46)) == ["first"] and start(low, (0.34, 0.46)) == ["firstx"]                     # nobody was ready to pay 0.35 before: is it really worth 0.55?
    assert start(low, (0, 0.46)) == ["firstx"] and rows(c, "a")[-1]["b0"] == 0
    assert start(lambda t: two(t) + [tr(t - 60 * k, 0.60) for k in range(1, 11)], quiet) == []                  # news
    assert start(lambda t: [tr(t - 600, 0.60)], quiet) == start(lambda t: [], quiet) == []                      # nothing that is an hour old
    n = len(rows(c, "a"))
    assert start(lambda t: [tr(t - 9000, 0.75), tr(t - 8000, 0.41, 0, "SELL")], quiet) == ["firstx"]            # the two old trades lie 34 cents apart
    assert start(lambda t: [tr(t - 9000, 0.60)], quiet) == ["firstx"] and len(rows(c, "a")) == n + 2            # one of the two is missing
    w.next["y"] = [w.books["y"], book([(0.30, 50)], [(0.35, 4), (0.45, 9)])]       # almost gone a second later
    assert start(two, quiet) == [] and rows(c, "a")[-1]["n"] == 0
    w.books["y"] = book([(0.30, 50)], [(0.35, 30)])
    go(b.look)
    assert not b.pos and len(rows(c, "a")) == n + 3                                # tried again half a minute later
    clock["now"] += 30
    go(b.look)
    assert [x["g"] for x in b.pos.values()] == ["first"] and len(rows(c, "a")) == n + 4
    b.free.clear()
    b.pos = {str(k): position(k, ev="1", left=20, seen=0, tok="z", tg=0.9, g="first") for k in range(2)}
    clock["now"] += 10
    go(b.look)
    assert len(b.pos) == 2 and len(rows(c, "k")) == 1                              # two open ones of the event
    b.pos.clear()
    b.free.clear()
    b.mk["0xa"]["T"] = int(clock["now"]) + 23 * 3600
    n = w.calls.count("/prices")
    go(b.look)
    assert w.calls.count("/prices") == n                                           # the last day


def test_a_book_that_flickers_is_no_dip(world):
    """Market makers take their quotes away and bring them back: what was offered as cheaply in the last half hour is nothing new."""
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    w.trades = [tr(t - 9000, 0.60), tr(t - 8000, 0.56, 0, "SELL")]
    w.books["y"] = book([(0.30, 50)], [(0.35, 30)])
    go(b.listing)
    go(b.fill)

    def look(q, wait=10):
        w.prices["y"] = q
        go(b.look)
        clock["now"] += wait
    cheap, away = (0.30, 0.35), (0.40, 0.90)
    look(cheap)                                                                    # it stood there when we came
    for _ in range(70):                                                            # ... and for 35 minutes it goes away for a moment, again and again
        look(away)
        look(cheap, 20)
    assert not b.pos and b.lowest(("0xa", 0), clock["now"]) == 0.35 and b.n["offers"] >= 1
    for _ in range(130):                                                           # now it is gone for good
        look(away, 30)
    assert b.lowest(("0xa", 0), clock["now"]) == 0.90 and not b.offered
    clock["now"] += 700                                                            # we were blind for some minutes: we do not know what happened meanwhile
    look(cheap)
    assert not b.pos and b.offered[("0xa", 0)][4] is None
    for _ in range(130):
        look(away, 30)
    look(cheap)
    p, = b.pos.values()
    assert p["g"] == "first" and p["fell"] == pytest.approx(0.55)


def test_what_is_asked_and_how_often(world):
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    w.trades = [tr(t - 9000, 0.02), tr(t - 8000, 0.01, 0, "SELL")]
    go(b.listing)
    go(b.fill)

    def minute():
        """the sides asked in each of six looks"""
        out = []
        for _ in range(6):
            w.asked = []
            go(b.look)
            clock["now"] += 10
            out.append(" ".join(x["side"] for x in w.asked))
        return out
    assert minute() == ["SELL BUY"] + [""] * 5 and minute() == ["SELL BUY"] + [""] * 5                         # at the end: once a minute
    for v, sides in ((0.10, "BUY"), (0.16, "SELL BUY"), (0.80, "SELL BUY"), (0.90, "SELL")):                   # the sides that can be a dip; once a minute both: the bids tell what they were worth
        w.trades = [tr(t - 9000, v), tr(t - 8000, v, 0, "SELL")]
        b.tape.clear()
        b.val.clear()
        go(b.fill)
        assert minute() == ["SELL BUY"] + [sides] * 5
    w.fail = {"/prices"}
    b.low.clear()
    go(b.look)
    assert not b.low and not b.offered                                            # no answer is not an empty book


def test_the_trades_survive_a_restart(world):
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    w.trades = [tr(t - 9000, 0.60), tr(t - 8000, 0.56, 0, "SELL"), tr(t - 30, 0.55)]
    go(b.listing)
    go(b.fill)
    b.save()
    assert not os.path.exists(os.path.join(c.out_dir, "tapes.json"))               # every ten minutes and at the end
    b.stop.set()
    b.save()
    b2 = R.Bot(c)
    assert b2.tape["0xa"].dump() == b.tape["0xa"].dump() and b2.last == b.last
    go(b2.listing)
    n = len(w.calls)
    go(b2.poll)
    assert len(b2.tape["0xa"].t) == 3 and "/v2/trades?condition" not in w.calls[n:]                   # read twice, counted once
    clock["now"] += 1300
    assert not R.Bot(c).tape                                                       # the feed does not reach back so far: read again


def test_holes_and_failures(world):
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    go(b.listing)
    w.trades = [tr(t - 9000, 0.60), tr(t - 10, 0.55)]
    go(b.poll)
    assert b.last == t - 10 and list(b.tape) == ["0xa"]
    w.fail = {"/v2/trades"}
    clock["now"] += 45
    go(b.poll)
    assert b.last == t - 10 and b.n["errors"] == 1                                 # the next round asks again from there
    w.fail = set()
    w.other = [dict(tr(t + 5 + k // 1000, 0.5), condition_id="0xsport", transaction_hash=str(k)) for k in range(R.PAGES * 1000 + 3000)]
    clock["now"] += 45
    go(b.poll)
    assert b.n["holes"] == 1 and not b.tape                                        # too much for one round: the tapes start over
    w.fail = {"/events/keyset"}
    assert go(b.listing) is False and len(b.mk) == 1


def test_a_cut_list_is_not_believed_at_once(world):
    R, c, w, clock, b, go = world
    go(b.listing)
    ev, w.ev = w.ev, []
    for _ in range(3):
        assert go(b.listing) is False and list(b.mk) == ["0xa"]                    # asked again five minutes later each time
    w.ev = ev
    assert go(b.listing) and b.cut == 0
    w.ev = []
    assert [go(b.listing) for _ in range(4)] == [False, False, False, True] and not b.mk and b.cut == 0         # so it is really over


def test_an_exchange_that_stands_still(world):
    """After an hour of empty books nothing that comes back is a fall."""
    R, c, w, clock, b, go = world
    t = int(clock["now"])
    w.trades = [tr(t - 9000, 0.60), tr(t - 8000, 0.56, 0, "SELL")]
    w.books["y"] = book([(0.30, 50)], [(0.35, 30)])
    go(b.listing)
    go(b.fill)
    w.prices["y"] = (0.30, 0.35)                                                   # it stands there when we come
    half_hour(b, go, clock)
    assert b.lowest(("0xa", 0), clock["now"]) == 0.35
    w.prices.clear()
    half_hour(b, go, clock)
    half_hour(b, go, clock)
    assert not b.low                                                               # no prices at all
    w.prices["y"] = (0.30, 0.35)
    go(b.look)
    assert not b.pos and b.offered[("0xa", 0)][4] is None


def test_unit_file_registration_and_export(tmp_path):
    svc = open(os.path.join(ROOT, "deploy", "pmbot-dips.service")).read()
    assert "scripts/run_dips.py config/dips.toml" in svc and "--live" not in svc and "\nEnvironmentFile" not in svc
    src = "".join(open(os.path.join(ROOT, *f)).read() for f in (("scripts", "run_dips.py"), ("scripts", "run_dates.py"), ("pmbot", "dips.py"), ("pmbot", "dates.py")))
    assert "PRIVATE" not in src and "py_clob" not in src and "place_" not in src and "environ" not in src and "proxy_wallet" not in src       # it cannot trade, it does not look at wallets
    from pmbot import notify, ops
    assert "pmbot-dips" in ops.RESEARCH_UNITS and "pmbot-dips" in notify.BOTS and ops.STATUS_FILES["pmbot-dips"] == "data/dips/status.json"
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    for k in ("START_ONCE", "AUTOSTART"):
        assert "pmbot-dips" in inst.split(f'\n{k}="')[1].split('"')[0].split()
    up = open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    for f in ("pmbot/dips.py", "pmbot/dates.py", "scripts/run_dips.py", "scripts/run_dates.py", "config/dips.toml", "deploy/pmbot-dips.service"):
        assert f in up.split("reports/171")[1].split("\nfi")[0] and os.path.exists(os.path.join(ROOT, f))
    s = importlib.util.spec_from_file_location("research_export", os.path.join(ROOT, "scripts", "research_export.py"))
    ex = importlib.util.module_from_spec(s)
    s.loader.exec_module(ex)
    d = tmp_path / "data" / "dips" / "rows"
    d.mkdir(parents=True)
    (d / "2026-12-27.jsonl.gz").write_bytes(b"x")
    (d / "2026-12-28.jsonl").write_bytes(b"x")
    for f in ("summary.txt", "positions.csv", "state.json"):
        (tmp_path / "data" / "dips" / f).write_text("a")
    assert ex.main(str(tmp_path / "data"), str(tmp_path / "out")) == 3
    assert sorted(os.path.relpath(os.path.join(r, f), tmp_path / "out") for r, _, fs in os.walk(tmp_path / "out") for f in fs) == ["dips/positions.csv", "dips/rows/2026-12-27.jsonl.gz", "dips/summary.txt"]
