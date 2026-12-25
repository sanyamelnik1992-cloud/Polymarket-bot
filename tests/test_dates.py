"""PAPER bot of the questions with a date (pmbot/dates.py, scripts/run_dates.py, reports/169)."""
import asyncio
import datetime as dt
import importlib.util
import json
import os
import time

import httpx
import pytest

from pmbot import dates as D
from pmbot.buys import read_buy

ROOT = os.path.join(os.path.dirname(__file__), "..")
DAY = 86400


def runner():
    s = importlib.util.spec_from_file_location("run_dates", os.path.join(ROOT, "scripts", "run_dates.py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def utc(*a):
    return dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp()


def test_config(tmp_path):
    c = D.load_cfg(os.path.join(ROOT, "config", "dates.toml"))
    assert (c.lo, c.hi, c.before, c.target, c.days_from, c.days_to, c.wait_s, c.min_shares) == (0.65, 0.85, 0.90, 0.93, 3, 75, 60, 5)
    for bad in ("mode = 'live'", "lo = 0.95", "wait_s = 0", "target = 1.0", "min_shares = 1"):
        p = tmp_path / "x.toml"
        p.write_text(bad)
        with pytest.raises(ValueError):
            D.load_cfg(str(p))


def test_the_date_of_a_question():
    end = utc(2026, 12, 31, 12)
    day = lambda q, e=end: time.strftime("%Y-%m-%d %H:%M", time.gmtime(D.deadline(q, e)[0]))        # noqa: E731
    assert day("Will X happen by December 31?") == "2027-01-01 04:59"             # the end of the day in New York, winter
    assert day("Will X happen by July 15, 2026?") == "2026-07-16 03:59"           # summer time
    assert day("Will X happen before January 15?", utc(2027, 1, 14)) == "2027-01-15 04:59"            # "before" = the day before
    assert day("Will X happen in January?", utc(2027, 1, 31)) == "2027-02-01 04:59" and day("Will X happen in 2026?") == "2027-01-01 04:59"
    assert day("X between December 26 and January 2?", utc(2027, 1, 2)) == "2027-01-03 04:59"
    assert day("Will X happen by the summit?") == "2026-12-31 12:00"              # nothing to read: the exchange's date


def test_which_questions_and_which_side():
    assert [D.form(q) for q in ("Will X resign by December 31?", "X out before 2027?", "Will X visit Y in January?", "Will the truce hold through January 31?", "Will X win?")] == ["by", "by", "in", "through", None]
    assert not D.inverted("Will X resign by December 31?", "by") and D.inverted("Will the truce hold through January 31?", "through") and D.inverted("Will X not IPO by December 31, 2026?", "by")
    k = lambda q, tags=(): D.klass(q, "", list(tags))                             # noqa: E731
    assert k("Will X resign by December 31?") == "event" and k("Will X join Y by February 1?", ["nba"]) == "sport"
    assert k("Will Bitcoin hit $200k by December 31?") == "price" and k("Will Elon post 200-219 tweets by Friday?") == "posts" and k("Will CPI rise in December?") == "econ"
    assert k("Will Trump say \"deal\" by Friday?") == "mention" and k("Will X win the Senate seat by 2027?") == "election" and k("Which show is top on Netflix this week?") == "rank"
    assert D.theme("Israel strikes Iran by December 31, 2026?") == D.theme("Israel strikes Iran before Jan 15?") == "israel strikes iran"


def event(now, *questions, vol=5000, tags=("politics",)):
    """an event as Gamma gives it; the dates of its questions are `days` from now"""
    ms = []
    for i, (q, days) in enumerate(questions):
        end = time.gmtime(now + days * DAY)
        ms.append({"id": str(100 + i), "conditionId": f"0xc{i}", "slug": f"q{i}", "question": q.format(d=time.strftime("%B %d, %Y", end)), "outcomes": '["Yes", "No"]', "clobTokenIds": json.dumps([f"y{i}", f"n{i}"]),
                   "endDate": time.strftime("%Y-%m-%dT%H:%M:%SZ", end), "volumeNum": 900, "acceptingOrders": True, "closed": False, "feeSchedule": {"rate": 0.05}})
    return {"slug": "e", "title": "Will X resign by ...?", "volume": vol, "tags": [{"slug": t} for t in tags], "markets": ms}


def test_the_questions_of_an_event():
    now = time.time()
    e = event(now, ("Will X resign by {d}?", 20), ("Will X resign by {d}?", 1), ("Will X resign by {d}?", 200), ("Will the truce hold through {d}?", 30), ("Will X hit $5 by {d}?", 30))
    c = D.Cfg()
    f = D.family(e, c, now)
    assert [(m["tok"], m["s"], m["fee"], m["topic"], m["theme"]) for m in f] == [("n0", 1, 0.05, "uspol", "resign"), ("y3", 0, 0.05, "uspol", "resign")]       # too soon, too late and prices are left out
    assert D.family({**e, "volume": 100}, c, now) == []
    e["markets"][0]["closed"], e["markets"][3]["volumeNum"] = True, 50
    assert D.family(e, c, now) == []


def trade(t, p, o=1, side="BUY", n=20):
    return {"timestamp": t, "price": p, "outcome_index": o, "side": side, "size": n}


def test_the_signal():
    c, tp = D.Cfg(), D.Tape(1)
    T = 1_000_000
    assert tp.add([trade(T - DAY - 100, 0.07, o=0), trade(T, 0.80), trade(T - 30, 0.79, side="SELL")]) == 3         # Yes at 0.07 = No at 0.93
    assert tp.p == [0.93, 0.79, 0.80] and tp.b == [False, False, True] and tp.add([trade(T, 0.80)]) == 0               # an old trade is not taken twice
    assert D.armed(tp, c, T + 59) is None and D.armed(tp, c, T + 61) == (T, 0.80) and D.armed(tp, c, T + 6 * 3600 + 1) is None
    assert tp.day_before(T - 1) == 0.93 and D.Tape(1).day_before(T) is None
    for bad in ([trade(T, 0.80, n=4)], [trade(T, 0.85)], [trade(T, 0.64)], [trade(T, 0.80, side="SELL")], [trade(T, 0.20, o=0)]):       # too small, out of the band, a sale of S, a purchase of the event
        x = D.Tape(1)
        x.add([trade(T - DAY - 100, 0.93)] + bad)
        assert D.armed(x, c, T + 61) is None
    x = D.Tape(1)
    x.add([trade(T - DAY - 100, 0.89), trade(T, 0.80)])
    assert D.armed(x, c, T + 61) is None                                          # not certain enough the day before
    x = D.Tape(1)
    x.add([trade(T - DAY - 2000, 0.95), trade(T - 1000, 0.21, o=0, side="SELL")])
    assert D.armed(x, c, T) == (T - 1000, 0.79)                                   # somebody sold the event at 0.21 = bought S at 0.79
    x.add([trade(T + 500, 0.93), trade(T + 600, 0.94, n=3), trade(T + 700, 0.94, side="SELL"), trade(T + 900, 0.94)])
    assert D.sold_at_target(x, c, T) == T + 900 and D.sold_at_target(x, c, T + 900) is None


def test_the_offers():
    c = D.Cfg()
    a = [("0.84", "10"), ("0.80", "3.9"), ("0.85", "500")]
    assert D.offers(a, c) == [(0.80, 3.9), (0.84, 10.0)] and D.take(D.offers(a, c), 50) == [(0.80, 3), (0.84, 10)] and D.take([(0.8, 30), (0.81, 30)], 50) == [(0.8, 30), (0.81, 20)]
    assert D.offers([(0.60, 5), (0.70, 50)], c) == [] == D.offers([(0.80, 4)], c) == D.offers([], c) == D.offers([(0.86, 50)], c)


def position(k, got, t=0.0, group="trade", **kw):
    return {"id": str(k), "group": group, "t": t + k * DAY, "t_out": t + (k + 5) * DAY, "n": 20, "cost": 16.0, "got": got, "how": "sold", "theme": f"t{k}", "topic": f"p{k % 5}", "s": 1, "q": "Will X?", "day": 0.93, **kw}


def test_exam_and_wallet():
    win, bad = 18.6, 0.0                                                          # sold at 0.93 / lost
    r = [position(k, bad if k % 12 == 0 else win) for k in range(100)]            # 9 lost
    assert D.exam(r[:50])[0] == "running" and D.exam(r) == ("running", 100, 9, pytest.approx(100 * (91 * 0.13 - 9 * 0.8) / 100))
    r[0]["got"] = win
    assert D.exam(r)[0] == "passed"
    assert D.exam([position(k, bad if k < 13 else win) for k in range(60)])[:3] == ("failed", 60, 13)                 # thirteen losses: at once
    long = [position(k, bad if k % 12 == 0 else win) for k in range(200)]
    assert D.exam(long)[:3] == ("passed", 200, 17) and D.exam([position(k, bad if k % 9 == 0 else win) for k in range(200)])[0] == "failed"
    assert D.exam([position(0, bad)] + [{**position(k, None)} for k in range(1, 120)])[:3] == ("running", 1, 1)
    u, low, n, days = D.wallet([position(k, win) for k in range(10)])
    assert n == 10 and days == 14 and low == 0 and 10 * 18 * 0.13 - 0.01 <= u <= 10 * 20 * 0.13 + 0.01               # 5 % of $300 = 18 shares, a little more later
    u, low, n, _ = D.wallet([position(0, bad), position(1, win, theme="t0"), position(2, win)])
    assert n == 2 and low == pytest.approx(-14.4)                                 # one open position a theme


class World:
    """Gamma, the books and the public trades of one invented question."""

    def __init__(self, now):
        self.now, self.ask, self.bid, self.trades, self.done, self.fail = now, [["0.80", "30"], ["0.84", "100"]], "0.70", [trade(int(now - DAY - 500), 0.95)], None, set()
        self.calls = []
        self.ev = [event(now, ("Will X resign by {d}?", 20), ("Will Y resign by {d}?", 30))]

    def __call__(self, r):
        u = r.url.path
        self.calls.append(u)
        if u in self.fail:
            return httpx.Response(500, text="no")
        if u == "/events/keyset":
            return httpx.Response(200, json={"events": self.ev, "next_cursor": None})
        if u == "/prices":
            q = json.loads(r.content)
            out = {}
            for x in q:
                p = (self.ask[0][0] if self.ask else None) if x["side"] == "SELL" else self.bid
                if x["token_id"] != "n0":
                    p = "0.97"
                if p is not None:
                    out.setdefault(x["token_id"], {})[x["side"]] = p
            return httpx.Response(200, json=out)
        if u == "/books":
            return httpx.Response(200, json=[{"asset_id": x["token_id"], "asks": [{"price": p, "size": n} for p, n in self.ask], "bids": [{"price": self.bid, "size": "50"}]} for x in json.loads(r.content)])
        if u == "/v2/trades":
            assert "wallet" not in str(r.url)
            return httpx.Response(200, json={"data": sorted(self.trades, key=lambda x: -x["timestamp"]), "pagination": {"has_more": False}})
        if u == "/markets":
            m = {"id": "100", "closed": self.done is not None, "outcomePrices": json.dumps(self.done), "closedTime": "2030-01-01 10:00:00+00"}
            return httpx.Response(200, json=[m] if self.done else [])
        raise AssertionError(u)


def rows(d, k):
    return [x for f in os.listdir(os.path.join(d, "rows")) for x in map(json.loads, open(os.path.join(d, "rows", f))) if x["k"] == k]


def test_a_purchase_and_a_sale(tmp_path):
    mod, now = runner(), time.time()
    c, w = D.Cfg(out_dir=str(tmp_path / "d")), World(now)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(w)) as cl:
            b = mod.Bot(c)
            assert await b.listing(cl) and set(b.mk) == {"100", "101"}
            await b.poll(cl)                                                      # in the band, 0.95 a day ago, nobody bought yet
            assert b.n["band"] == 1 and b.n["cand"] == 1 and not b.pos and len(rows(c.out_dir, "c")) == 1
            w.trades.append(trade(int(now - 100), 0.80))                          # somebody buys No at 0.80
            await b.poll(cl)
            p = b.pos["100|trade"]
            assert set(b.pos) == {"100|trade"} and (p["n"], p["day"], p["signal"], p["ask"], p["s"]) == (50, 0.95, 0.80, 0.80, 1)
            assert p["cost"] == pytest.approx(30 * 0.80 + 20 * 0.84 + 0.05 * (30 * 0.16 + 20 * 0.84 * 0.16)) and p["bid"] == 0.70
            x = json.loads((tmp_path / "d" / "buys.jsonl").read_text())           # one line for the version with money (reports/174)
            assert read_buy(json.dumps(dict(x, tok="7"))) and [x[z] for z in ("ask", "cap", "tgt", "g", "s", "out", "tok", "ev", "id")] == [0.80, 0.8499, 0.93, "trade", 1, "No", "n0", p["theme"], "100|trade"]
            await b.poll(cl)
            assert len(b.pos) == 1                                                # once a question
            b.mk["100"]["seen"] = now - 61                                        # an ask that stands for a minute: the group "book"
            await b.poll(cl)
            assert set(b.pos) == {"100|trade", "100|book"}
            p["t"] -= 4000
            w.bid = "0.92"
            await b.poll(cl)
            assert p["h1"] == 0.92 and "got" not in p and len(rows(c.out_dir, "m")) == 1
            w.trades.append(trade(int(now - 50), 0.94))
            await b.slow(cl)                                                      # a trade above our ask: sold (bought by the paper bot 4000 s before)
            assert p["how"] == "sold" and p["got"] == pytest.approx(46.5) and b.pos["100|book"].get("got") is None
            w.bid = "0.93"
            await b.poll(cl)                                                      # somebody bids our price: the other one is sold as well
            assert b.pos["100|book"]["how"] == "sold"
            b.save()
            b.f.close()
    asyncio.run(go())
    s = json.loads((tmp_path / "d" / "summary.json").read_text())
    assert s["groups"]["trade"]["closed"] == 1 and s["exam"] == {"verdict": "running", "n": 1, "lost": 0, "cents": s["groups"]["trade"]["cents"]}
    t = (tmp_path / "d" / "summary.txt").read_text()
    assert "куплено 1, закрыто 1, проиграно 0, продано по цели 1" in t and "50 x No по" in t and "экзамен: идёт" in t
    assert "вопросов 2, куплено 1" in json.loads((tmp_path / "d" / "status.json").read_text())["note"]
    assert (tmp_path / "d" / "positions.csv").read_text().count("\n") == 3
    again = mod.Bot(c)
    assert set(again.pos) == {"100|trade", "100|book"} and not again.held("100")   # a restart knows what it had


@pytest.mark.parametrize("done, got", [(["0", "1"], 50.0), (["1", "0"], 0.0), (["0.5", "0.5"], 25.0)])
def test_the_payout(tmp_path, done, got):
    mod, now = runner(), time.time()
    c, w = D.Cfg(out_dir=str(tmp_path / "d")), World(now)
    w.trades.append(trade(int(now - 100), 0.80))

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(w)) as cl:
            b = mod.Bot(c)
            await b.listing(cl)
            await b.poll(cl)
            b.tape.clear()                                                        # as after a restart
            await b.slow(cl)
            assert not D.closed(b.pos["100|trade"])
            w.done = done
            await b.slow(cl)
            assert b.pos["100|trade"]["how"] == "paid" and b.pos["100|trade"]["got"] == got
            assert D.lost(b.pos["100|trade"]) == (got == 0.0 or got == 25.0)
            b.save()
            b.f.close()
    asyncio.run(go())


