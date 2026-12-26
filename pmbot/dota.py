"""Almost decided Dota 2 games, "Почти решённая игра (Dota 2)" (reports/189): PAPER only, no orders, no keys.

The rule under test is the one of reports/173 in another sport. Late in a game the almost certain side is sold too cheaply. The state of the game is
public (OpenDota's list of live league games: minute, lead, score of the kills, once a minute, 30-100 s behind the game), the score of the series
comes from the exchange's own line of scores. The chance of the running game (`Model`: minute, gold lead and the price before the game, fitted on
45 611 league games, no prices of the exchange in it) decides every market of the series: the winner of the game, the winner of the series, the
handicap and the number of games (`chance`). Two rules, each with bets of its own, one bet a market, held to the resolution:

  F  chance >= 98 % at an ask of 0.90-0.985 with >= 1 c left after the fee, or >= 99 % at 0.95-0.995 with >= 0.5 c
  W  chance >= 95 % at an ask of 0.90-0.985 that is not above the chance after the fee

Evidence on public trades (state 60 s old, one bet a market): F, written down before the look, 16 Nov - 24 Dec 2026 184 bets / 1 lost / +2.8 c a share
(t 5.0), before it 245 / 3 / +2.3; with only what this bot sees (no buildings) 163 / 1 / +3.0 and 234 / 5 / +1.4. W was chosen with those trades in
view and tested on League of Legends: 2 390 / 66 / +2.3 c (t 6.3). It is not a race: a state three minutes old gives the same.

What the trades cannot show and this logger measures: what the real books offer, and how good OpenDota's live list is in the bigger leagues. Its lead
is the net worth, which grows faster than the earned gold the model knows (the loser dies more often): `scale` divides it by what 663 finished games
showed at their end, the careful side.
"""
import difflib
import functools
import json
import math
import re
import tomllib
import unicodedata
from dataclasses import dataclass, field, fields

from pmbot import hoops as H

UA = H.UA
_list, parse_t, payout, take, allowed = H._list, H.parse_t, H.payout, H.take, H.allowed
EPS = 0.0005


# ---------------------------------------------------------------------------------------------------------------- configuration
@dataclass
class Cfg:
    out_dir: str = "data/dota"
    model: str = "config/dota_model.json"
    tag: int = 102366              # Gamma's tag "dota-2"
    rules: list = field(default_factory=lambda: [[0.98, 0.01, 0.90, 0.985], [0.99, 0.005, 0.95, 0.995]])   # F: chance, margin after the fee, ask from, to
    wide: list = field(default_factory=lambda: [[0.95, 0.0, 0.90, 0.985]])                                  # W, apart from F
    final_chance: float = 0.9995   # of a side the score of the series has already decided
    hot: float = 0.93              # the books of handicaps and totals one side of which has at least this chance are watched
    weak_p: float = 0.35           # the price before the game of the side that leads, when none was seen
    pre_spread: float = 0.10       # a book at most this wide gives that price
    min_minute: float = 1.0
    shares: float = 100.0          # a market at most
    min_usd: float = 1.05
    max_open_usd: float = 10000.0
    exec_ms: int = 1300            # our way to the exchange 0.3 s + the taker hold of the sports markets 1 s
    retry_s: float = 5.0
    min_shares: float = 5.0        # offered at a fitting price
    live_every_s: int = 60         # OpenDota makes a new list once a minute, about 33 s past it
    live_at_s: int = 38            # ... so ask then
    stale_s: float = 150.0         # a game whose clock stood still for longer is paused, over or lost to us
    fetch_age_s: float = 150.0     # the last good list may be this old
    lag_s: float = 40.0            # how far the list is behind the game, for the price "right before it"
    before_s: int = 900
    final_s: int = 600             # books after the end of the series
    long_h: float = 12.0           # a series is given up this long after its planned start
    discover_every_s: int = 600
    settle_every_s: int = 300
    horizon_h: float = 30.0
    keep_days: float = 4.0
    wallet_usd: float = 300.0


