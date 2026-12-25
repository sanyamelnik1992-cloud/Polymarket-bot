"""reports/172: the paper logger of the soccer totals that are almost decided (pmbot/soccer.py, scripts/run_soccer.py)."""
import asyncio
import gzip
import importlib.util
import json
import os
import time

import httpx
import pytest

from pmbot import hoops as H
from pmbot import soccer as S

ROOT = os.path.join(os.path.dirname(__file__), "..")
MODEL = os.path.join(ROOT, "config", "soccer_model.npz")
TOML = os.path.join(ROOT, "config", "soccer.toml")


def runner():
    spec = importlib.util.spec_from_file_location("run_soccer", os.path.join(ROOT, "scripts", "run_soccer.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------------------------------------------- the rule
def test_the_config_loads_and_bad_ones_are_refused(tmp_path):
    c = S.load_cfg(TOML)
    assert c.rules == S.Cfg().rules == H.Cfg().rules == [[0.98, 0.01, 0.90, 0.985], [0.99, 0.005, 0.95, 0.995]]        # frozen on 25 Dec 2026
    assert (c.wait_s, c.wait_max_s, c.max_drop, c.min_shares, c.decided, c.min_games) == (60, 900, 0.02, 5, 0.9999, 4) and c.exec_ms >= 1300
    for bad in ("exec_ms = 300", "rules = [[0.5, 0.01, 0.9, 0.98]]", "rules = []", "shares = 1", "espn_every_s = 1", "mode = 'live'", "wait_s = 0", "wait_s = 900", "max_drop = 0.5",
                "hot = 0.99", "decided = 0.985", "from_min = 62"):
        p = tmp_path / "x.toml"
        p.write_text(bad)
        with pytest.raises((ValueError, TypeError)):
            S.load_cfg(str(p))


def test_the_chance_model():
    m = S.GoalModel(MODEL)
    u = lambda line, goals, minute, lead=1, d=0.1, men=0: m.under(line, goals, minute, lead, d, men)          # noqa: E731
    # the numbers of the study: the file is intact and the code is the same
    assert u(3.5, 2, 40) == pytest.approx(0.9637, abs=1e-4) and u(2.5, 2, 40) == pytest.approx(0.7406, abs=1e-4) and u(4.5, 2, 30) == pytest.approx(0.9813, abs=1e-4)
    assert u(4.5, 1, 20) == pytest.approx(0.9905, abs=1e-4)
    assert u(3.5, 2, 10) < u(3.5, 2, 25) < u(3.5, 2, 40) < u(3.5, 2, 48) < 1                     # less time, fewer goals
    assert u(2.5, 2, 30) < u(3.5, 2, 30) < u(4.5, 2, 30) < u(5.5, 2, 30)
    assert u(2.5, 3, 45) == 0.0                                                                  # the line is passed
    assert u(3.5, 2, 30, men=1) != u(3.5, 2, 30) and u(3.5, 2, 30, lead=0, d=1.0) < u(3.5, 2, 30, lead=0, d=0.0)    # a much stronger side scores more
    assert u(3.5, 2, 30.2) == u(3.5, 2, 30.0) and u(3.5, 2, 30, d=0.12) == u(3.5, 2, 30, d=0.08)    # rounded as in the study
    assert m.more(45.0, 0, 0.0, 0).sum() == pytest.approx(1)


def test_the_strengths_of_the_teams():
    r = S.Ratings(MODEL)
    assert len(r.base) > 6000 and r.get(-5) == (1500.0, 0) and r.pair(-5, -6) == (0.15, 0)       # unknown teams: only the home advantage
    a, b = list(r.base)[:2]
    (x, n), (y, k) = r.get(a), r.get(b)
    d = r.pair(a, b)[0]
    r.result(a, b, 3, 0)
    assert r.get(a)[0] > x and r.get(b)[0] < y and r.get(a)[1] == n + 1 and r.get(b)[1] == k + 1 and r.pair(a, b)[0] > d
    assert r.get(a)[0] - x == pytest.approx(y - r.get(b)[0], abs=0.02)                            # what one gains the other loses
    again = S.Ratings(MODEL, json.loads(json.dumps(r.since)))                                    # the state file keeps it (its keys are text)
    assert again.get(a) == r.get(a) and again.get(b) == r.get(b)


def test_a_fitting_offer_a_minute_before():
    c = S.Cfg()
    w = lambda seen, now, best: S.waited(seen, now, best, c)                                     # noqa: E731
    assert not w([], 100, 0.97) and not w([(50, 0.97)], 100, 0.97)                               # nothing seen; seen 50 s ago only
    assert w([(40, 0.97)], 100, 0.97) and w([(40, 0.97), (99, 0.96)], 100, 0.96)
    assert not w([(40, 0.97)], 1000, 0.97)                                                       # 16 minutes ago is too long
    assert w([(40, 0.97)], 100, 0.95) and not w([(40, 0.97)], 100, 0.94)                         # it fell by 3 cents: a goal we have not heard of?
    assert not w([(10, 0.94), (40, 0.97)], 100, 0.94) and w([(10, 0.97), (40, 0.94)], 100, 0.94)     # the last one of a minute ago counts


# ---------------------------------------------------------------------------------------------------------------- the two sources
T0 = 1798297200                                                 # a kick-off


def total(line, toks, **kw):
    return {"sportsMarketType": "totals", "question": f"Burton Albion FC vs. Sheffield Wednesday FC: O/U {line:g}", "outcomes": '["Over", "Under"]', "line": line, "clobTokenIds": json.dumps(toks),
            "conditionId": f"0x{int(line * 10):02d}", "volumeNum": 9, "feeSchedule": {"rate": 0.05}, "secondsDelay": 1, **kw}


def gamma_event(start=T0, **kw):
    teams = [{"name": "Sheffield Wednesday FC", "alias": "Sheffield Wednesday", "ordering": "away"}, {"name": "Burton Albion FC", "alias": "Burton Albion", "ordering": "home"}]
    return {"slug": "el1-bur-shw-2026-12-26-more-markets", "id": "901", "gameId": 7517, "parentEventId": 900, "startTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start)), "teams": teams,
            "markets": [total(2.5, ["251", "252"]), total(3.5, ["351", "352"]), total(4.5, ["451", "452"]), total(5.5, ["551", "552"]),
                        {"sportsMarketType": "spreads", "question": "Spread: Burton Albion FC (-1.5)", "outcomes": '["Burton Albion FC", "Sheffield Wednesday FC"]', "clobTokenIds": '["9", "8"]'}], **kw}


def espn_event(home=0, away=0, disp="0'", per=0, name="STATUS_SCHEDULED", st="pre", done=False, red=(), t=T0, i="77", clock=0.0, hn="Burton Albion", an="Sheffield Wednesday"):
    def side(n, k, g, tid):
        return {"homeAway": k, "score": str(g), "team": {"id": str(tid), "displayName": n, "shortDisplayName": n.split()[0], "location": n}}
    status = {"clock": clock, "displayClock": disp, "period": per, "type": {"name": name, "state": st, "completed": done}}
    return {"id": i, "date": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(t)), "status": status,
            "competitions": [{"competitors": [side(hn, "home", home, 361), side(an, "away", away, 362)], "status": status, "details": [{"redCard": True, "team": {"id": str(x)}} for x in red]}]}


def test_the_games_and_totals_of_the_exchange():
    ev = gamma_event()
    ev["markets"] += [total(1.5, ["1", "2"], closed=True), {**total(6.5, ["1", "2"]), "line": 5.5}, total(7, ["1", "2"]), total(8.5, ["1", "2"], sportsMarketType="soccer_team_totals"),
                      total(8.5, ["1", "2"], acceptingOrders=False), total(8.5, ["1", "2"], outcomes='["Under", "Over"]')]
    other = {**gamma_event(), "slug": "el1-bur-shw-2026-12-26-halftime-result"}
    g = S.games_of([ev, other, {"slug": "will-england-win", "markets": []}, {**ev, "slug": "el1-a-b-2026-12-26", "teams": []}])
    assert list(g) == ["el1-bur-shw-2026-12-26"]
    g = g["el1-bur-shw-2026-12-26"]
    assert (g["lg"], g["ev"], g["start"], g["teams"][0][0]) == ("el1", ev["slug"], T0, "Burton Albion FC")        # the home side first
    assert g["ids"] == ["g7517", "e901", "e900"]
    assert [(x["line"], x["toks"], x["fee"]) for x in g["legs"]] == [(2.5, ["251", "252"], 0.05), (3.5, ["351", "352"], 0.05), (4.5, ["451", "452"], 0.05), (5.5, ["551", "552"], 0.05)]
    assert S.goals_of("2-1") == 3 and S.goals_of(" 0 - 0 ") == 0 and S.goals_of(None) is None and S.goals_of("HT") is None


def test_the_score_of_espn():
    e, = S.board({"events": [espn_event(2, 1, "67'", 2, "STATUS_SECOND_HALF", "in", red=(362, 362, 361)), {"id": "1", "competitions": []}]})
    assert (e["home"], e["away"], e["hr"], e["ar"], e["hid"], e["done"], e["t"]) == (2, 1, 1, 2, 361, False, T0) and S.second_half(e)
    for name, per in (("STATUS_HALFTIME", 2), ("STATUS_FIRST_HALF", 1), ("STATUS_END_OF_REGULATION", 2), ("STATUS_SUSPENDED", 2), ("STATUS_OVERTIME", 3)):
        assert not S.second_half({**e, "name": name, "per": per})
    assert not S.second_half({**e, "st": "post"})
    assert [S.shown_minute(x) for x in ("46'", "67'", "90'+3'", "90'", "45'+2'", "", None, "HT")] == [1, 22, 48, 45, 2, None, None, None]


def test_the_same_game_is_found_on_espn():
    g = S.games_of([gamma_event()])["el1-bur-shw-2026-12-26"]
    ok = espn_event()
    b = lambda *ev: S.board({"events": list(ev)})                                                # noqa: E731
    others = [espn_event(i="1", hn="Burton Albion", an="Exeter City"), espn_event(i="2", hn="Sheffield United", an="Leeds United"), espn_event(i="3", t=T0 + 7200)]
    assert S.match(g, b(*others, ok))["id"] == "77"
    assert S.match(g, b(*others)) is None and S.match(g, []) is None
    assert S.match(g, b(espn_event(hn="Sheffield Wednesday", an="Burton Albion")))["id"] == "77"         # the sides may be told the other way round
    assert S.match(g, b(ok, espn_event(i="78"))) is None                                         # two alike: not certain
    assert S.match({**g, "teams": [["Étoile FC", None], ["Union SC", None]]}, b(espn_event(hn="Etoile", an="Union"))) is not None


# ---------------------------------------------------------------------------------------------------------------- the bot
def cfg(tmp_path, **kw):
    c = S.load_cfg(TOML)
    c.out_dir, c.model, c.exec_ms, c.retry_s = str(tmp_path / "soccer"), MODEL, 40, 0.05         # (load_cfg refuses such an exec_ms: only for the test)
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def book(tok, bids, asks):
    return {"event_type": "book", "asset_id": tok, "bids": [{"price": str(p), "size": str(s)} for p, s in bids], "asks": [{"price": str(p), "size": str(s)} for p, s in asks]}


def rows(c, k):
    d = os.path.join(c.out_dir, "games")
    out = []
    for f in sorted(os.listdir(d)):
        o = gzip.open if f.endswith(".gz") else open
        out += [json.loads(x) for x in o(os.path.join(d, f), "rt")]
    return [r for r in out if r["k"] == k]


class Clock:
    """time.time() of the runner and of the module, moved by hand (asyncio keeps its own clock)."""

    def __init__(self, monkeypatch, mod):
        self.t = float(T0)
        fake = type("T", (), {"time": lambda _=None: self.t, "strftime": staticmethod(time.strftime), "gmtime": staticmethod(time.gmtime)})
        monkeypatch.setattr(mod, "time", fake)
        monkeypatch.setattr(mod.RH, "time", fake)


SLUG = "el1-bur-shw-2026-12-26"


def start(mod, c, clock):
    """A bot with the one game, an hour into it: half-time, 1-1, everything matched."""
    bot = mod.Bot(c)
    ev = gamma_event()
    g = S.games_of([ev])[SLUG]
    bot.lines[SLUG] = g.pop("legs")
    bot.games[SLUG] = g
    clock.t = T0 + 10
    bot.watch()
    say = lambda dt, *a, **k: (setattr(clock, "t", T0 + dt), bot.on_board(S.board({"events": [espn_event(*a, **k)]}), clock.t))          # noqa: E731
    say(30, 0, 0, "1'", 1, "STATUS_FIRST_HALF", "in")
    say(1200, 1, 0, "20'", 1, "STATUS_FIRST_HALF", "in")
    say(2000, 1, 1, "34'", 1, "STATUS_FIRST_HALF", "in")
    say(2880, 1, 1, "45'+3'", 1, "STATUS_HALFTIME", "in")
    return bot, bot.live[SLUG], say


def second(minute, home=1, away=1, **k):
    """ESPN's answer in the given minute of the second half."""
    return (home, away, f"{45 + minute}'" if minute <= 45 else f"90'+{minute - 45}'", 2, "STATUS_SECOND_HALF", "in"), k


def test_a_total_is_bought_when_the_offer_was_there_a_minute_before(tmp_path, monkeypatch):
    mod = runner()
    monkeypatch.setattr(mod.RH, "RACE_S", (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    clock = Clock(monkeypatch, mod)
    c = cfg(tmp_path, exec_ms=0)

    async def go():
        bot, L, say = start(mod, c, clock)
        assert L.espn[0] == "77" and L.strength[1] > 200 and bot.chance(L.legs["0x45"], L)[2] == "not the second half"
        for t in (2890, 2980, 3070, 3160, 3250, 3340, 3430, 3520, 3610, 3700, 3790):              # half-time
            say(t, 1, 1, "45'+3'", 1, "STATUS_HALFTIME", "in")
        for m in range(1, 30):
            a, k = second(m)
            say(3800 + 60 * (m - 1), *a, **k)
        assert L.start2 == T0 + 3800 and L.minute == 28.0                                        # counted from the moment we saw it start
        assert {leg.line: leg.hot for leg in L.legs.values()} == {2.5: None, 3.5: None, 4.5: 1, 5.5: 1}      # 2 goals: only the lines far enough away are heard
        side, ch, x = bot.chance(L.legs["0x45"], L)
        assert side == 1 and 0.97 < ch < 0.985 and x["goals"] == 2 and x["minute"] == 28.0
        side, ch, x = bot.chance(L.legs["0x55"], L)
        assert side == 1 and 0.99 < ch < 0.9999
        bot.on_book(book("552", [(0.97, 50)], [(0.98, 30), (0.999, 900)]))                       # the first fitting offer: only written down
        await asyncio.sleep(0)
        assert not bot.pos and len(L.legs["0x55"].seen[1]) == 1
        a, k = second(30)
        say(3800 + 60 * 29, *a, **k)                                                             # a minute later it still stands there
        for _ in range(4000):                                                                    # not a fixed time: a busy server must not fail a test
            if bot.pos.get(f"{SLUG}|total", {}).get("n"):
                break
            await asyncio.sleep(0.003)
        p = bot.pos[f"{SLUG}|total"]
        assert (p["n"], p["side"], p["team"], p["line"], p["kind"], p["minute"], p["goals"]) == (30, 1, "Under", 5.5, "total", 29.0, 2)
        assert p["cost"] == pytest.approx(30 * (0.98 + 0.05 * 0.98 * 0.02), abs=1e-4)
        clock.t += 10
        bot.on_book(book("452", [(0.90, 50)], [(0.92, 500)]))                                    # another line of the same game: one bet a game
        clock.t += 70
        bot.on_book(book("452", [(0.90, 50)], [(0.92, 400)]))
        await asyncio.sleep(0.01)
        assert len(bot.pos) == 1 and p["n"] == 30 and p["cid"] == "0x55"
        # the end: what we hold is followed, the delays are measured, the result comes from the exchange's event
        for m in range(32, 50):
            a, k = second(m)
            say(3800 + 60 * (m - 1), *a, **k)
        say(3800 + 60 * 50, 1, 1, "90'+4'", 2, "STATUS_FULL_TIME", "post", done=True)
        assert L.final_t and L.legs["0x55"].hot == 1 and L.legs["0x45"].hot is None and len(bot.due) == 1
        assert bot.chance(L.legs["0x55"], L)[0] is None
        assert "77" in bot.seen and bot.ratings.get(361)[1] == S.Ratings(MODEL).get(361)[1] + 1          # the result went into the strengths, once
        n = dict(bot.ratings.since)
        say(3800 + 60 * 51, 1, 1, "90'+4'", 2, "STATUS_FULL_TIME", "post", done=True)
        assert bot.ratings.since == n
        bot.save()
        return bot
    bot = asyncio.run(go())
    bot.f.close()
    o, m, s = rows(c, "o"), rows(c, "m"), rows(c, "s")
    assert len(o) == 1 and o[0]["ask"] == 0.98 and o[0]["ch"] > 0.99 and o[0]["minute"] == 29.0 and m[0]["found"] == "77" and any(r["name"] == "STATUS_HALFTIME" for r in s)
    st = json.loads((tmp_path / "soccer" / "state.json").read_text())
    assert set(st) == {"games", "pos", "elo", "seen", "lag"} and st["seen"] == {"77": T0}
    head = (tmp_path / "soccer" / "positions.csv").read_text().split("\n")
    assert head[0].startswith("slug,lg,line,day,t,side,team") and head[1].startswith(f"{SLUG},el1,5.5,2026-12-26")
    again = mod.Bot(c)                                                                           # a restart keeps the bets and the strengths
    assert again.pos == bot.pos and again.ratings.since == bot.ratings.since and again.seen == bot.seen


def test_a_price_that_fell_or_a_goal_unknown_to_espn_is_left_alone(tmp_path, monkeypatch):
    mod = runner()
    clock = Clock(monkeypatch, mod)
    c = cfg(tmp_path)

    async def go():
        bot, L, say = start(mod, c, clock)
        t2 = 3800
        say(t2 - 20, 1, 1, "45'+3'", 1, "STATUS_HALFTIME", "in")
        for m in range(1, 30):
            a, k = second(m)
            say(t2 + 60 * (m - 1), *a, **k)
        leg = L.legs["0x55"]
        bot.on_book(book("552", [(0.97, 50)], [(0.985, 300)]))
        clock.t += 20
        bot.on_book(book("552", [(0.97, 50)], []))
        a, k = second(30)
        say(t2 + 60 * 29, *a, **k)
        clock.t += 5
        bot.on_book(book("552", [(0.90, 50)], [(0.95, 300)]))                                    # a minute later, but 3.5 cents cheaper: did somebody score?
        await asyncio.sleep(0)
        assert leg.seen[1] == [(T0 + t2 + 60 * 28, 0.985), (clock.t, 0.95)] and not L.busy and not bot.pos
        L.x = {"score": "2-1"}                                                                   # the exchange's own score shows a goal more
        assert bot.chance(leg, L)[2] == "other score"
        L.x = {"score": "1-1"}
        assert bot.chance(leg, L)[0] == 1
        L.x = {"score": "1-0"}                                                                   # (it is behind: ESPN's higher count is the careful one)
        assert bot.chance(leg, L)[0] == 1
        a, k = second(31, 2, 1)                                                                  # now ESPN has it too: 3 goals
        say(t2 + 60 * 30, *a, **k)
        assert bot.chance(leg, L)[1] < 0.99 and leg.hot == 1 and L.goals[-1] == (3, T0 + t2 + 60 * 30)
        # what else stops it
        why = lambda: bot.state(L)[1]                                                            # noqa: E731
        assert why() == ""
        clock.t += 46
        assert why() == "no score"
        say(t2 + 60 * 30 + 50, *a, **k)
        assert why() == ""
        L.changed_t -= 200
        assert why() == "stale"
        L.changed_t += 200
        L.start2 -= 400                                                                          # our minute and ESPN's are far apart
        assert why() == "clock"
        L.start2 += 400
        L.strength = (0.1, 3)
        assert why() == "unknown"
        L.strength = (0.1, 30)
        L.changes = 4
        assert why() == "few updates"
        bot.f.close()
    asyncio.run(go())


def test_a_bot_started_in_the_middle_of_a_game(tmp_path, monkeypatch):
    mod = runner()
    clock = Clock(monkeypatch, mod)

    async def go():
        bot = mod.Bot(cfg(tmp_path))
        g = S.games_of([gamma_event()])[SLUG]
        bot.lines[SLUG] = g.pop("legs")
        bot.games[SLUG] = g
        clock.t = T0 + 5000
        bot.watch()
        L = bot.live[SLUG]
        a, k = second(20, 2, 0)
        bot.on_board(S.board({"events": [espn_event(*a, **k)]}), clock.t)
        assert L.start2 == clock.t - 60 * 19 and L.goals == [(2, 0.0)]                           # the minute shown is being played: 19 are over
        for m in range(21, 27):
            clock.t += 60
            a, k = second(m, 2, 0)
            bot.on_board(S.board({"events": [espn_event(*a, **k)]}), clock.t)
        assert bot.state(L) == ("play", "") and L.minute == 25.0
        # two games of the exchange never share one of ESPN's, and a game without one stays silent
        g2 = {**bot.games[SLUG], "slug": "el1-x-y-2026-12-26"}
        bot.games["el1-x-y-2026-12-26"] = g2
        bot.lines["el1-x-y-2026-12-26"] = bot.lines[SLUG]
        bot.watch()
        bot.on_board(S.board({"events": [espn_event(*a, **k)]}), clock.t)
        assert bot.live["el1-x-y-2026-12-26"].espn is None and bot.n["unmatched"] == 1
        clock.t = T0 + 4 * 3600 + 1
        bot.watch()
        assert not bot.live and not bot.ltok
        bot.f.close()
    asyncio.run(go())


def test_games_are_found_and_settled_from_gamma(tmp_path):
    mod = runner()
    c = cfg(tmp_path)
    t0 = time.time()
    ev = gamma_event(start=t0 + 100)
    closed = {"on": False}
    asked = []

    def answer(req):
        q = dict(req.url.params)
        asked.append(q)
        if q.get("slug"):
            assert q["slug"] == ev["slug"]                                                       # the event with the totals, not the one of the winner
            m = {**ev["markets"][3], "closed": closed["on"], "outcomePrices": '["0", "1"]', "closedTime": "2026-12-26 17:10:00+00"}
            return httpx.Response(200, json=[{**ev, "score": "1-1", "markets": [m]}])
        assert q["closed"] == "false" and q["tag_id"] == "100350" and req.url.path.endswith("/events/keyset")
        if "after_cursor" not in q:
            return httpx.Response(200, json={"events": [{**ev, "slug": "x"}], "next_cursor": "c2"})
        return httpx.Response(200, json={"events": [ev], "next_cursor": None})

    async def go():
        bot = mod.Bot(c)
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as cl:
            await bot.discover(cl)
            assert len(asked) == 2 and list(bot.games) == [SLUG] and "legs" not in bot.games[SLUG] and len(bot.lines[SLUG]) == 4
            bot.watch()
            assert set(bot.live[SLUG].legs) == {"0x25", "0x35", "0x45", "0x55"} and not bot.ltok and not bot.tok
            key = f"{SLUG}|total"
            bot.pos[key] = {"slug": SLUG, "lg": "el1", "kind": "total", "line": 5.5, "cid": "0x55", "day": "2026-12-26", "n": 40, "cost": 39.2, "orders": 1, "filled": 1, "side": 1, "t": t0,
                            "chance": 0.99, "minute": 30.0}
            bot.games[SLUG]["start"] = t0 - 7000
            await bot.settle(cl)
            assert "pay" not in bot.pos[key]
            closed["on"] = True
            await bot.settle(cl)
            assert bot.pos[key]["pay"] == 1.0
            bot.save()
        bot.f.close()
    asyncio.run(go())
    t = (tmp_path / "soccer" / "summary.txt").read_text()
    assert "итог +0.80$ на 40 акций" in t and "минута 65-80: 1 / 0" in t and rows(c, "e")[0]["pnl"] == 0.8


def test_how_late_the_goals_arrive(tmp_path):
    mod = runner()
    c = cfg(tmp_path)
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))                          # noqa: E731
    ev = lambda ty, per, t, goal=False, **k: {"type": {"type": ty}, "period": {"number": per}, "wallclock": iso(t), "scoringPlay": goal, "shootout": False, **k}    # noqa: E731
    report = {"keyEvents": [ev("kickoff", 1, T0), ev("goal", 1, T0 + 600, True), ev("start-2nd-half", 2, T0 + 3700), ev("goal---header", 2, T0 + 5000, True), ev("yellow-card", 2, T0 + 5100),
                            ev("end-regular-time", 2, T0 + 6600), ev("penalty---scored", 5, T0 + 9000, True)]}
    assert S.goal_times(report) == (T0 + 3700, [T0 + 600, T0 + 5000], T0 + 6600) and S.goal_times({}) == (None, [], None)

    async def go():
        bot = mod.Bot(c)
        bot.pos[f"{SLUG}|total"] = {"slug": SLUG, "n": 10, "cost": 9.8, "t": T0 + 5010, "orders": 1, "filled": 1, "chance": 0.99}
        bot.due = [(0, SLUG, "77", [(0, 0.0), (1, T0 + 640), (2, T0 + 5025)], [(0, 0.0), (1, T0 + 610), (2, T0 + 5012)], T0 + 3730), (time.time() + 999, "later", "1", [], [], 0)]

        async def stop(s):
            if s == 20:
                bot.stop.set()
        bot._sleep = stop
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=report))) as cl:
            await bot.lag_loop(cl)
        assert [{k: v for k, v in x.items() if k != "t"} for x in bot.lag] == [{"h": 30.0}, {"d": 40.0, "x": 10.0}, {"d": 25.0, "x": 12.0}] and len(bot.due) == 1
        assert bot.pos[f"{SLUG}|total"]["unseen"] == 1                                           # bought 10 s after the goal, 15 s before ESPN showed it
        bot.delays(SLUG, [(0, 0.0), (1, T0 + 640), (2, T0 + 700), (1, T0 + 760)], [], T0 + 3730, None, [T0 + 600])        # a goal that was taken back: no figure
        assert len(bot.lag) == 3
        bot.save()
        bot.f.close()
    asyncio.run(go())
    t = (tmp_path / "soccer" / "summary.txt").read_text()
    assert "счёт опаздывает: ESPN на 40 с" in t and "сама биржа на 12 с" in t


