"""reports/173: the paper logger of the almost decided college basketball games (pmbot/hoops.py, scripts/run_hoops.py)."""
import asyncio
import gzip
import importlib.util
import json
import os
import time

import httpx
import pytest

from pmbot import hoops as H
from pmbot.buys import read_buy

ROOT = os.path.join(os.path.dirname(__file__), "..")
MEN = H.League("cbb", 10470, "basketball/mens-college-basketball")
WOMEN = H.League("cwbb", 10471, "basketball/womens-college-basketball", periods=4, period_s=600)
MODEL = os.path.join(ROOT, "config", "hoops_model.npz")
LINES = os.path.join(ROOT, "config", "hoops_lines.npz")


def runner():
    spec = importlib.util.spec_from_file_location("run_hoops", os.path.join(ROOT, "scripts", "run_hoops.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------------------------------------------- the rule
def test_the_config_loads_and_bad_ones_are_refused(tmp_path):
    c = H.load_cfg(os.path.join(ROOT, "config", "hoops.toml"))
    assert [(x.name, x.series, x.periods * x.period_s) for x in c.leagues] == [("cbb", 10470, 2400), ("cwbb", 10471, 2400)]
    assert c.rules == H.Cfg().rules == [[0.98, 0.01, 0.90, 0.985], [0.99, 0.005, 0.95, 0.995]]        # frozen on 24 Dec 2026: the exam runs on it
    assert c.exec_ms >= 1300 and c.espn_agree and [x.lines for x in c.leagues] == [True, False]          # women have no such markets
    head = "[leagues.cbb]\nseries = 1\nespn = 'x'\n"
    for bad in ("exec_ms = 300\n" + head, "rules = [[0.5, 0.01, 0.9, 0.98]]\n" + head, "rules = [[0.98, 0.0, 0.9, 0.98]]\n" + head, "shares = 1\n" + head,
                "espn_every_s = 1\n" + head, "mode = 'live'\n" + head, "", "hot = 0.5\n" + head, head + "lines = true\nperiods = 4\nperiod_s = 600\n"):
        p = tmp_path / "x.toml"
        p.write_text(bad)
        with pytest.raises((ValueError, TypeError)):
            H.load_cfg(str(p))


def test_the_chance_model():
    m = H.Model(MODEL)
    assert m.home(10, 100, 0) > m.home(6, 100, 0) > m.home(2, 100, 0) > 0.5 > m.home(-3, 100, 0)
    assert m.home(8, 60, 0) > m.home(8, 300, 0) > m.home(8, 1200, 0)
    assert m.home(6, 300, 0.8) > m.home(6, 300, -0.8)                          # a side that was strong before the game is likelier to hold a lead
    assert m.home(40, 30, 0) < 1 and m.home(-40, 30, 0) > 0                     # never certain
    assert m.home(6, 60, 0) == pytest.approx(0.9835, abs=0.002) and m.home(20, 600, 0) == pytest.approx(0.9958, abs=0.001)   # the study's numbers
    assert m.home(5, -10, 0) == m.home(5, 0, 0) and m.home(5, 9999, 0) == m.home(5, 2400, 0)
    assert H.probit(0.5) == pytest.approx(0) and H.probit(0.975) == pytest.approx(1.96, abs=0.001) and H.probit(0) < -6


def test_seconds_left_of_halves_quarters_and_overtime():
    assert H.seconds_left(MEN, 0, 0) == 2400 and H.seconds_left(MEN, 1, 1200) == 2400
    assert H.seconds_left(MEN, 2, 95) == 95 and H.seconds_left(MEN, 1, 30) == 1230
    assert H.seconds_left(WOMEN, 1, 600) == 2400 and H.seconds_left(WOMEN, 3, 10) == 610 and H.seconds_left(WOMEN, 4, 59.4) == 59.4
    assert H.seconds_left(MEN, 3, 120) == 120 and H.seconds_left(WOMEN, 5, 300) == 300          # overtime: only what the clock shows


def test_the_model_of_the_lines():
    m = H.LineModel(LINES)
    up = lambda kind, *row: float(m.above(kind, [list(row)])[0])                 # noqa: E731
    # lead over the line, seconds left, strength of the home side, its lead, overtime (the numbers of the fitted trees: the file is intact)
    assert up("spread", 14.5, 300, 0.4, 7, 0) == pytest.approx(0.99775, abs=1e-4) and up("spread", 2.5, 300, 0.4, 7, 0) == pytest.approx(0.76407, abs=1e-4)
    assert up("spread", 14.5, 60, 0.4, 7, 0) > up("spread", 14.5, 300, 0.4, 7, 0) > up("spread", 2.5, 300, 0.4, 7, 0) > up("spread", -8.5, 300, 0.4, 7, 0)
    assert up("total", -19.5, 60, 3, 20, 0) < 0.005 and up("total", 6.5, 60, 3.6, 20, 0) > 0.99      # 20 points short with a minute to go; the line already passed
    assert m.above("spread", [[2.5, 300, 0.4, 7, 0]] * 3).shape == (3,)
    assert H.elapsed(MEN, 2, 95) == 2305 and H.elapsed(MEN, 3, 300) == 2400 and H.elapsed(MEN, 4, 60) == 2940


def test_the_price_a_chance_allows():
    fee, rules = 0.05, H.Cfg().rules
    for ch in (0.98, 0.985, 0.99, 0.995, 0.9995):
        lo, hi = H.allowed(ch, rules, fee)
        net = ch - hi - fee * hi * (1 - hi)
        assert lo == 0.90 and net >= 0.005 - 1e-9 and hi <= 0.995
        if ch < 0.99:
            assert net >= 0.01 - 1e-9 and hi <= 0.985
        above = hi + 0.001
        assert above > 0.995 or ch - above - fee * above * (1 - above) < (0.01 if ch < 0.99 else 0.005)
    assert H.allowed(0.979, rules, fee) is None and H.allowed(0.5, rules, fee) is None
    assert H.cap_price(0.99, 0.01, 0) == pytest.approx(0.98) and H.cap_price(0.005, 0.01, 0.05) == 0


def test_a_virtual_order_takes_whole_shares_and_not_the_same_offer_twice():
    asks = {0.95: 7.6, 0.96: 20, 0.99: 500}
    assert H.take(asks, 0.97, 100) == [(0.95, 7), (0.96, 20)] and H.take(asks, 0.97, 10) == [(0.95, 7), (0.96, 3)] and H.take(asks, 0.94, 10) == []
    seen = {}
    assert H.take(asks, 0.97, 15, seen) == [(0.95, 7), (0.96, 8)]
    assert H.take(asks, 0.97, 100, seen) == [(0.96, 12)]                          # what we took is gone
    assert H.take(asks, 0.97, 100, seen) == []
    asks[0.96] = 45                                                              # the level grew: new offers
    assert H.take(asks, 0.97, 100, seen) == [(0.96, 45)]
    assert H.cost_of([(0.95, 10)], 0.05) == pytest.approx(10 * (0.95 + 0.05 * 0.95 * 0.05))


# ---------------------------------------------------------------------------------------------------------------- the two sources
def gamma_event(a="Cleary Cougars", b="Duquesne Dukes", slug="cbb-cle-duq-2026-12-27", start="2026-12-27T19:00:00Z", home=1, **m):
    mk = {"sportsMarketType": "moneyline", "clobTokenIds": '["11", "22"]', "outcomes": json.dumps([a, b]), "conditionId": "0xabc", "volumeNum": 30,
          "secondsDelay": 1, "feeSchedule": {"rate": 0.05}, **m}
    teams = [{"name": a, "ordering": "home" if home == 0 else "away"}, {"name": b, "ordering": "home" if home == 1 else "away"}]
    return {"slug": slug, "startTime": start, "teams": teams, "markets": [{"sportsMarketType": "totals"}, mk]}


def espn_event(home_name, away_name, t="2026-12-27T19:00Z", **st):
    def side(n, k, pts):
        loc, nick = n.rsplit(" ", 1)
        return {"homeAway": k, "score": str(pts), "team": {"location": loc, "name": nick, "displayName": n, "shortDisplayName": loc, "abbreviation": loc[:3].upper()}}
    p = st.get("p")
    comp = {"competitors": [side(home_name, "home", st.get("home", 0)), side(away_name, "away", st.get("away", 0))],
            "status": {"clock": st.get("clock", 0.0), "period": st.get("per", 0), "type": {"name": st.get("name", "STATUS_IN_PROGRESS"), "state": st.get("st", "in"), "completed": st.get("done", False)}}}
    if p is not None:
        comp["situation"] = {"lastPlay": {"probability": {"homeWinPercentage": p}}}
    return {"id": st.get("id", "77"), "date": t, "competitions": [comp]}


def test_a_game_of_the_exchange():
    g = H.game_of(gamma_event(), MEN)
    assert (g["slug"], g["cid"], g["toks"], g["home"], g["fee"], g["delay"], g["vol"]) == ("cbb-cle-duq-2026-12-27", "0xabc", ["11", "22"], 1, 0.05, 1, 30)
    assert g["ids"] == [] and H.ids_of({"id": "1553110", "gameId": 74413}) == ["g74413", "e1553110"]          # how the exchange's score socket names a game
    assert g["start"] == H.parse_t("2026-12-27T19:00:00Z") == 1798398000
    assert H.game_of(gamma_event(outcomes='["Yes", "No"]'), MEN) is None and H.game_of(gamma_event(sportsMarketType="spreads"), MEN) is None
    assert H.game_of({"slug": "x", "markets": [{"sportsMarketType": "moneyline", "clobTokenIds": None, "outcomes": None}]}, MEN) is None


def line_market(kind, line, toks, cid, **kw):
    """A spread or total of the test game as Gamma gives it; the field `line` of the spreads had the wrong sign in November 2025."""
    if kind == "spread":
        return {"sportsMarketType": "spreads", "question": f"Spread: Duquesne Dukes ({line:+g})", "outcomes": '["Duquesne Dukes", "Cleary Cougars"]', "line": -line,
                "clobTokenIds": json.dumps(toks), "conditionId": cid, "volumeNum": 9, "feeSchedule": {"rate": 0.05}, **kw}
    return {"sportsMarketType": "totals", "question": f"Cleary Cougars vs. Duquesne Dukes: O/U {line:g}", "outcomes": '["Over", "Under"]', "line": line,
            "clobTokenIds": json.dumps(toks), "conditionId": cid, "volumeNum": 9, "feeSchedule": {"rate": 0.05}, **kw}


def test_the_lines_of_a_game():
    ev = gamma_event()
    g = H.game_of(ev, MEN)
    ev["markets"] += [line_market("spread", -7.5, ["31", "32"], "0x51"), line_market("total", 139.5, ["41", "42"], "0x71"), line_market("spread", -8, ["33", "34"], "0x52"),
                      line_market("total", 141.5, ["43", "44"], "0x72", closed=True), {**line_market("spread", -7.5, ["35", "36"], "0x53"), "question": "Duquesne by a lot"},
                      {**line_market("spread", -7.5, ["37", "38"], "0x54"), "outcomes": '["Someone Else", "Cleary Cougars"]'}]
    sp, to = H.lines_of(ev, g)                                                   # a whole line, a closed market and what we cannot read are left out
    assert (sp["kind"], sp["line"], sp["team"], sp["toks"], sp["cid"]) == ("spread", -7.5, 1, ["31", "32"], "0x51") and (to["kind"], to["line"], to["team"]) == ("total", 139.5, None)
    # Duquesne (our outcome 1) plays at home: 70-50 is 12.5 above its line, 60-70 is 17.5 below; the same numbers when it plays away
    assert H.line_lead(sp, 1, 70, 50) == 12.5 and H.line_lead(sp, 1, 60, 70) == -17.5 and H.line_lead(sp, 0, 50, 70) == 12.5 and H.line_lead(to, 1, 70, 50) == -19.5
    m = H.LineModel(LINES)
    at = lambda home, h, a, sh=(0.0,): H.line_chances(m, [sp, to], home, h, a, 60.0, 0, sh, 2340.0)      # noqa: E731
    p = at(1, 70, 50)
    assert p["0x51"][0] > 0.99 and p["0x71"][1] < 0.01                            # outcome 0 of the spread wins, "Over" loses
    assert at(0, 50, 70)["0x51"][0] > 0.99 and at(1, 60, 70)["0x51"][1] < 0.01 and at(0, 70, 60)["0x51"][1] < 0.01
    lo, hi = at(1, 60, 50, (-0.67, 0.67))["0x51"]
    assert lo < hi and lo == at(1, 60, 50, (-0.67,))["0x51"][0]                    # strength unknown: the worst and the best of two guesses


def test_the_same_game_is_found_on_espn():
    g = H.game_of(gamma_event(), MEN)
    board = H.espn_games({"events": [espn_event("Duquesne Dukes", "Cleary Cougars", id="5"), espn_event("Duke Blue Devils", "Kansas Jayhawks", id="6"), {"id": "bad"}]})
    assert len(board) == 2
    e, home = H.match(g, board)
    assert e["id"] == "5" and home == 1                                          # our second outcome plays at home
    e, home = H.match(H.game_of(gamma_event(a="Duquesne Dukes", b="Cleary Cougars"), MEN), board)
    assert e["id"] == "5" and home == 0
    # one name spelled in another way: the other side and a telling word are enough
    b2 = H.espn_games({"events": [espn_event("Ohio State Buckeyes", "Saint Mary's Gaels", id="8"), espn_event("Ohio Bobcats", "Mary Baldwin Eagles", id="9")]})
    e, home = H.match(H.game_of(gamma_event(a="St. Mary's Gaels", b="Ohio St. Buckeyes"), MEN), b2)
    assert e["id"] == "8" and home == 1
    # women's teams have other nicknames on ESPN: both sides share a telling word and the start is near
    b3 = H.espn_games({"events": [espn_event("Northwestern State Lady Demons", "McNeese Cowgirls", id="3")]})
    w = gamma_event(a="McNeese State Cowboys", b="Northwestern State Demons")
    assert H.match(H.game_of(w, WOMEN), b3)[0]["id"] == "3"
    assert H.match(H.game_of({**w, "startTime": "2026-12-27T23:30:00Z"}, WOMEN), b3) is None      # the wrong hour: not certain
    # not certain = no game: nothing alike, another day, two candidates
    assert H.match(H.game_of(gamma_event(a="Baylor Bears", b="Oregon Ducks"), MEN), board) is None
    assert H.match(g, H.espn_games({"events": [espn_event("Duquesne Dukes", "Cleary Cougars", t="2026-12-29T19:00Z")]})) is None
    assert H.match(g, H.espn_games({"events": [espn_event("Duquesne Dukes", "Cleary Cougars", id="1"), espn_event("Duquesne Dukes", "Cleary Cougars", id="2")]})) is None


# ---------------------------------------------------------------------------------------------------------------- the bot
def cfg(tmp_path, **kw):
    c = H.load_cfg(os.path.join(ROOT, "config", "hoops.toml"))
    c.out_dir, c.model, c.lines_model, c.exec_ms, c.retry_s = str(tmp_path / "hoops"), MODEL, LINES, 40, 0.05       # (load_cfg refuses such an exec_ms: only for the test)
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def book(tok, bids, asks):
    return {"event_type": "book", "asset_id": tok, "bids": [{"price": str(p), "size": str(s)} for p, s in bids], "asks": [{"price": str(p), "size": str(s)} for p, s in asks]}


def change(tok, side, p, s):
    return {"event_type": "price_change", "price_changes": [{"asset_id": tok, "side": side, "price": str(p), "size": str(s)}]}


async def in_game(mod, c, start_ago=6000, p0=None, home=1):
    """A bot that watches one game (away = outcome 0, token 11; home = outcome 1, token 22), matched, ten score updates seen."""
    bot = mod.Bot(c)
    now = time.time()
    g = H.game_of(gamma_event(home=home), MEN)
    g["start"] = now - start_ago
    if p0:
        g["p0"] = p0
    bot.games = {g["slug"]: g}
    bot.watch()
    L = bot.live[g["slug"]]
    L.espn = ("77", 1)
    return bot, g["slug"], L


def score(per, clock, home, away, **kw):
    return H.espn_games({"events": [espn_event("Duquesne Dukes", "Cleary Cougars", per=per, clock=clock, home=home, away=away, **kw)]})[0]


async def until(cond, s=20.0):
    """Wait until it is so, not for some milliseconds: a busy server must not fail a test."""
    t = time.monotonic()
    while not cond():
        assert time.monotonic() - t < s, "it never happened"
        await asyncio.sleep(0.003)


def updates(bot, s, L, n=10):
    for i in range(n):
        bot.on_score(s, L, score(1, 1100 - 7 * i, 10 + i, 9), time.time())


def rows(c, k):
    d = os.path.join(c.out_dir, "games")
    out = []
    for f in sorted(os.listdir(d)):
        o = gzip.open if f.endswith(".gz") else open
        out += [json.loads(x) for x in o(os.path.join(d, f), "rt")]
    return [r for r in out if r["k"] == k]


def test_a_decided_game_is_bought_from_the_book_that_is_there_after_the_delay(tmp_path, monkeypatch):
    mod = runner()
    monkeypatch.setattr(mod, "RACE_S", (0.0, 0.02, 0.06, 0.07, 0.08, 0.09, 0.1, 0.12))
    c = cfg(tmp_path)

    async def go():
        bot, s, L = await in_game(mod, c, p0=0.4)
        bot.on_book(book("22", [(0.95, 50)], [(0.96, 30), (0.97, 60), (0.99, 900)]))
        updates(bot, s, L)
        assert not bot.pos                                                       # early in the game: the lead means little
        bot.on_score(s, L, score(2, 100, 60, 45), time.time())                    # 15 up, 1:40 left
        await asyncio.sleep(0)
        assert bot.pos[s]["orders"] == 1 and bot.pos[s]["n"] == 0 and L.busy == {s}
        bot.on_book(change("22", "SELL", 0.96, 12))                              # 18 of the 30 shares at 0.96 are gone before our order arrives
        await until(lambda: bot.pos[s]["n"])
        p = bot.pos[s]
        assert (p["n"], p["side"], p["team"], p["filled"]) == (100, 1, "Duquesne Dukes", 1)       # 12 at 0.96, 60 at 0.97, 28 at 0.99 (chance >= 99.5 %)
        assert p["cost"] == pytest.approx(H.cost_of([(0.96, 12), (0.97, 60), (0.99, 28)], 0.05), abs=1e-4)
        await until(lambda: not bot.tasks)
        await asyncio.sleep(0.06)
        bot.on_book(change("22", "SELL", 0.98, 40))
        await asyncio.sleep(0.02)
        assert bot.pos[s]["orders"] == 1                                         # 100 shares a game at most
        assert 0.95 <= p["mark"] <= 0.99
        bot.save()
        return bot
    bot = asyncio.run(go())
    bot.f.close()
    o, f, r = rows(c, "o"), rows(c, "f"), rows(c, "r")
    assert o[0]["ask"] == 0.96 and o[0]["left"] == 100 and o[0]["lead"] == 15 and o[0]["phase"] == "play" and o[0]["ch"] > 0.995
    assert f[0]["px"] == [[0.96, 12], [0.97, 60], [0.99, 28]] and [x[0] for x in r[0]["race"]] == list(mod.RACE_S) and r[0]["race"][0][1:3] == [0.95, 0.96]
    x = read_buy((tmp_path / "hoops" / "buys.jsonl").read_text())                # one line for the version with money, written when the order left (reports/179)
    assert [x[k] for k in ("ask", "cap", "tgt", "g", "s", "out", "tok", "ev")] == [0.96, o[0]["lim"], None, "game", 1, "Duquesne Dukes", "22", o[0]["g"]] and x["t"] == pytest.approx(bot.pos[o[0]["g"]]["t"], abs=0.1)
    st = json.loads((tmp_path / "hoops" / "status.json").read_text())
    assert "ставок 1, матчей идёт 1" in st["note"] and "ждут исхода 1" in (tmp_path / "hoops" / "summary.txt").read_text()
    again = mod.Bot(c)                                                           # a restart keeps the position
    assert again.pos == bot.pos and list(again.games) == list(bot.games)


def test_a_stop_in_the_middle_of_an_order_closes_the_files_in_order(tmp_path, monkeypatch):
    mod = runner()
    c = cfg(tmp_path)

    async def go():
        bot, s, L = await in_game(mod, c, p0=0.4)
        bot.on_book(book("22", [(0.95, 50)], [(0.96, 30)]))
        updates(bot, s, L)
        bot.on_score(s, L, score(2, 100, 60, 45), time.time())
        assert len(bot.tasks) == 1

        async def nothing(*a):
            await asyncio.sleep(0)
        monkeypatch.setattr(bot, "discover", nothing)
        monkeypatch.setattr(bot, "loops", lambda client: [])
        monkeypatch.setattr(asyncio.get_running_loop(), "add_signal_handler", lambda *a: None)

        async def halt():
            await until(lambda: bot.pos[s]["n"])                                 # the order has its shares, its race record still runs
            bot.stop.set()
        h = asyncio.create_task(halt())
        await bot.run()
        await h
        assert not bot.tasks and bot.f.closed and bot.pos[s]["n"] == 30
    asyncio.run(go())
    r, = rows(c, "r")
    assert r["race"][0][0] == 0.0 and len(r["race"]) < len(mod.RACE_S) and r["n"] == 30


def test_no_order_without_a_score_we_can_trust(tmp_path, monkeypatch):
    mod = runner()
    c = cfg(tmp_path)

    async def go():
        bot, s, L = await in_game(mod, c)
        b = book("22", [(0.95, 50)], [(0.96, 100)])
        bot.on_book(b)
        why = lambda: bot.chance(L.ml, L)[2]                                     # noqa: E731
        assert why() == "no score"
        bot.on_score(s, L, score(2, 60, 70, 50), time.time())
        assert why() == "few updates"                                            # a score that has never moved is not a live game
        updates(bot, s, L)
        bot.on_score(s, L, score(2, 60, 60, 60), time.time())
        assert why() == "tie"
        bot.on_score(s, L, score(2, 60, 0, 0, st="pre"), time.time())
        assert why() == "tie"
        L.busy.add(s)                                                            # no order in this part
        bot.on_score(s, L, score(2, 50, 70, 50), time.time())
        side, ch, x = bot.chance(L.ml, L)
        assert side == 1 and ch > 0.999 and x["left"] == 50 and x["strength"] == -0.67      # no price before the tip-off: the leader is taken for the weaker side
        L.changed_t -= 200
        assert why() == "stale"
        L.st = {**L.st, "name": "STATUS_HALFTIME"}
        assert bot.chance(L.ml, L)[0] == 1                                          # a break is not a stale score
        L.changed_t += 200
        L.st_t -= 60
        assert why() == "no score"                                               # ESPN has not answered for a minute
        L.st_t += 60
        bot.on_score(s, L, score(2, 40, 70, 50, p=0.97), time.time())
        assert bot.chance(L.ml, L)[1] == 0.97                                       # ESPN's own chance is lower: the lower one counts
        c.espn_agree = False
        assert bot.chance(L.ml, L)[1] > 0.999
        bot.on_score(s, L, score(2, 0, 70, 50, st="post", done=True, name="STATUS_FINAL"), time.time())
        side, ch, x = bot.chance(L.ml, L)
        assert (side, ch, x["phase"]) == (1, c.final_chance, "final")
        L.final_t -= c.final_s + 1
        assert why() == "over"
        L.busy.clear()
        bot.on_book(b)
        await asyncio.sleep(0)
        assert not bot.pos
    asyncio.run(go())


def test_the_market_that_disagrees_is_left_alone(tmp_path, monkeypatch):
    mod = runner()
    monkeypatch.setattr(mod, "RACE_S", (0.0, 0.01))
    c = cfg(tmp_path)

    async def go():
        bot, s, L = await in_game(mod, c, p0=0.4)
        updates(bot, s, L)
        bot.on_book(book("22", [(0.70, 50)], [(0.75, 100)]))                     # the score says 99.9 %, the seller asks 0.75: he knows something
        bot.on_score(s, L, score(2, 60, 70, 50), time.time())
        for b in (book("22", [(0.99, 50)], [(0.998, 100)]), book("22", [], []), book("22", [(0.95, 50)], [(0.97, 0.9)])):      # too dear; empty; under a dollar
            await asyncio.sleep(0)
            assert not bot.pos and not L.busy
            bot.on_book(b)
        await asyncio.sleep(0)
        assert not bot.pos and not L.busy
        bot.on_book(book("22", [(0.95, 50)], [(0.97, 30)]))
        await asyncio.sleep(0)
        assert bot.pos[s]["orders"] == 1
        bot.on_book(book("22", [(0.95, 50)], []))                                # gone before our order: a miss, tried again later
        await until(lambda: not bot.tasks)
        await asyncio.sleep(0.06)
        assert bot.pos[s]["n"] == 0 and bot.pos[s]["filled"] == 0
        bot.on_book(book("22", [(0.95, 50)], [(0.97, 30)]))
        await until(lambda: bot.pos[s]["n"] and not bot.tasks)
        assert bot.pos[s]["orders"] == 2 and bot.pos[s]["n"] == 30
        # the other side takes the lead for good: one side a game, nothing more is bought
        bot.on_book(book("11", [(0.95, 50)], [(0.96, 100)]))
        bot.on_score(s, L, score(2, 5, 70, 90), time.time())
        await asyncio.sleep(0.1)
        assert bot.pos[s]["orders"] == 2
    asyncio.run(go())


def test_the_strength_comes_from_the_book_before_the_tip_off(tmp_path):
    mod = runner()
    c = cfg(tmp_path)

    async def go():
        bot, s, L = await in_game(mod, c, start_ago=-300)                        # five minutes before the start
        bot.on_book(book("11", [(0.20, 50)], [(0.60, 50)]))
        assert "p0" not in bot.games[s]                                          # a wide book says nothing
        bot.on_book(book("11", [(0.24, 50)], [(0.26, 50)]))
        assert bot.games[s]["p0"] == 0.25
        L.busy.add(s)
        updates(bot, s, L)
        bot.on_book(book("11", [(0.80, 50)], [(0.82, 50)]))
        assert bot.games[s]["p0"] == 0.25                                        # the game runs: the price is no longer the strength
        x = bot.chance(L.ml, L)[2]
        assert x["strength"] == pytest.approx(H.probit(0.75), abs=1e-3)          # the home side was the favourite with 75 %
    asyncio.run(go())


def test_games_are_found_watched_and_settled_from_gamma(tmp_path):
    mod = runner()
    c = cfg(tmp_path)
    t0 = time.time()
    start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0 + 300))
    ev = gamma_event(start=start)
    closed = {"on": False}

    def answer(req):
        q = dict(req.url.params)
        if q.get("slug"):
            m = {**ev["markets"][1], "closed": closed["on"], "outcomePrices": '["0", "1"]', "closedTime": "2026-12-27 21:30:00+00"}
            return httpx.Response(200, json=[{**ev, "score": "60-75", "markets": [m]}])
        assert q["closed"] == "false" and int(q["limit"]) <= 50
        return httpx.Response(200, json=[ev] if q["series_id"] == "10470" else [])

    async def go():
        bot = mod.Bot(c)
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as cl:
            await bot.discover(cl)
            bot.watch()
            s = ev["slug"]
            assert list(bot.live) == [s] and bot.tok == {"11": (bot.live[s].ml, 0), "22": (bot.live[s].ml, 1)} and bot.resub.is_set()
            bot.pos[s] = {"slug": s, "lg": "cbb", "cid": "0xabc", "day": "2026-12-27", "n": 40, "cost": 38.8, "orders": 1, "filled": 1, "side": 1, "t": t0, "chance": 0.99, "phase": "play"}
            bot.games[s]["start"] = t0 - 7200
            await bot.settle(cl)
            assert "pay" not in bot.pos[s]                                       # not resolved yet
            closed["on"] = True
            await bot.settle(cl)
            assert bot.pos[s]["pay"] == 1.0 and bot.pos[s]["closed_t"] == H.parse_t("2026-12-27T21:30:00Z")
            bot.save()
            bot.games[s]["start"] = t0 - 6 * 86400
            await bot.discover(cl)                                               # (the event comes back with its old start and stays)
        bot.f.close()
        return bot
    bot = asyncio.run(go())
    t = (tmp_path / "hoops" / "summary.txt").read_text()
    assert "итог +1.20$ на 40 акций" in t and "проиграно 0" in t and rows(c, "e")[0]["pnl"] == 1.2
    assert bot.pos[ev["slug"]]["score"] == "60-75"