def test_what_fails_changes_nothing(tmp_path, monkeypatch):
    mod, now = runner(), time.time()
    c, w = D.Cfg(out_dir=str(tmp_path / "d")), World(now)
    w.trades.append(trade(int(now - 100), 0.80))

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(w)) as cl:
            b = mod.Bot(c)

            async def quick(s):
                await asyncio.sleep(0)
            monkeypatch.setattr(b, "_sleep", quick)
            await b.listing(cl)
            w.fail = {"/events/keyset"}
            assert await b.listing(cl) is False and len(b.mk) == 2                # the old list stays
            w.fail, ev, w.ev = set(), w.ev, []
            assert [await b.listing(cl) for _ in range(3)] == [False] * 3 and len(b.mk) == 2 and b.cut == 3      # a cut answer ...
            w.ev = ev
            assert await b.listing(cl) and len(b.mk) == 2 and b.cut == 0
            w.fail = {"/v2/trades"}
            await b.poll(cl)
            assert not b.pos and b.n["cand"] == 0                                 # no trades, no signal
            w.fail = {"/books"}
            await b.poll(cl)
            assert not b.pos and b.n["cand"] == 1
            w.fail = {"/prices"}
            t = b.polled
            await b.poll(cl)
            assert b.polled == t and b.n["errors"] >= 3
            w.fail, w.ask = set(), []
            await b.poll(cl)
            assert not b.pos
            w.ask = [["0.40", "10"], ["0.80", "50"]]                              # fallen through the band
            await b.poll(cl)
            assert not b.pos
            w.ask = [["0.80", "50"]]
            await b.poll(cl)
            assert "100|trade" in b.pos
            if b.f:
                b.f.close()
    asyncio.run(go())