def test_the_exchanges_own_score_is_found_by_its_number(tmp_path, monkeypatch):
    """Its score socket speaks of a game by numbers; the slug is mostly missing (seen on 25 Dec 2026)."""
    mod = runner()
    told = [{"id": 5, "gameId": 901, "score": "9-9"}, {"slug": "itf-a-b-2026-12-25", "id": 77, "score": "6-4"}, {"metadataGameId": "id27", "score": "156-63"},
            {"gameId": 7517, "leagueAbbreviation": "el1", "score": "0-0", "period": "1H", "elapsed": "12", "live": True}, {"id": 900, "score": "1-0", "period": "1H", "elapsed": "20", "live": True},
            {"slug": SLUG, "score": "1-1", "period": "2H", "elapsed": "50", "live": True}]

    class Socket:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def recv(self):
            if told:
                return json.dumps(told.pop(0))
            bot.stop.set()
            raise ConnectionError("over")

    async def go():
        for g in (S.games_of([gamma_event()])[SLUG],):
            g.pop("legs")
            bot.games[SLUG] = g
        L = bot.live[SLUG] = mod.Live()
        await bot.sports_loop()
        assert [n for n, _ in L.xgoals] == [0, 1, 2] and L.x["elapsed"] == "50" and bot.n["x_msgs"] == 3
        bot.f.close()
    monkeypatch.setattr(mod.RH.websockets, "connect", lambda *a, **k: Socket())
    bot = mod.Bot(cfg(tmp_path))
    asyncio.run(go())
    assert [r["score"] for r in rows(bot.cfg, "x")] == ["0-0", "1-0", "1-1"]