async def with_lines(mod, c, p0=0.4):
    """in_game plus two spreads and a total of the home side Duquesne; tokens 31 / 33 = Duquesne, 41 = Over, 42 = Under."""
    bot, s, L = await in_game(mod, c, p0=p0)
    ev = gamma_event()
    ev["markets"] += [line_market("spread", -7.5, ["31", "32"], "0x51"), line_market("spread", -9.5, ["33", "34"], "0x52"), line_market("total", 139.5, ["41", "42"], "0x71")]
    bot.lines = {s: H.lines_of(ev, bot.games[s])}
    bot.watch()
    assert list(L.legs) == ["0x51", "0x52", "0x71"] and not bot.ltok
    return bot, s, L


def test_spreads_and_totals_are_bought_one_a_game_and_kind(tmp_path, monkeypatch):
    mod = runner()
    monkeypatch.setattr(mod, "RACE_S", (0.0, 0.02, 0.05, 0.06, 0.07, 0.08, 0.09))
    c = cfg(tmp_path)
    ev = gamma_event()

    async def go():
        bot, s, L = await with_lines(mod, c)
        bot.on_score(s, L, score(2, 60, 70, 50), time.time())
        assert not bot.ltok                                                      # the first score we ever see: is this game live at all?
        updates(bot, s, L)
        assert not bot.ltok and L.legs["0x71"].p is not None                     # early in the game every line is open
        bot.on_score(s, L, score(2, 60, 70, 50), time.time())                    # 20 up, 120 points, a minute left
        assert set(bot.ltok) == {"31", "33", "42"} and bot.lchange.is_set()      # Duquesne -7.5 and -9.5, Under 139.5: only these books are heard
        bot.on_book(book("42", [(0.95, 10)], [(0.97, 40), (0.999, 500)]))
        bot.on_book(book("31", [(0.95, 10)], [(0.96, 30)]))
        bot.on_book(book("33", [(0.90, 10)], [(0.95, 30)]))                      # the other spread: an order for this kind is on its way
        await asyncio.sleep(0)
        assert L.busy == {s + "|spread", s + "|total"} and set(bot.pos) == L.busy
        await until(lambda: all(x["n"] for x in bot.pos.values()))
        a, b = bot.pos[s + "|spread"], bot.pos[s + "|total"]
        assert (a["n"], a["team"], a["line"], a["lead"], a["cid"], a["kind"]) == (30, "Duquesne Dukes", -7.5, 12.5, "0x51", "spread")
        assert (b["n"], b["team"], b["line"], b["lead"], b["side"]) == (40, "Under", 139.5, 19.5, 1)
        assert a["cost"] == pytest.approx(H.cost_of([(0.96, 30)], 0.05), abs=1e-4)
        bot.on_book(change("33", "SELL", 0.95, 80))                              # still for sale, but the bet on the spread is made
        await asyncio.sleep(0.06)
        assert a["orders"] == 1 and a["cid"] == "0x51"
        bot.on_book(change("31", "SELL", 0.96, 50))                              # more of the line we hold: up to 100 shares
        await until(lambda: a["n"] == 80 and not bot.tasks)
        assert a["n"] == 80 and a["orders"] == 2 and a["mark"] == 0.955
        # the lead melts: the line we do not hold is dropped, those we hold are followed to the end
        bot.on_score(s, L, score(2, 40, 70, 61), time.time())
        assert set(bot.ltok) == {"31", "42"} and L.legs["0x52"].books[0] == {"b": {}, "a": {}}
        assert bot.chance(L.legs["0x51"], L)[1] < 0.9
        bot.on_score(s, L, score(2, 0, 72, 66, st="post", done=True, name="STATUS_FINAL"), time.time())
        assert bot.chance(L.legs["0x51"], L)[:2] == (1, c.final_chance)          # won by 6: the line -7.5 is lost for good
        assert bot.chance(L.legs["0x71"], L)[2]["phase"] == "final" and set(bot.ltok) == {"31", "34", "42"}
        res = [{**line_market("spread", -7.5, ["31", "32"], "0x51"), "closed": True, "outcomePrices": '["0", "1"]', "closedTime": "2026-12-27 21:30:00+00"},
               {**line_market("total", 139.5, ["41", "42"], "0x71"), "closed": True, "outcomePrices": '["0", "1"]', "closedTime": "2026-12-27 21:30:00+00"}]
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[{**ev, "markets": res, "score": "66-72"}]))) as cl:
            await bot.settle(cl)
        assert a["pay"] == 0.0 and b["pay"] == 1.0
        L.final_t -= c.final_s + 1
        bot.watch()
        assert not bot.live and not bot.ltok
        bot.save()
        bot.f.close()
    asyncio.run(go())
    t = (tmp_path / "hoops" / "summary.txt").read_text()
    assert "экзамен «разница и сумма очков»" in t and "2 ставок, проиграно 1" in t and "рынок сумма очков: 1 / 0" in t and "экзамен «победитель матча»" not in t
    assert [(r["what"], r["line"], r["of"]) for r in rows(c, "l")] == [("spread", -7.5, "Duquesne Dukes"), ("spread", -9.5, "Duquesne Dukes"), ("total", 139.5, "Over")]
    assert {r.get("c") for r in rows(c, "o")} == {"0x51", "0x71"} and {(r["c"], r["o"]) for r in rows(c, "b")} == {("0x51", 0), ("0x52", 0), ("0x71", 1)}
    assert mod.Bot(c).pos[ev["slug"] + "|total"]["n"] == 40                       # a restart keeps them