def test_the_files_of_old_days_are_packed(tmp_path):
    mod = runner()
    b = mod.Bot(D.Cfg(out_dir=str(tmp_path)))
    (tmp_path / "rows" / "2026-01-01.jsonl").write_text('{"k":"c"}\n')
    b.row("c", id="1")
    b.f.close()
    assert sorted(os.listdir(tmp_path / "rows"))[0] == "2026-01-01.jsonl.gz" and len(os.listdir(tmp_path / "rows")) == 2


def test_unit_file_registration_and_export(tmp_path):
    svc = open(os.path.join(ROOT, "deploy", "pmbot-dates.service")).read()
    assert "scripts/run_dates.py config/dates.toml" in svc and "--live" not in svc and "\nEnvironmentFile" not in svc
    src = open(os.path.join(ROOT, "scripts", "run_dates.py")).read() + open(os.path.join(ROOT, "pmbot", "dates.py")).read()
    assert "PRIVATE" not in src and "py_clob" not in src and "place_" not in src and "environ" not in src and "proxyWallet" not in src       # it cannot trade
    from pmbot import notify, ops
    assert "pmbot-dates" in ops.RESEARCH_UNITS and "pmbot-dates" in notify.BOTS and ops.STATUS_FILES["pmbot-dates"] == "data/dates/status.json"
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    for k in ("START_ONCE", "AUTOSTART"):
        assert "pmbot-dates" in inst.split(f'\n{k}="')[1].split('"')[0].split()
    up = open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    for f in ("pmbot/dates.py", "scripts/run_dates.py", "config/dates.toml", "deploy/pmbot-dates.service"):
        assert f in up and os.path.exists(os.path.join(ROOT, f))
    s = importlib.util.spec_from_file_location("research_export", os.path.join(ROOT, "scripts", "research_export.py"))
    ex = importlib.util.module_from_spec(s)
    s.loader.exec_module(ex)
    d = tmp_path / "data" / "dates" / "rows"
    d.mkdir(parents=True)
    (d / "2026-12-27.jsonl.gz").write_bytes(b"x")
    (d / "2026-12-28.jsonl").write_bytes(b"x")
    for f in ("summary.txt", "positions.csv", "state.json"):
        (tmp_path / "data" / "dates" / f).write_text("a")
    assert ex.main(str(tmp_path / "data"), str(tmp_path / "out")) == 3
    assert sorted(os.path.relpath(os.path.join(r, f), tmp_path / "out") for r, _, fs in os.walk(tmp_path / "out") for f in fs) == ["dates/positions.csv", "dates/rows/2026-12-27.jsonl.gz", "dates/summary.txt"]