def test_the_exchanges_own_score_is_noted(tmp_path):
    mod = runner()

    async def go():
        bot = mod.Bot(cfg(tmp_path))
        L = bot.live[SLUG] = mod.Live()
        for sc in ("0-0", "0-0", "1-0", None, "1-1"):
            bot.row(SLUG, "x", score=sc)
        assert [n for n, _ in L.xgoals] == [0, 1, 2] and L.xgoals[0][1] == 0.0 and L.xgoals[1][1] > 1e9
        bot.f.close()
    asyncio.run(go())


# ---------------------------------------------------------------------------------------------------------------- the results
def done(n, lost, price=0.97, per_day=10, shares=15):
    return [{"slug": f"g{i}", "lg": "epl", "day": f"d{int(i // per_day):02d}", "t": 86400 * i / per_day, "closed_t": 86400 * i / per_day + 7200, "n": shares, "cost": shares * price, "chance": 0.99,
             "minute": 10 + i % 40, "orders": 1, "filled": 1, "mark": 0.98, "pay": 0.0 if i < lost else 1.0} for i in range(n)]


def test_the_exam_was_written_before_the_first_bet():
    c = S.Cfg()
    assert S.EXAM == {"bets": 300, "lost_pass": 4, "lost_close": 10, "last": 600, "lost_last": 10, "usd_day": 1.0}
    assert S.exam(done(299, 4), c) == (299, 4, None) and S.exam(done(40, 10), c)[2] == "не сдан"
    assert S.exam(done(300, 4), c) == (300, 4, "сдан")
    assert S.exam(done(300, 4, per_day=1), c)[2] is None                                         # a plus, but cents a day: it goes on
    assert S.exam(done(300, 6), c) == (300, 6, None) and S.exam(done(600, 6), c) == (600, 6, "сдан")
    late = done(600, 5)
    for p in late[400:406]:
        p["pay"] = 0.0
    assert S.exam(late, c) == (600, 11, "не сдан") and S.exam(late[:500], c) == (500, 11, "не сдан") and S.exam(late[:403], c) == (403, 8, None)