def load_cfg(path):
    raw = tomllib.load(open(path, "rb"))
    bad = set(raw) - {f.name for f in fields(Cfg)}
    if bad:
        raise ValueError(f"unknown keys in {path}: {sorted(bad)}")
    c = Cfg(**raw)
    for r in [*c.rules, *c.wide]:
        if len(r) != 4 or not (0.9 <= r[0] < 1 and 0 <= r[1] < 0.1 and 0.5 <= r[2] < r[3] < 1):
            raise ValueError(f"bad rule {r}: [chance 0.9-1, margin 0-0.1, ask from >= 0.5, to < 1]")
    if not c.rules or not c.wide or not (0.5 <= c.hot <= min(r[0] for r in [*c.rules, *c.wide])):
        raise ValueError("rules and wide must not be empty, hot is at most the lowest chance in them")
    if not (max(r[0] for r in c.rules) < c.final_chance < 1):
        raise ValueError("final_chance: above every rule and below 1")
    if c.exec_ms < 1000:
        raise ValueError("exec_ms >= 1000: a taker order waits a second in the sports markets")
    if c.live_every_s < 60:
        raise ValueError("live_every_s >= 60: OpenDota's list is new once a minute, and 2 000 questions a day are free")
    if not (0 < c.weak_p <= 0.5 and 0 < c.pre_spread <= 0.2 and c.min_minute >= 0 and c.stale_s >= 90 and c.fetch_age_s >= 90):
        raise ValueError("weak_p 0-0.5, pre_spread 0-0.2, min_minute >= 0, stale_s and fetch_age_s >= 90 (the list comes once a minute)")
    if not (c.shares >= 5 and c.min_shares >= 1 and c.max_open_usd > 0 and c.retry_s >= 1):
        raise ValueError("shares >= 5, min_shares >= 1, max_open_usd > 0, retry_s >= 1")
    return c


# ---------------------------------------------------------------------------------------------------------------- the chance
def _hats(m, knots):
    """Weights of the knots at minute m (piecewise linear)."""
    m = min(max(m, knots[0]), knots[-1])
    i = 0
    while i < len(knots) - 2 and m >= knots[i + 1]:
        i += 1
    f = (m - knots[i]) / (knots[i + 1] - knots[i])
    h = [0.0] * len(knots)
    h[i], h[i + 1] = 1 - f, f
    return h


class Model:
    """P(the radiant side wins the running game): a logistic model whose weights move with the minute (config/dota_model.json, reports/189_tools)."""

    def __init__(self, path):
        z = json.load(open(path))
        self.kn, self.kc, self.b, self.c0, self.scale = z["KN"], z["KC"], z["b"], z["c0"], z["scale"]

    def gold(self, minute, lead):
        """The live lead (net worth) as a lead of earned gold: divided by how much larger it was at the end of games of this length."""
        s = self.scale
        i = next((i for i in range(len(s) - 1) if minute < s[i + 1][0]), None)
        if i is None:
            return lead / s[-1][1]
        (a, x), (b, y) = s[i], s[i + 1]
        return lead / (x + (y - x) * max(0.0, minute - a) / (b - a))

    def radiant(self, minute, lead, before):
        """minute of the game, lead = earned gold of the radiant minus the dire side, before = the price of the radiant side right before the game."""
        a, c, g = _hats(minute, self.kn), _hats(minute, self.kc), lead / 1e4
        p = min(max(before, 0.03), 0.97)
        s = math.log(p / (1 - p)) / self.c0
        f = [x * g for x in a] + [x * g * abs(g) for x in c] + [x * s for x in c] + c
        z = sum(x * y for x, y in zip(f, self.b))
        return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


@functools.lru_cache(20000)
def finals(need, a, b, r):
    """((score, chance), ...) of every final score of a series that stands a:b, when the first team wins each later game with chance r."""
    if a == need or b == need:
        return (((a, b), 1.0),)
    d = {}
    for part, w in ((finals(need, a + 1, b, r), r), (finals(need, a, b + 1, r), 1 - r)):
        for k, p in part:
            d[k] = d.get(k, 0.0) + w * p
    return tuple(d.items())


def later(before):
    """The first team's chance in the later games: its price before the first one, drawn to the middle (as in the study)."""
    return round(0.5 + (min(max(0.5 if before is None else before, 0.1), 0.9) - 0.5) * 0.8, 2)