def test_without_a_price_before_the_game_a_line_needs_both_guesses(tmp_path):
    mod = runner()
    c = cfg(tmp_path)

    async def go():
        bot, s, L = await with_lines(mod, c, p0=None)
        updates(bot, s, L)
        bot.on_score(s, L, score(2, 200, 70, 57), time.time())
        lo, hi = L.legs["0x51"].p
        side, ch, x = bot.chance(L.legs["0x51"], L)
        assert lo < hi and (side, ch, x["strength"]) == ((0, lo, None) if lo >= 1 - hi else (1, 1 - hi, None))
    asyncio.run(go())


def test_the_hot_lines_come_and_go_on_an_open_connection(tmp_path, monkeypatch):
    mod = runner()
    c = cfg(tmp_path)

    class WS:
        def __init__(self):
            self.q, self.sent = asyncio.Queue(), []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def send(self, m):
            self.sent.append(json.loads(m))

        async def recv(self):
            m = await self.q.get()
            if m is None:
                raise ConnectionError("closed")
            return m

    async def go():
        bot, s, L = await with_lines(mod, c)
        ws = WS()
        monkeypatch.setattr(mod.websockets, "connect", lambda *a, **k: ws)
        task = asyncio.create_task(bot.one_book())
        await asyncio.sleep(0.01)
        assert ws.sent == []                                                     # nothing to hear yet: no connection
        updates(bot, s, L)
        bot.on_score(s, L, score(2, 60, 70, 50), time.time())
        await until(lambda: ws.sent)
        assert ws.sent == [{"assets_ids": ["31", "33", "42"], "type": "market"}]
        await ws.q.put(json.dumps([book("33", [(0.5, 5)], [(0.999, 5)])]))
        await until(lambda: L.legs["0x52"].books[0]["a"])
        assert L.legs["0x52"].books[0]["a"] == {0.999: 5.0}
        bot.on_score(s, L, score(2, 40, 70, 61), time.time())
        await until(lambda: len(ws.sent) == 2)
        assert ws.sent[-1]["operation"] == "unsubscribe" and "33" in ws.sent[-1]["assets_ids"] and "33" not in bot.ltok
        bot.on_score(s, L, score(2, 5, 80, 61), time.time())
        await until(lambda: len(ws.sent) == 3)
        assert ws.sent[-1]["operation"] == "subscribe" and "33" in ws.sent[-1]["assets_ids"] and len(ws.sent) == 3
        await ws.q.put(json.dumps([book("33", [(0.6, 5)], [(0.999, 5)])]))
        await until(lambda: L.legs["0x52"].books[0]["b"])
        assert L.legs["0x52"].books[0]["b"] == {0.6: 5.0}

        async def stop(s):
            bot.stop.set()
        monkeypatch.setattr(bot, "_sleep", stop)
        await ws.q.put(None)
        await task
        assert L.legs["0x52"].books[0] == {"b": {}, "a": {}}                      # the connection broke: no old prices
        bot.f.close()
    asyncio.run(go())