def test_the_summary():
    c = S.Cfg()
    ps = done(4, 1)
    ps[1]["pay"] = None
    ps[2]["unseen"] = 1
    s = S.summarize({p["slug"]: p for p in ps}, c, 1.0, live=2, lag=[{"d": 10.0}, {"d": 50.0, "x": 5.0}, {"d": 20.0}, {"h": 9.0}])
    assert (s["games"], s["open"], s["live"], s["unseen"]) == (3, 1, 2, 1) and s["all"]["pnl"] == pytest.approx(15 * (2 * 0.03 - 0.97), abs=0.01)
    assert (s["lag"]["goals"], s["lag"]["p50"], s["lag"]["p90"], s["lag"]["x_goals"], s["lag"]["half50"]) == (3, 20.0, 50.0, 1, 9.0)
    t = S.text(s, c)
    assert "ESPN на 20 с" in t and "идёт" in t and "которого ещё не было в счёте: 1" in t and "кошелёк $300, до 15 акций" in t
    empty = S.text(S.summarize({}, c, 1.0), c)
    assert "без заявок" in empty and "опаздывает" not in empty


# ---------------------------------------------------------------------------------------------------------------- the unit on the server
def test_unit_file_registration_and_export(tmp_path):
    svc = open(os.path.join(ROOT, "deploy", "pmbot-soccer.service")).read()
    assert "scripts/run_soccer.py config/soccer.toml" in svc and "--live" not in svc and "\nEnvironmentFile" not in svc
    src = open(os.path.join(ROOT, "scripts", "run_soccer.py")).read() + open(os.path.join(ROOT, "pmbot", "soccer.py")).read()
    assert "PRIVATE" not in src and "py_clob" not in src and "place_" not in src and "environ" not in src          # it cannot trade
    from pmbot import notify, ops
    assert "pmbot-soccer" in ops.RESEARCH_UNITS and "pmbot-soccer" in notify.BOTS and ops.STATUS_FILES["pmbot-soccer"] == "data/soccer/status.json"
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    for k in ("START_ONCE", "AUTOSTART"):
        assert "pmbot-soccer" in inst.split(f'\n{k}="')[1].split('"')[0].split()
    up = open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    for f in ("pmbot/soccer.py", "scripts/run_soccer.py", "config/soccer.toml", "config/soccer_model.npz"):
        assert f in up and os.path.exists(os.path.join(ROOT, f))
    spec = importlib.util.spec_from_file_location("research_export", os.path.join(ROOT, "scripts", "research_export.py"))
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    d = tmp_path / "data" / "soccer" / "games"
    d.mkdir(parents=True)
    for f in ("2026-12-27.jsonl.gz", "2026-12-27.pub.jsonl.gz", "2026-12-28.jsonl"):
        (d / f).write_bytes(b"x")
    (tmp_path / "data" / "soccer" / "summary.txt").write_text("a")
    (tmp_path / "data" / "soccer" / "state.json").write_text("{}")
    assert ex.main(str(tmp_path / "data"), str(tmp_path / "out"), now=1798500000) == 2
    assert sorted(os.path.relpath(os.path.join(r, f), tmp_path / "out") for r, _, fs in os.walk(tmp_path / "out") for f in fs) == ["soccer/games/2026-12-27.pub.jsonl.gz", "soccer/summary.txt"]