def ends(q, a, b, best_of, before):
    """{final score: chance}; q = the first team's chance in the running game (None between two games)."""
    need = (best_of + 1) // 2
    if max(a, b) >= need:
        return {(a, b): 1.0}
    r = later(before)
    d = {}
    for part, w in ((finals(need, a + 1, b, r), r if q is None else q), (finals(need, a, b + 1, r), 1 - (r if q is None else q))):
        for k, p in part:
            d[k] = d.get(k, 0.0) + w * p
    return d


def chance(leg, q, a, b, best_of, before, won):
    """Chance of the first outcome of a market in the state a:b of the series, None when nothing is known.
    leg: a dict of legs_of; q: the first team's chance in the running game or None; won: {number of a game: 0 / 1, the team that won it}."""
    kind, n = leg["kind"], a + b + 1
    if kind == "game":
        if leg["line"] in won:
            return 1.0 if won[leg["line"]] == 0 else 0.0
        return q if leg["line"] == n and max(a, b) < (best_of + 1) // 2 else None
    d = ends(q, a, b, best_of, before)
    if kind == "series":
        return sum(p for (x, y), p in d.items() if x > y)
    if kind == "total":
        return sum(p for (x, y), p in d.items() if x + y > leg["line"])
    if kind == "handicap":                                       # the line belongs to the first outcome of the market, which may be the second team
        s = 1 if leg["first"] == 0 else -1
        return sum(p for (x, y), p in d.items() if s * (x - y) + leg["line"] > 0)
    return None


def group(leg, a, b, best_of):
    """Where a bet counts: "game" (the running game decides the market: its winner, or the series in the last game), "early" (the winner of the series
    while an earlier game runs: weak in the study), "maps" (handicap and number of games)."""
    if leg["kind"] == "game" or leg["kind"] == "series" and a == b == (best_of + 1) // 2 - 1:
        return "game"
    return "early" if leg["kind"] == "series" else "maps"


# ---------------------------------------------------------------------------------------------------------------- the exchange's series
BO = re.compile(r"\(BO(\d)\)", re.I)
GAME = re.compile(r"\bGame (\d) Winner\b", re.I)


def series_of(e):
    """One Dota 2 series of the exchange as a plain dict with its markets ("legs"), None for anything else."""
    teams = sorted(e.get("teams") or (), key=lambda t: t.get("ordering") != "home")
    start = parse_t(e.get("startTime"))
    ms = e.get("markets") or ()
    ml = next((m for m in ms if m.get("sportsMarketType") == "moneyline"), None)
    bo = BO.search((ml or {}).get("question") or e.get("title") or "")
    if start is None or ml is None or not bo or int(bo.group(1)) not in (1, 2, 3, 5, 7):
        return None
    outs = _list(ml.get("outcomes"))
    if not outs or len(outs) != 2 or int(bo.group(1)) == 2:
        return None
    names = [{outs[0]}, {outs[1]}]
    for t in teams:                                              # the other names of the two teams go to the outcome they look like
        v = [x for x in (t.get("name"), t.get("alias")) if x]
        if v:
            s = [max(alike(x, o) for x in v) for o in outs]
            if max(s) >= 0.6 and abs(s[0] - s[1]) > 0.1:
                names[0 if s[0] > s[1] else 1].update(v)
    legs = [x for x in (leg_of(m, outs) for m in ms) if x]
    if not any(x["kind"] == "series" for x in legs):
        return None
    if int(bo.group(1)) == 1:                                    # one game: the winner of the series is the winner of the game
        legs = [x for x in legs if x["kind"] == "series"]
    return {"slug": e.get("slug"), "lg": ((e.get("eventMetadata") or {}).get("league") or "?")[:40], "start": start, "bo": int(bo.group(1)), "outs": outs,
            "names": [sorted(x) for x in names], "ids": H.ids_of(e), "legs": legs}