def test_many_books_are_asked_for_in_parts():
    mod = runner()
    sent = []

    class WS:
        async def send(self, m):
            sent.append(json.loads(m))
    toks = [str(i) for i in range(450)]
    asyncio.run(mod.Bot._ask(WS(), toks, None))
    asyncio.run(mod.Bot._ask(WS(), toks[:3], "unsubscribe"))
    asyncio.run(mod.Bot._ask(WS(), [], "subscribe"))
    assert [(len(m["assets_ids"]), m.get("type"), m.get("operation")) for m in sent] == [(200, "market", None), (200, None, "subscribe"), (50, None, "subscribe"), (3, None, "unsubscribe")]
    assert [t for m in sent[:3] for t in m["assets_ids"]] == toks


def test_a_book_connection_that_breaks_leaves_no_old_prices(tmp_path, monkeypatch):
    mod = runner()
    c = cfg(tmp_path)

    class WS:
        def __init__(self, msgs):
            self.msgs, self.sent = list(msgs), []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def send(self, m):
            self.sent.append(m)

        async def recv(self):
            if not self.msgs:
                raise ConnectionError("closed")
            return self.msgs.pop(0)

    async def go():
        bot, s, L = await in_game(mod, c)
        ws = WS(["PONG", json.dumps([book("11", [(0.1, 5)], [(0.2, 5)])]), json.dumps({"event_type": "last_trade_price", "asset_id": "11", "side": "BUY", "price": "0.2", "size": "3", "timestamp": "17"})])
        monkeypatch.setattr(mod.websockets, "connect", lambda *a, **k: ws)
        seen = []
        real = bot.on_book
        monkeypatch.setattr(bot, "on_book", lambda ev: (real(ev), seen.append(dict(L.ml.books[0]["b"]))))

        async def stop(s):
            bot.stop.set()
        monkeypatch.setattr(bot, "_sleep", stop)
        await bot.one_book(["11", "22"])
        assert json.loads(ws.sent[0]) == {"assets_ids": ["11", "22"], "type": "market"}
        assert seen[0] == {0.1: 5.0} and L.ml.books == [{"b": {}, "a": {}}, {"b": {}, "a": {}}]
        bot.f.close()
    asyncio.run(go())
    assert rows(c, "t")[0]["p"] == 0.2 and rows(c, "b")[0]["a"] == [[0.2, 5.0]]


