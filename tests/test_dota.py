"""reports/189: the paper logger of the almost decided Dota 2 games (pmbot/dota.py, scripts/run_dota.py)."""
import asyncio
import gzip
import importlib.util
import json
import os
import time

import httpx
import pytest

from pmbot import dota as D
from pmbot import hoops as H

ROOT = os.path.join(os.path.dirname(__file__), "..")
MODEL = os.path.join(ROOT, "config", "dota_model.json")
TOML = os.path.join(ROOT, "config", "dota.toml")
T0 = 1_800_000_000
SLUG = "dota2-xtreme-tt2-2027-01-15"


def runner():
    spec = importlib.util.spec_from_file_location("run_dota", os.path.join(ROOT, "scripts", "run_dota.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def market(ty, q, outs, n, line=None, **kw):
    return {"conditionId": f"0x{n:012d}aa", "sportsMarketType": ty, "question": q, "outcomes": json.dumps(outs), "clobTokenIds": json.dumps([f"{n}1", f"{n}2"]), "line": line, "closed": False,
            "acceptingOrders": True, "feeSchedule": {"rate": 0.05}, "volumeNum": 100.0 * n, "negRisk": False, **kw}


def event(start=T0, **kw):
    x = ["Xtreme Gaming", "Team Tidebound"]
    return {"slug": SLUG, "id": "1606276", "gameId": 1872186, "title": "Dota 2: Xtreme Gaming vs Team Tidebound (BO3) - ESL Challenger China Playoffs", "startTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start)),
            "teams": [{"name": "Team Tidebound", "ordering": "away"}, {"name": "Xtreme Gaming", "ordering": "home", "alias": "XG"}], "eventMetadata": {"league": "ESL Challenger China"},
            "markets": [market("child_moneyline", "Dota 2: Xtreme Gaming vs Team Tidebound - Game 1 Winner", x, 1), market("child_moneyline", "Dota 2: Xtreme Gaming vs Team Tidebound - Game 2 Winner", x, 2),
                        market("moneyline", "Dota 2: Xtreme Gaming vs Team Tidebound (BO3) - ESL Challenger China Playoffs", x, 3), market("totals", "Games Total: O/U 2.5", ["Over", "Under"], 4, 2.5),
                        market("map_handicap", "Game Handicap: Tidebound (-1.5) vs Xtreme Gaming (+1.5)", x[::-1], 5, -1.5), market("kill_over_under_game", "Total Kills O/U 48.5 in Game 1?", ["Over", "Under"], 6, 48.5)], **kw}


# ---------------------------------------------------------------------------------------------------------------- the rule
def test_the_config_loads_and_bad_ones_are_refused(tmp_path):
    c = D.load_cfg(TOML)
    assert c.rules == D.Cfg().rules == H.Cfg().rules == [[0.98, 0.01, 0.90, 0.985], [0.99, 0.005, 0.95, 0.995]]         # F, written down before the look at 16 Nov - 24 Dec
    assert c.wide == D.Cfg().wide == [[0.95, 0.0, 0.90, 0.985]] and c.exec_ms >= 1300 and c.live_every_s == 60 and c.weak_p <= 0.4
    for bad in ("exec_ms = 300", "rules = [[0.5, 0.01, 0.9, 0.98]]", "rules = []", "wide = []", "shares = 1", "live_every_s = 10", "mode = 'live'", "weak_p = 0.8", "hot = 0.99", "final_chance = 1.0",
                "final_chance = 0.98", "pre_spread = 0.5", "stale_s = 10"):
        p = tmp_path / "x.toml"
        p.write_text(bad)
        with pytest.raises((ValueError, TypeError)):
            D.load_cfg(str(p))


def test_the_chance_of_the_running_game():
    m = D.Model(MODEL)
    # the numbers of the fitting code: the file is intact and the arithmetic is the same
    for x, want in (((25, 15000, .5), .9838), ((25, -15000, .5), .0174), ((10, 8000, .5), .9708), ((40, 15000, .6), .9228), ((55, 20000, .5), .874), ((1, 0, .8), .8045), ((33, 12000, .35), .8979)):
        assert m.radiant(*x) == pytest.approx(want, abs=1e-4)
    assert 0.45 < m.radiant(1, 0, 0.5) < 0.55 and m.radiant(1, 0, 0.8) == pytest.approx(0.8, abs=0.03)                   # at the start: the price
    assert m.radiant(10, 5000, 0.5) < m.radiant(10, 9000, 0.5) < m.radiant(10, 15000, 0.5)
    assert m.radiant(45, 15000, 0.5) < m.radiant(25, 15000, 0.5)                                                        # the same lead is worth less late
    assert m.radiant(30, 12000, 0.3) < m.radiant(30, 12000, 0.7)
    assert m.radiant(200, 1e6, 0.5) <= 1 and m.radiant(200, -1e6, 0.5) >= 0
    assert m.gold(0, 1000) == 1000 and m.gold(20, 11000) == pytest.approx(10000) and m.gold(35, 12700) == pytest.approx(10000) and m.gold(90, 16000) == pytest.approx(10000) and m.gold(30, -12200) == pytest.approx(-10000)


def test_the_markets_of_a_series_follow_from_the_running_game():
    g = D.series_of(event())
    leg = {x["cid"][:14]: x for x in g["legs"]}
    g1, g2, ml, tot, hc = (leg[f"0x{n:012d}"] for n in (1, 2, 3, 4, 5))
    p = lambda x, q, a, b, won=None, before=0.5, bo=3: D.chance(x, q, a, b, bo, before, won or {})                       # noqa: E731
    assert p(g1, 0.9, 0, 0) == 0.9 and p(g2, 0.9, 0, 0) is None and p(g2, 0.9, 1, 0, {1: 0}) == 0.9 and p(g1, 0.9, 0, 1, {1: 1}) == 0.0 and p(g1, 0.9, 1, 0, {1: 0}) == 1.0
    assert p(g1, 0.9, 1, 1, {}) is None                                                                                 # 1-1, and we do not know who won the first one
    assert p(ml, 0.9, 1, 1) == pytest.approx(0.9) and p(ml, 0.9, 1, 0) == pytest.approx(0.9 + 0.1 * 0.5) and p(ml, 0.98, 0, 0) == pytest.approx(0.98 * 0.75 + 0.02 * 0.25)
    assert p(ml, None, 2, 0) == 1.0 and p(ml, None, 1, 2) == 0.0
    assert p(tot, 0.99, 1, 0) == pytest.approx(0.01) and p(tot, 0.5, 1, 1) == 1.0 and p(tot, None, 2, 0) == 0.0          # over 2.5 games
    assert p(hc, 0.99, 0, 1) == pytest.approx(0.01) and p(hc, 0.99, 1, 0) == 0.0                                        # Tidebound -1.5: needs 0-2 from Xtreme's side
    assert D.later(0.95) == 0.82 and D.later(None) == 0.5 and D.later(0.25) == 0.3
    assert sum(D.ends(0.7, 0, 0, 5, 0.6).values()) == pytest.approx(1) and D.ends(None, 1, 1, 3, 0.5) == {(2, 1): 0.5, (1, 2): 0.5}
    assert [D.group(x, 0, 0, 3) for x in (g1, ml, tot, hc)] == ["game", "early", "maps", "maps"] and D.group(ml, 1, 1, 3) == "game" and D.group(ml, 1, 0, 3) == "early" and D.group(ml, 0, 0, 1) == "game"


def test_the_series_of_the_exchange():
    g = D.series_of(event())
    assert (g["slug"], g["bo"], g["start"], g["lg"], g["outs"], g["ids"]) == (SLUG, 3, T0, "ESL Challenger China", ["Xtreme Gaming", "Team Tidebound"], ["g1872186", "e1606276"])
    assert g["names"] == [["XG", "Xtreme Gaming"], ["Team Tidebound"]] or g["names"] == [["Xtreme Gaming"], ["Team Tidebound"]]
    assert [(x["kind"], x["line"], x["first"]) for x in g["legs"]] == [("game", 1, 0), ("game", 2, 0), ("series", None, 0), ("total", 2.5, 0), ("handicap", -1.5, 1)]     # no kills
    e = event()
    e["markets"] = [m for m in e["markets"] if m["sportsMarketType"] != "moneyline"]
    assert D.series_of(e) is None and D.series_of({"slug": "will-x-happen", "title": "Will X happen?", "markets": [{"outcomes": '["Yes", "No"]'}]}) is None
    e = event()
    e["markets"][0]["closed"] = True                                                                                    # a market that is over is not looked at any more
    assert [x["line"] for x in D.series_of(e)["legs"] if x["kind"] == "game"] == [2]
    e = event(title="Dota 2: Xtreme Gaming vs Team Tidebound (BO2)")
    e["markets"][2]["question"] = "Dota 2: Xtreme Gaming vs Team Tidebound (BO2)"
    assert D.series_of(e) is None                                                                                       # two games can end in a draw


def test_the_line_of_scores_and_the_names():
    outs = ["Xtreme Gaming", "Team Tidebound"]
    assert D.line_of({"score": "012-005|1-0|Bo3", "homeTeam": "Xtreme Gaming", "awayTeam": "Team Tidebound"}, outs) == ((12, 5), (1, 0), 3)
    assert D.line_of({"score": "012-005|1-0|Bo3", "homeTeam": "Tidebound", "awayTeam": "Xtreme"}, outs) == ((5, 12), (0, 1), 3)
    for bad in ({"score": "1-0", "homeTeam": outs[0], "awayTeam": outs[1]}, {"score": "012-005|1-0|Bo3", "homeTeam": "Nobody", "awayTeam": "Somebody"}, {"score": None}, {}):
        assert D.line_of(bad, outs) is None
    row = lambda r, d: {"team_name_radiant": r, "team_name_dire": d}                                                     # noqa: E731
    n = [["Xtreme Gaming"], ["Team Tidebound"]]
    assert D.side_of(n, row("Xtreme Gaming", "Team Tidebound")) == 0 and D.side_of(n, row("Tidebound", "XTREME GAMING")) == 1
    assert D.side_of(n, row("Xtreme Gaming", "Team Spirit")) is None and D.side_of(n, row(None, "Team Tidebound")) is None
    assert D.side_of([["Stariy Bog Club"], ["NS Club"]], row("Stariy_Bog Club", "NS")) == 0 and D.side_of([["V"], ["Pandilo Brothers"]], row("Pandilo Bros", "V")) == 1
    assert D.side_of([["Spirit Academy"], ["Eclipse"]], row("Team Spirit", "Natus Vincere")) is None


# ---------------------------------------------------------------------------------------------------------------- the logger
class Clock:
    """time.time() of the runner, moved by hand (asyncio keeps its own clock)."""

    def __init__(self, monkeypatch, mod):
        self.t = float(T0)
        fake = type("T", (), {"time": lambda _=None: self.t, "strftime": staticmethod(time.strftime), "gmtime": staticmethod(time.gmtime)})
        monkeypatch.setattr(mod, "time", fake)
        monkeypatch.setattr(mod.RH, "time", fake)


def cfg(tmp_path, **kw):
    c = D.load_cfg(TOML)
    c.out_dir, c.model, c.exec_ms, c.retry_s = str(tmp_path / "dota"), MODEL, 0, 0.05                                     # (load_cfg refuses such an exec_ms: only for the test)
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


def start(mod, c, clock):
    """A bot that follows the series from a quarter of an hour before it."""
    bot = mod.Bot(c)
    g = D.series_of(event())
    bot.lines[SLUG] = g.pop("legs")
    bot.games[SLUG] = {**g, "p": {}}
    clock.t = T0 - 600
    bot.watch()
    L = bot.live[SLUG]

    def say(dt, score, **k):
        clock.t = T0 + dt
        bot.on_line(SLUG, L, {"score": score, "homeTeam": "Xtreme Gaming", "awayTeam": "Team Tidebound", "live": True, **k})

    def od(dt, gt, lead, mid=1, xg_radiant=True, over=0, kills=(9, 4)):
        clock.t = T0 + dt
        r, d = ("Xtreme Gaming", "Tidebound") if xg_radiant else ("Tidebound", "Xtreme Gaming")
        bot.on_list([{"match_id": 7, "league_id": 0}, {"match_id": 8, "league_id": 5, "team_name_radiant": "Other", "team_name_dire": "Game", "game_time": 100},
                     {"match_id": mid, "league_id": 5, "team_name_radiant": r, "team_name_dire": d, "game_time": gt, "radiant_lead": lead, "radiant_score": kills[0], "dire_score": kills[1],
                      "deactivate_time": over}], clock.t)
    return bot, L, say, od


def leg(L, n):
    return L.legs[f"0x{n:012d}aa"]


def test_a_series_from_the_first_price_to_the_last_game(tmp_path, monkeypatch):
    mod = runner()
    monkeypatch.setattr(mod.RH, "RACE_S", (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    clock = Clock(monkeypatch, mod)
    c = cfg(tmp_path)

    async def wait(bot, key, n=1):
        for _ in range(4000):                                                                                           # not a fixed time: a busy server must not fail a test
            if (bot.pos.get(key) or {}).get("n", 0) >= n:
                break
            await asyncio.sleep(0.002)
        return bot.pos[key]

    async def go():
        bot, L, say, od = start(mod, c, clock)
        assert set(bot.tok) == {"11", "12", "21", "22", "31", "32"} and not bot.ltok                                     # the winners' books are heard from the start
        bot.on_book(book("11", [(0.60, 50)], [(0.62, 50)]))
        bot.sample(L, T0 + 100)
        assert L.maps is None and bot.chance(leg(L, 1), L)[2] == "no score"
        say(120, "000-000|0-0|Bo3")
        assert bot.chance(leg(L, 1), L)[2] == "no game" and not bot.games[SLUG].get("seen")
        od(200, 0, 0)                                                                                                    # the heroes are being chosen
        assert L.runs["1"]["n"] is None
        od(320, 45, 300)
        assert L.runs["1"]["n"] == 1 and bot.games[SLUG]["p"] == {"1": 0.61, "0": 0.61} and bot.games[SLUG]["seen"]
        assert bot.chance(leg(L, 1), L)[2] == "too early"
        od(320 + 25 * 60, 45 + 25 * 60, 14000)                                                                           # 14 000 ahead after 25 minutes
        side, ch, x = bot.chance(leg(L, 1), L)
        assert side == 0 and 0.95 < ch < 0.975 < x["raw"] and x["game"] == 1 and x["minute"] == 25.8 and x["group"] == "game" and x["lead"] == 14000
        assert bot.chance(leg(L, 2), L)[0] is None and leg(L, 4).hot is None and leg(L, 5).hot == 1                       # Tidebound -1.5 is nearly lost: its other side is watched
        assert bot.ltok == {"52": (leg(L, 5), 1)}
        bot.on_book(book("11", [(0.93, 50)], [(0.94, 40), (0.97, 500)]))
        key = {r: f"{SLUG}|{leg(L, 1).cid[:14]}|{r}" for r in "FW"}
        p = await wait(bot, key["W"])
        assert (p["n"], p["side"], p["team"], p["rule"], p["group"], p["kind"], p["line"], p["game"]) == (40, 0, "Xtreme Gaming", "W", "game", "game", 1, 1)       # W buys, F waits for 98 %
        assert not (bot.pos.get(key["F"]) or {}).get("n") and p["cost"] == pytest.approx(40 * (0.94 + 0.05 * 0.94 * 0.06), abs=1e-4)
        clock.t += 10
        od(320 + 28 * 60, 45 + 28 * 60, 22000)
        side, ch, x = bot.chance(leg(L, 1), L)
        assert ch > 0.985
        bot.on_book(book("11", [(0.95, 50)], [(0.96, 30), (0.99, 500)]))
        p = await wait(bot, key["F"], 30)
        assert p["n"] == 30 and p["rule"] == "F" and bot.pos[key["W"]]["n"] == 70                                        # each rule has its own purse
        # the game ends: the clock stands still, the exchange counts it
        od(320 + 31 * 60, 45 + 29 * 60, 30000, over=5)
        clock.t += c.stale_s + 5
        assert bot.chance(leg(L, 1), L)[2] == "no list"
        od(320 + 34 * 60, 45 + 29 * 60, 30000, over=5)
        assert bot.chance(leg(L, 1), L)[2] == "stands still"
        say(320 + 35 * 60, "000-000|1-0|Bo3")
        assert L.won == {1: 0} and bot.chance(leg(L, 1), L)[:2] == (0, c.final_chance) and bot.chance(leg(L, 1), L)[2]["group"] == "over"
        assert bot.chance(leg(L, 5), L)[:2] == (1, c.final_chance) and bot.chance(leg(L, 3), L)[0] is None               # -1.5 is lost; the winner of the series is open
        # the second game, sides changed: Xtreme is far behind on the dire side
        bot.on_book(book("21", [(0.55, 50)], [(0.57, 50)]))
        bot.sample(L, T0 + 3000)
        od(3100, 60, -200, mid=2, xg_radiant=False)
        assert L.runs["2"]["n"] == 2 and bot.games[SLUG]["p"]["2"] == 0.56
        od(3100 + 30 * 60, 60 + 30 * 60, 25000, mid=2, xg_radiant=False)
        side, ch, x = bot.chance(leg(L, 2), L)
        assert side == 1 and ch > 0.98 and x["lead"] == -25000 and x["maps"] == [1, 0]
        side, ch, x = bot.chance(leg(L, 4), L)
        assert side == 0 and ch > 0.98 and x["group"] == "maps" and leg(L, 4).hot == 0                                   # it will go to a third game
        assert bot.chance(leg(L, 3), L)[1] < 0.7
        say(5000, "000-000|1-1|Bo3")
        assert L.won == {1: 0, 2: 1} and bot.chance(leg(L, 4), L)[:2] == (0, c.final_chance)
        # the last game has no market of its own: the price before it is the one of the series
        bot.on_book(book("31", [(0.48, 50)], [(0.50, 50)]))
        bot.sample(L, T0 + 5200)
        od(5300, 70, 0, mid=3)
        assert L.runs["3"]["n"] == 3 and bot.games[SLUG]["p"]["3"] == 0.49
        od(5300 + 30 * 60, 70 + 30 * 60, 26000, mid=3)
        side, ch, x = bot.chance(leg(L, 3), L)
        assert side == 0 and ch > 0.985 and x["group"] == "game" and x["game"] == 3
        say(7300, "000-000|2-1|Bo3", ended=True)
        assert L.final_t and bot.chance(leg(L, 3), L)[:2] == (0, c.final_chance)
        clock.t += c.final_s + 5
        bot.watch()
        assert SLUG not in bot.live and not bot.tok and bot.games[SLUG]["over"] and bot.cover == {"series": 1, "seen": 1, "lines": 1}
        bot.watch()
        assert SLUG not in bot.live                                                                                      # it does not come back
        await asyncio.gather(*bot.tasks, return_exceptions=True)
        bot.save()
        return bot
    bot = asyncio.run(go())
    bot.f.close()
    o, s, m, y = rows(c, "o"), rows(c, "s"), rows(c, "m"), rows(c, "y")
    assert {(r["ru"], r["o"]) for r in o} == {("F", 0), ("W", 0)} and [r["found"] for r in m] == ["1", "2", "3"] and [r["maps"] for r in y] == [[0, 0], [1, 0], [1, 1], [2, 1]]
    assert [r["n"] for r in s if r["m"] == "2"] == [2, 2] and all(r["q"] is not None for r in s if r["gt"] > 100 and not r["over"])
    st = json.loads((tmp_path / "dota" / "state.json").read_text())
    assert set(st) == {"games", "pos", "cover"} and st["games"][SLUG]["p"] == {"0": 0.61, "1": 0.61, "2": 0.56, "3": 0.49}
    head = (tmp_path / "dota" / "positions.csv").read_text().split("\n")
    assert head[0].startswith("slug,lg,rule,group,kind,line,day") and len([x for x in head[1:] if x]) == 2
    again = mod.Bot(c)                                                                                                   # a restart keeps the bets and the counts
    assert again.pos == bot.pos and again.cover == bot.cover
    t = (tmp_path / "dota" / "summary.txt").read_text()
    assert "состояние игры видно в 1 сериях из 1 сыгранных, счёт биржи в 1" in t


def test_what_we_do_not_know_is_not_traded(tmp_path, monkeypatch):
    mod = runner()
    clock = Clock(monkeypatch, mod)
    bot, L, say, od = start(mod, cfg(tmp_path), clock)
    od(1800, 1500, 20000)                                                                                                # a big lead, but the exchange has not said the score of the series yet
    assert bot.chance(leg(L, 1), L)[2] == "no score" and L.runs["1"]["n"] is None
    say(1810, "000-000|1-1|Bo3")                                                                                         # we came in the middle of the series: who won the first two?
    assert L.won == {} and L.runs["1"]["n"] == 3 and bot.chance(leg(L, 1), L)[0] is None
    side, ch, x = bot.chance(leg(L, 3), L)
    assert side == 0 and x["before"] is None and x["game"] == 3
    m = bot.model
    assert ch == pytest.approx(m.radiant(25, m.gold(25, 20000), 0.35), abs=1e-4)                                         # no price before the game: the careful one
    # the next game shows up before the exchange has counted this one: it has no number, nothing is bought
    od(3000, 1500, 20000, over=9)
    od(3600, 300, 9000, mid=2)
    assert L.runs["2"]["n"] is None and bot.chance(leg(L, 3), L)[2] in ("stands still", "no game")
    # a line that jumps by two or goes back: only what the score alone says
    say(3700, "000-000|1-0|Bo3")
    assert L.won == {1: 0} and L.maps == (1, 0)
    # a game that had ended before we saw it is never the running one
    bot2, L2, say2, od2 = start(mod, cfg(tmp_path / "b"), clock)
    say2(100, "000-000|0-0|Bo3")
    od2(200, 2400, 40000, mid=9, over=77)
    assert L2.runs["9"]["n"] is None and bot2.chance(leg(L2, 1), L2)[2] == "no game"
    say2(300, "nonsense")
    assert L2.maps == (0, 0)
    say2(400, "000-000|0-0|Bo5")                                                                                         # another length of the series than in its name: not ours
    assert L2.maps == (0, 0)
    for b in (bot, bot2):
        b.f.close()


def test_series_are_found_and_settled_from_gamma(tmp_path):
    mod = runner()
    c = cfg(tmp_path)
    t0 = time.time()
    ev = event(start=t0 + 100)
    closed = {"on": False}

    def answer(req):
        q = dict(req.url.params)
        if q.get("slug"):
            assert q["slug"] == SLUG
            return httpx.Response(200, json=[{**ev, "markets": [{**ev["markets"][0], "closed": closed["on"], "outcomePrices": '["1", "0"]', "closedTime": "2027-01-15 17:10:00+00"}]}])
        assert q["closed"] == "false" and q["tag_id"] == "102366" and req.url.path.endswith("/events/keyset")
        return httpx.Response(200, json={"events": [ev, {"slug": "will-a-dota-team-disband", "markets": []}, {**ev, "slug": "far", "startTime": "2036-01-01T00:00:00Z"}], "next_cursor": None})

    async def go():
        bot = mod.Bot(c)
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as cl:
            await bot.discover(cl)
            assert list(bot.games) == [SLUG] and "legs" not in bot.games[SLUG] and len(bot.lines[SLUG]) == 5
            bot.watch()
            ev["score"] = "000-000|1-0|Bo3"                                                                              # Gamma repeats the score: enough after a restart in the middle
            await bot.discover(cl)
            assert bot.live[SLUG].maps == (1, 0) and bot.live[SLUG].won == {1: 0}
            for r in "FW":
                bot.pos[f"k{r}"] = {"slug": SLUG, "lg": "x", "kind": "game", "line": 1, "cid": ev["markets"][0]["conditionId"], "day": "2027-01-15", "n": 40, "cost": 38.8, "orders": 1, "filled": 1, "side": 0,
                                    "t": t0, "chance": 0.99, "rule": r, "group": "game"}
            bot.games[SLUG]["start"] = t0 - 7000
            await bot.settle(cl)
            assert "pay" not in bot.pos["kF"]
            closed["on"] = True
            await bot.settle(cl)
            assert bot.pos["kF"]["pay"] == bot.pos["kW"]["pay"] == 1.0
            bot.save()
        bot.f.close()
    asyncio.run(go())
    t = (tmp_path / "dota" / "summary.txt").read_text()
    assert t.count("итог +1.20$ на 40 акций") == 2 and "идущая игра решает рынок: 1 / 0" in t


def test_opendota_is_asked_once_a_minute_and_only_while_a_series_runs(tmp_path, monkeypatch):
    mod = runner()
    clock = Clock(monkeypatch, mod)
    asked, slept = [], []

    def answer(req):
        asked.append(clock.t)
        return httpx.Response(429 if len(asked) == 3 else 200, json=[])

    async def go():
        bot, L, say, od = start(mod, cfg(tmp_path), clock)

        async def sleep(s):
            slept.append(s)
            clock.t += s
            if len(slept) > 40:
                bot.stop.set()
        bot._sleep = sleep
        clock.t = T0 - 850                                                                                               # nothing to ask yet
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as cl:
            await bot.live_loop(cl)
        bot.f and bot.f.close()
    asyncio.run(go())
    assert asked[0] >= T0 - 300 and all(b - a >= 59 for a, b in zip(asked, asked[1:])) and all(round(t % 60) == 38 for t in asked)
    assert asked[3] - asked[2] >= 600                                                                                    # too many questions: ten minutes of silence


# ---------------------------------------------------------------------------------------------------------------- the exam and the unit on the server
def done(n, lost, price=0.95, rule="F", **kw):
    return [{"slug": f"s{i}", "rule": rule, "group": "game", "t": T0 + 3600 * i, "day": "2027-01-15", "n": 10, "cost": 10 * price, "chance": 0.985, "side": 0, "pay": 0.0 if i < lost else 1.0, "orders": 1, "filled": 1, **kw}
            for i in range(n)]


def test_the_exam_was_written_before_the_first_bet():
    assert D.EXAM["F"] == {"first": 100, "lost_first": 5, "bets": 200, "lost_pass": 3, "lost_close": 7, "last": 400, "lost_last": 8}
    assert D.EXAM["W"] == {"first": 200, "lost_first": 10, "bets": 200, "lost_pass": 5, "lost_close": 10, "last": 400, "lost_last": 13}
    e = lambda n, lost, rule="F", **kw: D.exam(done(n, lost, **kw), rule)                                                # noqa: E731
    assert e(40, 1) == (40, 1, None) and e(60, 5) == (60, 5, "не сдан") and e(200, 3) == (200, 3, "сдан") and e(200, 4) == (200, 4, None) and e(200, 7)[2] == "не сдан"
    assert e(200, 3, price=0.98)[2] is None and e(400, 8, price=0.95)[2] == "не сдан"                                     # (8 lost among the first 200)
    late = done(400, 0)
    for i in (5, 50, 150, 199, 250, 300, 350, 399):
        late[i]["pay"] = 0.0
    assert D.exam(late, "F") == (400, 8, "сдан") and D.exam(late, "W")[2] == "сдан"
    late[398]["pay"] = 0.0
    assert D.exam(late, "F")[2] == "не сдан"
    assert e(200, 5, "W") == (200, 5, "сдан") and e(200, 10, "W")[2] == "не сдан" and e(199, 9, "W")[2] is None


def test_the_summary():
    ps = done(3, 1) + done(2, 0, rule="W") + [{**done(1, 1)[0], "slug": "early", "group": "early"}]
    s = D.summarize({f"{p['slug']}|{p['rule']}|{p['group']}": p for p in ps}, D.Cfg(), 1.0, live=2, cover={"series": 4, "seen": 3, "lines": 4})
    assert s["rules"]["F"]["exam"] == (3, 1, None) and s["rules"]["F"]["all"]["games"] == 4 and s["rules"]["W"]["all"]["lost"] == 0 and s["all"]["games"] == 4      # the group "early" does not sit the exam
    t = D.text(s, D.Cfg())
    assert "строгое правило" in t and "широкое правило" in t and "вне экзамена): 1 / 1 проиграно" in t and "в 3 сериях из 4 сыгранных" in t
    assert "заявок 0" in D.text(D.summarize({}, D.Cfg(), 1.0), D.Cfg())


def test_unit_file_registration_and_export(tmp_path):
    svc = open(os.path.join(ROOT, "deploy", "pmbot-dota.service")).read()
    assert "scripts/run_dota.py config/dota.toml" in svc and "--live" not in svc and "\nEnvironmentFile" not in svc
    src = open(os.path.join(ROOT, "scripts", "run_dota.py")).read() + open(os.path.join(ROOT, "pmbot", "dota.py")).read()
    assert "PRIVATE" not in src and "py_clob" not in src and "place_" not in src and "environ" not in src                # it cannot trade
    from pmbot import notify, ops
    assert "pmbot-dota" in ops.RESEARCH_UNITS and "pmbot-dota" in notify.BOTS and ops.STATUS_FILES["pmbot-dota"] == "data/dota/status.json"
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    for k in ("START_ONCE", "AUTOSTART"):
        assert "pmbot-dota" in inst.split(f'\n{k}="')[1].split('"')[0].split()
    up = open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    for f in ("pmbot/dota.py", "scripts/run_dota.py", "config/dota.toml", "config/dota_model.json"):
        assert f in up and os.path.exists(os.path.join(ROOT, f))
    spec = importlib.util.spec_from_file_location("research_export", os.path.join(ROOT, "scripts", "research_export.py"))
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    d = tmp_path / "data" / "dota" / "games"
    d.mkdir(parents=True)
    for f in ("2027-01-15.jsonl.gz", "2027-01-15.pub.jsonl.gz", "2027-01-16.jsonl"):
        (d / f).write_bytes(b"x")
    (tmp_path / "data" / "dota" / "summary.txt").write_text("a")
    (tmp_path / "data" / "dota" / "state.json").write_text("{}")
    assert ex.main(str(tmp_path / "data"), str(tmp_path / "out"), now=1800100000) == 2
    assert sorted(os.path.relpath(os.path.join(r, f), tmp_path / "out") for r, _, fs in os.walk(tmp_path / "out") for f in fs) == ["dota/games/2027-01-15.pub.jsonl.gz", "dota/summary.txt"]