def leg_of(m, teams):
    """One market of a series: {cid, kind: series / game / handicap / total, line (the number of the game for "game"), first (which team the first
    outcome is), toks, outs, fee, vol, nr, q}, None when it is another kind."""
    toks, outs, ty, q = _list(m.get("clobTokenIds")), _list(m.get("outcomes")), m.get("sportsMarketType"), m.get("question") or ""
    if not toks or len(toks) != 2 or not outs or len(outs) != 2 or m.get("closed") or m.get("acceptingOrders") is False:
        return None
    line, first = None, 0
    if ty == "moneyline" and outs == teams:
        kind = "series"
    elif ty == "child_moneyline" and GAME.search(q) and outs == teams:
        kind, line = "game", int(GAME.search(q).group(1))
    elif ty == "totals" and outs == ["Over", "Under"] and H._num(m.get("line")) % 1 == 0.5:
        kind, line = "total", float(m["line"])
    elif ty == "map_handicap" and set(outs) == set(teams) and abs(H._num(m.get("line"))) % 1 == 0.5:
        kind, line, first = "handicap", float(m["line"]), teams.index(outs[0])
    else:
        return None
    fs = m.get("feeSchedule") or {}
    return {"cid": m.get("conditionId"), "kind": kind, "line": line, "first": first, "toks": [str(t) for t in toks], "outs": outs,
            "fee": float(fs["rate"]) if fs.get("rate") is not None else 0.05, "vol": float(m.get("volumeNum") or 0), "nr": bool(m.get("negRisk")), "q": q}


SCORE = re.compile(r"^\s*(\d+)-(\d+)\s*\|\s*(\d+)-(\d+)\s*\|\s*Bo(\d)\s*$", re.I)


def line_of(j, outs):
    """The exchange's own line of scores ("012-005|1-0|Bo3", home team first) -> (kills, games of our two outcomes, best of), None when it is not
    clear which team is which."""
    r = SCORE.match(str(j.get("score") or ""))
    if not r:
        return None
    x = [int(v) for v in r.groups()]
    h, w = j.get("homeTeam") or "", j.get("awayTeam") or ""
    s = [min(alike(h, outs[0]), alike(w, outs[1])), min(alike(h, outs[1]), alike(w, outs[0]))]
    if max(s) < 0.5 or abs(s[0] - s[1]) < 0.1:
        return None
    k = 1 if s[0] > s[1] else -1
    return tuple(x[0:2][::k]), tuple(x[2:4][::k]), x[4]


# ---------------------------------------------------------------------------------------------------------------- OpenDota's live games
WORDS = re.compile(r"\b(team|e-?sports?|gaming|club|dota ?2?|gg|the)\b")


@functools.lru_cache(20000)
def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower().replace("_", " "))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^\w]+", "", WORDS.sub(" ", s)) or re.sub(r"[^\w]+", "", s)


@functools.lru_cache(50000)
def alike(a, b):
    """How much two names of a team look the same, 0-1."""
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if min(len(a), len(b)) >= 4 and (a in b or b in a):
        return 0.9
    return difflib.SequenceMatcher(None, a, b).ratio()


def side_of(names, row):
    """Which of our two outcomes plays the radiant side in a game of OpenDota's list (0 / 1), None when it is another match."""
    r, d = row.get("team_name_radiant"), row.get("team_name_dire")
    if not r or not d:
        return None
    s = [[max(alike(x, y) for x in ns) for y in (r, d)] for ns in names]        # s[outcome][radiant, dire]
    fit = [min(s[0][0], s[1][1]), min(s[0][1], s[1][0])]
    if max(fit) < 0.6 or abs(fit[0] - fit[1]) < 0.1:
        return None
    return 0 if fit[0] > fit[1] else 1


# ---------------------------------------------------------------------------------------------------------------- the paper results
EXAM = {"F": {"first": 100, "lost_first": 5, "bets": 200, "lost_pass": 3, "lost_close": 7, "last": 400, "lost_last": 8},
        "W": {"first": 200, "lost_first": 10, "bets": 200, "lost_pass": 5, "lost_close": 10, "last": 400, "lost_last": 13}}
MIN_C = 1.0                                                      # cents a share a passed exam needs


def exam(done, rule):
    """The rules of the paper exam, written on 26 Dec 2026 before the first bet; done: settled bets of one rule without the group "early", in time order.
    Break-even is a loss in ~28 bets for F and in ~20 for W; the trades had one in 66 and one in 43. Returns (bets counted, lost, verdict or None)."""
    x = EXAM[rule]

    def lost(ps):
        return sum(1 for p in ps if p["pay"] < 0.5)

    def cents(ps):
        return 100 * sum(p["n"] * p["pay"] - p["cost"] for p in ps) / max(1, sum(p["n"] for p in ps))
    a, b, c = done[:x["first"]], done[:x["bets"]], done[:x["last"]]
    if lost(a) >= x["lost_first"] or lost(b) >= x["lost_close"]:
        return len(b), lost(b), "не сдан"
    if len(b) < x["bets"]:
        return len(b), lost(b), None
    if lost(b) <= x["lost_pass"] and cents(b) >= MIN_C:
        return len(b), lost(b), "сдан"
    if lost(c) > x["lost_last"]:
        return len(c), lost(c), "не сдан"
    if len(c) < x["last"]:
        return len(c), lost(c), None
    return len(c), lost(c), "сдан" if cents(c) >= MIN_C else "не сдан"