def test_the_files_of_past_days_are_packed(tmp_path):
    mod = runner()
    c = cfg(tmp_path)

    async def go():
        bot = mod.Bot(c)
        d = tmp_path / "hoops" / "games"
        (d / "2026-01-02.jsonl").write_text('{"g":"x","k":"f"}\n{"g":"x","k":"s"}\n')
        bot.row("x", "b", b=[], a=[])
        bot.pack()
        assert gzip.open(d / "2026-01-02.jsonl.gz", "rt").read() == '{"g":"x","k":"f"}\n{"g":"x","k":"s"}\n' and not (d / "2026-01-02.jsonl").exists()
        assert gzip.open(d / "2026-01-02.pub.jsonl.gz", "rt").read() == '{"g":"x","k":"f"}\n'        # only our own rows are for the public branch
        (d / "2026-01-02.jsonl").write_text('{"g":"x","k":"o"}\n')
        bot.pack()                                                               # a second part of the same day is added
        assert gzip.open(d / "2026-01-02.jsonl.gz", "rt").read().count("\n") == 3 and gzip.open(d / "2026-01-02.pub.jsonl.gz", "rt").read().count("\n") == 2
        assert len([f for f in os.listdir(d) if f.endswith(".jsonl")]) == 1       # today's file stays
        bot.f.close()
    asyncio.run(go())


def test_a_loop_that_fails_is_started_again(tmp_path, monkeypatch):
    mod = runner()

    async def go():
        bot = mod.Bot(cfg(tmp_path))
        n = []

        async def bad():
            n.append(1)
            if len(n) == 3:
                bot.stop.set()
            raise RuntimeError("x")

        async def quick(s):
            await asyncio.sleep(0)
        monkeypatch.setattr(bot, "_sleep", quick)
        await bot.keep("bad", bad)
        assert len(n) == 3 and bot.n["crashed"] == 3
    asyncio.run(go())


# ---------------------------------------------------------------------------------------------------------------- the results
def test_payout_and_the_wallet():
    assert H.payout(["1", "0"], 0) == 1 and H.payout(["1", "0"], 1) == 0 and H.payout(["0.5", "0.5"], 1) == 0.5
    assert H.payout(["0.97", "0.03"], 0) is None and H.payout(None, 0) is None
    b = [{"t": 0, "back": 100, "price": 0.97, "n": 100, "pay": 1.0}, {"t": 10, "back": 100, "price": 0.96, "n": 100, "pay": 0.0}, {"t": 200, "back": 300, "price": 0.98, "n": 100, "pay": 1.0}]
    pnl, games, worst = H.wallet_run(b, 100, 50)
    assert games == 3 and pnl == pytest.approx(50 * 0.03 - 50 * 0.96 + 50 * 0.02, abs=0.02) and worst == pnl
    pnl, games, _ = H.wallet_run(b[:2], 60, 100)                                 # the wallet is empty after the first game
    assert games == 1 and pnl == pytest.approx(61 * 0.03, abs=0.02)