GROUPS = {"game": "идущая игра решает рынок", "maps": "фора и число игр", "over": "рынок уже решён счётом серии", "early": "вся серия, пока идёт не последняя игра (вне экзамена)"}


def summarize(pos, cfg, now, live=0, cover=None):
    """Totals over the positions, both rules apart."""
    done = sorted((p for p in pos.values() if p.get("pay") is not None and p.get("n")), key=lambda p: p["t"])
    s = {"t": round(now), "games": len(done), "open": sum(1 for p in pos.values() if p.get("n") and p.get("pay") is None), "live": live, "cover": cover or {}, "rules": {}}
    s.update(orders=sum(p.get("orders", 0) for p in pos.values()), filled=sum(p.get("filled", 0) for p in pos.values()), windows=len(pos))
    for rule in ("F", "W"):
        d = [p for p in done if p["rule"] == rule]
        main = [p for p in d if p["group"] != "early"]
        x = s["rules"][rule] = {"exam": exam(main, rule)}
        if not d:
            continue
        x["all"] = H.tot(d)
        x["main"] = H.tot(main) if main else None
        x["by"] = {}
        for key, fn in (("group", lambda p: p["group"]), ("price", lambda p: "0.90-0.96" if p["cost"] / p["n"] < 0.96 else "0.96-1"), ("day", lambda p: p["day"])):
            g = {}
            for p in d:
                g.setdefault(fn(p), []).append(p)
            x["by"][key] = {k: H.tot(v) for k, v in sorted(g.items())}
        x["wallet"] = {f"{n:g}": H.wallet_run(H.as_bets(d), cfg.wallet_usd, n) for n in (15, 30, 100)}
    f = s["rules"]["F"].get("all")
    if f or s["rules"]["W"].get("all"):
        s["all"] = f or s["rules"]["W"]["all"]
    return s


def text(s, cfg):
    """The summary as plain text for the hourly report."""
    L = [f"Почти решённая игра (Dota 2, бумага, без заявок): закрыто ставок {s['games']}, ждут исхода {s['open']}, серий идёт сейчас {s['live']}; "
         f"заявок {s['orders']}, исполнено {s['filled']}"]
    c = s["cover"]
    if c.get("series"):
        L.append(f"состояние игры видно в {c['seen']} сериях из {c['series']} сыгранных, счёт биржи в {c['lines']}")
    for rule, name in (("F", "строгое правило (шанс от 98 %)"), ("W", "широкое правило (шанс от 95 %)")):
        x = s["rules"][rule]
        n, lost, v = x["exam"]
        L.append(f"{name}: экзамен (правила от 26 Dec 2026, отчёт 187) {n} ставок, проиграно {lost}: {v or 'идёт'}")
        a = x.get("all")
        if not a:
            continue
        L.append(f"  итог {a['pnl']:+.2f}$ на {a['shares']} акций по {a['price']:.3f} ({a['c_share']:+.2f} c на акцию), проиграно {a['lost']} из {a['games']} (модель обещала {a['promised']}), t {a['t']}")
        for k, title in (("group", None), ("price", "цена"), ("day", "день")):
            for y, t in x["by"][k].items():
                L.append(f"  {GROUPS.get(y, y) if title is None else f'{title} {y}'}: {t['games']} / {t['lost']} проиграно / {t['pnl']:+.2f}$ / {t['c_share']:+.2f} c")
        for n, (pnl, k, w) in x["wallet"].items():
            L.append(f"  кошелёк ${cfg.wallet_usd:g}, до {n} акций на ставку: {pnl:+.2f}$ за {k} ставок, худший день {w:+.2f}$")
    return "\n".join(L) + "\n"