def done(n, lost, price=0.97, per_day=20, shares=100):
    return [{"slug": f"g{i}", "lg": "cbb" if i % 2 else "cwbb", "day": f"d{int(i // per_day):02d}", "t": 86400 * i / per_day, "closed_t": 86400 * i / per_day + 7200, "n": shares, "cost": shares * price,
             "chance": 0.99, "phase": "play", "orders": 1, "filled": 1, "mark": 0.98, "pay": 0.0 if i < lost else 1.0} for i in range(n)]


def test_the_exam_was_written_before_the_first_game():
    c = H.Cfg()
    assert H.EXAM == {"games": 100, "lost_pass": 1, "lost_close": 4, "last": 200, "lost_last": 4, "usd_day": 2.0}
    assert H.exam(done(99, 1), c) == (99, 1, None)
    assert H.exam(done(40, 4), c)[2] == "не сдан" and H.exam(done(300, 4), c)[2] == "не сдан"
    assert H.exam(done(100, 1), c) == (100, 1, "сдан")
    assert H.exam(done(100, 1, per_day=0.5), c)[2] is None                         # a plus, but cents a day: it goes on
    assert H.exam(done(150, 2), c) == (150, 2, None) and H.exam(done(200, 2), c) == (200, 2, "сдан")
    assert H.exam(done(200, 2, per_day=0.5), c)[2] == "не сдан"
    late = done(200, 0)
    for p in late[100:105]:
        p["pay"] = 0.0
    assert H.exam(late, c)[2] == "сдан"                                          # the first hundred decide


def test_the_summary():
    c = H.Cfg()
    ps = done(4, 1)
    ps[1]["pay"] = None
    s = H.summarize({p["slug"]: p for p in ps}, c, 1.0, live=2)
    assert (s["games"], s["open"], s["orders"], s["filled"], s["live"]) == (3, 1, 4, 4, 2)
    assert s["all"]["pnl"] == pytest.approx(2 * 3 - 97) and s["all"]["lost"] == 1 and s["all"]["mark"] == pytest.approx(1.0)
    assert set(s["by"]["league"]) == {"cbb", "cwbb"} and s["exam"] == {"game": (3, 1, None)}
    t = H.text(s, c)
    assert "экзамен «победитель матча»" in t and "разница и сумма" not in t and "идёт" in t and "кошелёк $300, до 50 акций" in t
    assert "без заявок" in H.text(H.summarize({}, c, 1.0), c)


# ---------------------------------------------------------------------------------------------------------------- the unit on the server
def test_unit_file_registration_and_export(tmp_path):
    svc = open(os.path.join(ROOT, "deploy", "pmbot-hoops.service")).read()
    assert "scripts/run_hoops.py config/hoops.toml" in svc and "--live" not in svc and "\nEnvironmentFile" not in svc
    src = open(os.path.join(ROOT, "scripts", "run_hoops.py")).read() + open(os.path.join(ROOT, "pmbot", "hoops.py")).read()
    assert "PRIVATE" not in src and "py_clob" not in src and "place_" not in src and "environ" not in src          # it cannot trade
    from pmbot import notify, ops
    assert "pmbot-hoops" in ops.RESEARCH_UNITS and "pmbot-hoops" in notify.BOTS and ops.STATUS_FILES["pmbot-hoops"] == "data/hoops/status.json"
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    for k in ("START_ONCE", "AUTOSTART"):
        assert "pmbot-hoops" in inst.split(f'\n{k}="')[1].split('"')[0].split()
    up = open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    for f in ("pmbot/hoops.py", "scripts/run_hoops.py", "config/hoops.toml", "config/hoops_model.npz", "config/hoops_lines.npz"):
        assert f in up and os.path.exists(os.path.join(ROOT, f))
    spec = importlib.util.spec_from_file_location("research_export", os.path.join(ROOT, "scripts", "research_export.py"))
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    d = tmp_path / "data" / "hoops" / "games"
    d.mkdir(parents=True)
    for f in ("2026-12-27.jsonl.gz", "2026-12-27.pub.jsonl.gz", "2026-12-28.jsonl"):
        (d / f).write_bytes(b"x")
    (tmp_path / "data" / "hoops" / "summary.txt").write_text("a")
    (tmp_path / "data" / "hoops" / "state.json").write_text("{}")
    assert ex.main(str(tmp_path / "data"), str(tmp_path / "out"), now=1798500000) == 2
    assert sorted(os.path.relpath(os.path.join(r, f), tmp_path / "out") for r, _, fs in os.walk(tmp_path / "out") for f in fs) == ["hoops/games/2026-12-27.pub.jsonl.gz", "hoops/summary.txt"]
