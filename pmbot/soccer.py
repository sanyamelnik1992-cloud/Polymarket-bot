"""How many goals: soccer games that are almost decided, "Голы" (reports/172): PAPER only, no orders, no keys.

The rule under test. The exchange lists "O/U 0.5 ... 8.5" goals for the games of about a hundred leagues. In the second half the side that needs NO
more goals than it can bear ("Under" with a goal or more to spare) is sold too cheaply. Its chance comes from the minute, the goals, the men sent
off and the strength of the two teams (`GoalModel`: goals a minute, fitted on four seasons of results; `Ratings`: Elo of 6 000 teams from results
only; no price goes in). A buy is allowed when the chance is >= 98 % at an ask of 0.90-0.985 with >= 1 c left after the fee, or >= 99 % at an ask up
to 0.995 with >= 0.5 c left, AND a fitting offer of the same side stood there 60-900 s before as well: after a goal the market moves at once and the
score arrives later, so the first cheap offer may be old news. One bet a game, held to the resolution.

Evidence on public trades (the state of the game 10 s before the trade, one bet a game; reports/172): October - 23 December 2026 917 bets / 9 lost
(the model promised 8.3) / +1.64 c a share (t 5.1), then, rule frozen, August - September 337 / 3 (3.0) / +1.69 c (t 3.3). With a score 60 s old
773 / 9 / +1.59 and 277 / 2 / +2.02; 120 s old it fades (+1.58, +0.81). The markets of the winner lose with the same model (54 lost of 1 320, 15
promised): not traded.

What the trades cannot show and this logger measures: how late ESPN's score is while a game runs, how much is offered at those prices and what is
left of it after the exchange's delay (a taker order in sports waits a second). Two guards the trades did not need: the offer must not have become
more than `max_drop` cheaper than a minute before, and the exchange's own score must not show more goals than ESPN's.
"""
import difflib
import functools
import math
import re
import tomllib
import unicodedata
from dataclasses import dataclass, field, fields

import numpy as np

from pmbot import hoops as H

UA = H.UA
_list, parse_t, payout, take, allowed = H._list, H.parse_t, H.payout, H.take, H.allowed
MINUTES = 62                                                     # a half ends within this many minutes


# ---------------------------------------------------------------------------------------------------------------- configuration
@dataclass
class Cfg:
    out_dir: str = "data/soccer"
    model: str = "config/soccer_model.npz"
    tag: int = 100350              # Gamma's tag of soccer
    rules: list = field(default_factory=lambda: [[0.98, 0.01, 0.90, 0.985], [0.99, 0.005, 0.95, 0.995]])   # chance, margin after the fee, ask from, to
    hot: float = 0.97              # the books of the totals one side of which has at least this chance are watched
    decided: float = 0.9999        # from here on the study counted a market as decided: not bought
    wait_s: float = 60.0           # a fitting offer of the same side must have been there this long before ...
    wait_max_s: float = 900.0      # ... and not longer ago than this
    max_drop: float = 0.02         # ... and the ask must not have fallen by more than this since then
    min_shares: float = 5.0        # offered at a fitting price
    min_games: int = 4             # results known of each team
    from_min: float = 1.0          # minutes of the second half
    to_min: float = 61.0
    shares: float = 100.0          # a game at most
    min_usd: float = 1.05
    max_open_usd: float = 10000.0
    exec_ms: int = 1300            # our way to the exchange 0.3 s + the taker hold of the sports markets 1 s
    retry_s: float = 5.0
    min_changes: int = 5           # ESPN's clock / score must have moved this often since we watch
    stale_s: float = 180.0         # ... and within this time
    fetch_age_s: float = 45.0      # the last good answer of ESPN may be this old
    clock_gap_s: float = 240.0     # ESPN's clock and our count from the start of the half may differ by this much
    espn_every_s: float = 8.0
    before_s: int = 300
    final_s: int = 600             # books after the final whistle
    lag_after_s: int = 900         # ESPN's own times of the goals are asked for this long after the end
    discover_every_s: int = 900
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
    for r in c.rules:
        if len(r) != 4 or not (0.9 <= r[0] < 1 and 0 < r[1] < 0.1 and 0.5 <= r[2] < r[3] < 1):
            raise ValueError(f"bad rule {r}: [chance 0.9-1, margin 0-0.1, ask from >= 0.5, to < 1]")
    if not c.rules or not (0.9 <= c.hot <= min(r[0] for r in c.rules) and max(r[0] for r in c.rules) < c.decided <= 1):
        raise ValueError("hot is 0.90 .. the lowest chance of the rules, decided above all of them")
    if not (30 <= c.wait_s < c.wait_max_s and 0 < c.max_drop < 0.2):
        raise ValueError("wait_s >= 30 and < wait_max_s, max_drop 0-0.2: after a goal the price is there before the score")
    if c.exec_ms < 1000:
        raise ValueError("exec_ms >= 1000: a taker order waits a second in the sports markets")
    if c.espn_every_s < 5:
        raise ValueError("espn_every_s >= 5 (a public address: be polite)")
    if not (c.shares >= 5 and c.min_shares >= 1 and c.max_open_usd > 0 and c.retry_s >= 1 and 0 <= c.from_min < c.to_min <= MINUTES):
        raise ValueError("shares >= 5, min_shares >= 1, max_open_usd > 0, retry_s >= 1, from_min < to_min <= 62")
    return c


# ---------------------------------------------------------------------------------------------------------------- the chance
class GoalModel:
    """What is still to come in a second half: the goals of either side until the final whistle, minute by minute. The rate of a side (goals a minute)
    = exp(minute + its lead + its strength + men sent off); the whistle comes with the frequency seen in each minute. p, h: reports/172_tools/model.py."""
    KN = np.array([0, 10, 20, 30, 40, 45, 47, 50, 55, 62.0])
    K = 6                                                        # goals of a side at most

    def __init__(self, path):
        z = np.load(path)
        self.p, self.h = z["p"].astype(float), z["h"].astype(float)
        k = np.arange(self.K + 1)
        self.I, self.J = np.meshgrid(k, k, indexing="ij")
        self.more = functools.lru_cache(20000)(self._more)       # {(minute, lead, strength, men): distribution}

    def _more(self, minute, lead, d, men):
        """P[i, j] = chance of i more goals of the home side and j of the away side. minute = minutes since the start of the half, lead of the home side,
        d = Elo difference with the home advantage / 400, men = how many more men the home side has (-1, 0, 1)."""
        p, kn, nk, size = self.p, self.KN, len(self.KN), (self.K + 1, self.K + 1)
        lead_f = np.concatenate([p[nk:nk + 4], [0], p[nk + 4:nk + 8]])
        men_f = np.array([p[nk + 10], 0, p[nk + 11]])
        lvl = np.clip(lead + self.I - self.J, -4, 4)

        def side(sign):
            return np.exp(lead_f[4 + sign * lvl] + p[nk + 8] * sign * d + p[nk + 9] * d * d + men_f[1 + sign * max(-1, min(1, men))])
        ch, ca = side(1), side(-1)
        P, F = np.zeros(size), np.zeros(size)
        P[0, 0] = 1.0

        def step(P, a, b):
            Q = P * np.exp(-a - b)
            Q[1:, :] += P[:-1, :] * (1 - np.exp(-a[:-1, :])) * np.exp(-b[:-1, :])
            Q[:, 1:] += P[:, :-1] * (1 - np.exp(-b[:, :-1])) * np.exp(-a[:, :-1])
            return Q / max(Q.sum(), 1e-12) * P.sum()
        m, part = int(minute), 1 - (minute - int(minute))
        while m < MINUTES:
            end = self.h[m] * part                               # the chance that the whistle comes in this minute (half of it is played then)
            rate = math.exp(float(np.interp(m + 0.5, kn, p[:nk]))) * part
            F += end * step(P, rate * ch * 0.5, rate * ca * 0.5)
            P = (1 - end) * step(P, rate * ch, rate * ca)
            m, part = m + 1, 1.0
        return F + P

    def under(self, line, goals, minute, lead, d, men):
        """P(the game ends with fewer goals than `line`); goals = scored so far. The state is rounded as in the study."""
        f = self.more(round(minute * 2) / 2, int(max(-4, min(4, lead))), round(d, 1), int(max(-1, min(1, men))))
        return float(f[goals + self.I + self.J < line].sum())


class Ratings:
    """Elo of the teams (ESPN's ids) from results only: the table of the file and what happened since ({id: [rating, games]})."""
    HOME = 60.0

    def __init__(self, path, since=None):
        z = np.load(path)
        self.base = {int(i): (float(r), int(n)) for i, r, n in zip(z["ids"], z["elo"], z["n"])}
        self.as_of = float(z["as_of"][0])
        self.since = {int(k): list(v) for k, v in (since or {}).items()}

    def get(self, team):
        r = self.since.get(int(team)) or self.base.get(int(team))
        return (float(r[0]), int(r[1])) if r else (1500.0, 0)

    def pair(self, home, away):
        """(strength of the home side: Elo difference with the home advantage / 400, games known of the lesser known team)"""
        (a, n), (b, m) = self.get(home), self.get(away)
        return (a - b + self.HOME) / 400, min(n, m)

    def result(self, home, away, x, y):
        (a, n), (b, m) = self.get(home), self.get(away)
        p = 1 / (1 + 10 ** (-(a - b + self.HOME) / 400))
        s = 0.5 if x == y else float(x > y)
        k = (40 if min(n, m) < 15 else 22) * (1 if abs(x - y) < 2 else 1.5 if abs(x - y) == 2 else (11 + abs(x - y)) / 8)
        self.since[int(home)] = [round(a + k * (s - p), 2), n + 1]
        self.since[int(away)] = [round(b - k * (s - p), 2), m + 1]


# ---------------------------------------------------------------------------------------------------------------- the exchange's games
SLUG = re.compile(r"^([a-z0-9]+)-([a-z0-9]+)-([a-z0-9]+)-(\d{4}-\d\d-\d\d)(?:-(more-markets))?$")
OU = re.compile(r"O/U\s+(\d+(?:\.\d+)?)\s*$")


def games_of(events):
    """{slug of the game: game} from Gamma's soccer events: the teams, the kick-off and the totals of the whole game."""
    out = {}
    for e in events:
        m = SLUG.match(e.get("slug") or "")
        start = parse_t(e.get("startTime")) or parse_t(e.get("endDate"))
        teams = sorted(e.get("teams") or (), key=lambda t: t.get("ordering") != "home")
        if not m or start is None or len(teams) != 2:
            continue
        legs = [x for x in (total_of(k) for k in e.get("markets") or ()) if x]
        if not legs:
            continue
        slug = "-".join(m.groups()[:4])
        out[slug] = {"slug": slug, "lg": m.group(1), "ev": e["slug"], "start": start, "teams": [[t.get("name"), t.get("alias")] for t in teams], "ids": H.ids_of(e),
                     "legs": legs}
    return out


def total_of(m):
    """One "O/U 2.5" market of the whole game as a plain dict, None for anything else."""
    toks, outs = _list(m.get("clobTokenIds")), _list(m.get("outcomes"))
    if m.get("sportsMarketType") != "totals" or outs != ["Over", "Under"] or not toks or len(toks) != 2 or m.get("closed") or m.get("acceptingOrders") is False:
        return None
    r = OU.search(m.get("question") or "")
    if not r or float(r.group(1)) % 1 != 0.5 or (m.get("line") is not None and float(m["line"]) != float(r.group(1))):
        return None
    fs = m.get("feeSchedule") or {}
    return {"cid": m.get("conditionId"), "kind": "total", "line": float(r.group(1)), "toks": [str(t) for t in toks], "outs": outs,
            "fee": float(fs.get("rate")) if fs.get("rate") is not None else 0.05, "vol": float(m.get("volumeNum") or 0), "nr": bool(m.get("negRisk")), "q": m.get("question") or ""}


def goals_of(score):
    """Goals of both sides in the exchange's score ("2-1"), None when it is no score."""
    r = re.match(r"^\s*(\d+)\s*-\s*(\d+)", str(score or ""))
    return int(r.group(1)) + int(r.group(2)) if r else None


# ---------------------------------------------------------------------------------------------------------------- ESPN's games
def board(j):
    """ESPN's soccer scoreboard -> [{id, t, st, name, per, clock, disp, home, away (goals), hid, aid, hn, an (names), hr, ar (men sent off), done, full}]."""
    out = []
    for e in j.get("events") or ():
        try:
            c = e["competitions"][0]
            side = {t["homeAway"]: t for t in c["competitors"]}
            h, a = side["home"], side["away"]
            hid, aid = int(h["team"]["id"]), int(a["team"]["id"])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        st = c.get("status") or e.get("status") or {}
        ty = st.get("type") or {}
        red = [int((x.get("team") or {}).get("id") or 0) for x in c.get("details") or () if x.get("redCard")]
        names = [tuple((t["team"].get(k) or "") for k in ("displayName", "shortDisplayName", "location")) for t in (h, a)]
        out.append({"id": str(e.get("id")), "t": parse_t(e.get("date")), "st": ty.get("state"), "name": ty.get("name") or "", "per": int(st.get("period") or 0),
                    "clock": float(st.get("clock") or 0), "disp": st.get("displayClock") or "", "home": int(H._num(h.get("score"))), "away": int(H._num(a.get("score"))),
                    "hid": hid, "aid": aid, "hn": names[0], "an": names[1], "hr": red.count(hid), "ar": red.count(aid), "done": bool(ty.get("completed")),
                    "full": ty.get("name") in ("STATUS_FULL_TIME", "STATUS_FINAL_AET", "STATUS_FINAL_PEN")})
    return out


def second_half(e):
    return e["st"] == "in" and e["per"] == 2 and not re.search(r"HALFTIME|HALF_TIME|END|SUSPEND|DELAY|ABANDON|INTERRUPT", e["name"])


def shown_minute(disp):
    """The minute of the second half ESPN shows: "67'" -> 22, "90'+3'" -> 48; None without one."""
    r = re.match(r"^\s*(\d+)'?(?:\s*\+\s*(\d+))?", disp or "")
    return int(r.group(1)) + int(r.group(2) or 0) - 45 if r else None


DROP = {"fc", "cf", "sc", "ac", "afc", "cd", "ca", "ud", "sv", "fk", "sk", "bk", "if", "club", "de", "the", "of", "football", "futbol", "calcio", "1", "04", "05", "09",
        "1899", "1900", "as", "ss", "us", "ssc", "rc", "cs", "sd", "ec", "se", "cr", "aa", "real"}


@functools.lru_cache(20000)
def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s)).strip()


@functools.lru_cache(50000)
def alike(a, b):
    """How much two teams look the same, 0-1; a, b = tuples of their names."""
    wa, wb = ({w for x in v for w in norm(x).split()} for v in (a, b))
    wa, wb = wa - DROP or wa, wb - DROP or wb
    if not wa or not wb:
        return 0.0
    both = wa & wb
    j = len(both) / min(len(wa), len(wb))
    r = max((difflib.SequenceMatcher(None, norm(x), norm(y)).ratio() for x in a if x for y in b if y), default=0.0)
    return max(j if len(max(both, key=len, default="")) >= 4 else j * 0.6, r)


def match(game, games):
    """The ESPN game of one game of the exchange, None when it is not certain: kick-off within half an hour, both names alike, no second one nearly as good."""
    t0, t1 = (tuple(x or "" for x in t) for t in game["teams"])
    c = []
    for e in games:
        if e["t"] is None or abs(e["t"] - game["start"]) > 1900:
            continue
        best = max(((alike(t0, x) + alike(t1, y)) / 2, min(alike(t0, x), alike(t1, y))) for x, y in ((e["hn"], e["an"]), (e["an"], e["hn"])))
        c.append((*best, e["id"], e))
    c.sort(key=lambda v: (-v[0], v[2]))
    if not c or c[0][0] < 0.62 or c[0][1] < 0.42 or (len(c) > 1 and c[1][0] > c[0][0] - 0.08):
        return None
    return c[0][3]


def goal_times(summary):
    """From ESPN's report of a finished game: (when the second half started, [when each goal of the 90 minutes was scored], full time) by its own wall clock."""
    ev = [((k.get("type") or {}).get("type") or "", (k.get("period") or {}).get("number") or 1, parse_t(k.get("wallclock")), bool(k.get("scoringPlay")), bool(k.get("shootout")))
          for k in summary.get("keyEvents") or ()]
    first = next((w for ty, _, w, _, _ in ev if ty == "start-2nd-half" and w), None)
    end = next((w for ty, _, w, _, _ in ev if ty == "end-regular-time" and w), None)
    return first, sorted(w for _, per, w, goal, sh in ev if goal and not sh and w and per <= 2), end


# ---------------------------------------------------------------------------------------------------------------- the rule
def waited(seen, now, best, cfg):
    """Did a fitting offer stand there wait_s .. wait_max_s ago as well, and is it not much cheaper now? seen = [(time, best ask)] in time order."""
    old = [a for t, a in seen if cfg.wait_s <= now - t <= cfg.wait_max_s]
    return bool(old) and best >= old[-1] - cfg.max_drop - 1e-9


# ---------------------------------------------------------------------------------------------------------------- the paper results
EXAM = {"bets": 300, "lost_pass": 4, "lost_close": 10, "last": 600, "lost_last": 10, "usd_day": 1.0}


def exam(done, cfg):
    """The rules of the paper exam, written on 25 Dec 2026 before the first bet. done: settled positions in time order.
    The study lost 1 bet in 105 at a price of ~0.973, break-even is 1 in 38. 10 lost among the first 300 -> closed at once. After 300: <= 4 lost and at
    least $1 a day for the paper wallet -> passed (the study's rate gets there in 5 of 6 cases, a rule worth nothing in 1 of 9); else it goes on to 600
    with <= 10 lost and the same dollar a day, or is closed. Returns (bets counted, lost, verdict or None)."""
    a = done[:EXAM["bets"]]
    lost = sum(1 for p in a if p["pay"] < 0.5)

    def good(ps):
        days = max(1.0, (ps[-1]["t"] - ps[0]["t"]) / 86400)
        return H.wallet_run(H.as_bets(ps), cfg.wallet_usd, 15)[0] / days >= EXAM["usd_day"]
    if lost >= EXAM["lost_close"]:
        return len(a), lost, "не сдан"
    if len(done) < EXAM["bets"]:
        return len(a), lost, None
    if lost <= EXAM["lost_pass"] and good(a):
        return len(a), lost, "сдан"
    b = done[:EXAM["last"]]
    lost = sum(1 for p in b if p["pay"] < 0.5)
    if len(b) < EXAM["last"]:
        return len(b), lost, None if lost <= EXAM["lost_last"] else "не сдан"
    return len(b), lost, "сдан" if lost <= EXAM["lost_last"] and good(b) else "не сдан"


def quant(v, q):
    v = sorted(v)
    return round(v[min(len(v) - 1, int(q * len(v)))], 1) if v else None


def summarize(pos, cfg, now, live=0, lag=()):
    """Totals over the positions, the exam, and how late ESPN's goals came (lag: [{"d": seconds}])."""
    done = sorted((p for p in pos.values() if p.get("pay") is not None and p.get("n")), key=lambda p: p["t"])
    s = {"t": round(now), "games": len(done), "open": sum(1 for p in pos.values() if p.get("n") and p.get("pay") is None), "live": live}
    s.update(orders=sum(p.get("orders", 0) for p in pos.values()), filled=sum(p.get("filled", 0) for p in pos.values()), windows=len(pos))
    d, x, h = ([g[k] for g in lag if g.get(k) is not None] for k in ("d", "x", "h"))
    s["lag"] = {"goals": len(d), "p50": quant(d, 0.5), "p90": quant(d, 0.9), "x_goals": len(x), "x50": quant(x, 0.5), "x90": quant(x, 0.9), "half50": quant(h, 0.5)}
    if not done:
        return s
    s["all"] = H.tot(done)
    s["unseen"] = sum(1 for p in done if p.get("unseen"))
    s["by"] = {}
    for key, fn in (("price", lambda p: "0.90-0.96" if p["cost"] / p["n"] < 0.96 else "0.96-0.98" if p["cost"] / p["n"] < 0.98 else "0.98-1"),
                    ("minute", lambda p: "до 65" if p["minute"] < 20 else "65-80" if p["minute"] < 35 else "после 80"), ("day", lambda p: p["day"])):
        g = {}
        for p in done:
            g.setdefault(fn(p), []).append(p)
        s["by"][key] = {k: H.tot(v) for k, v in sorted(g.items())}
    s["wallet"] = {f"{n:g}": H.wallet_run(H.as_bets(done), cfg.wallet_usd, n) for n in (15, 30, 50, 100)}
    s["exam"] = exam(done, cfg)
    return s


def text(s, cfg):
    """The summary as plain text for the hourly report."""
    L = [f"Голы (футбол, бумага, без заявок): закрыто ставок {s['games']}, ждут исхода {s['open']}, матчей идёт сейчас {s['live']}; заявок {s['orders']}, исполнено {s['filled']}"]
    g = s["lag"]
    if g["goals"]:
        L.append(f"счёт опаздывает: ESPN на {g['p50']:g} с (каждый десятый гол больше {g['p90']:g} с, голов {g['goals']})"
                 + (f"; сама биржа на {g['x50']:g} с (больше {g['x90']:g} с, голов {g['x_goals']})" if g["x_goals"] else ""))
    a = s.get("all")
    if a:
        L.append(f"итог {a['pnl']:+.2f}$ на {a['shares']} акций по {a['price']:.3f} ({a['c_share']:+.2f} c на акцию), проиграно {a['lost']} (модель обещала {a['promised']}), t {a['t']}; "
                 f"через 5 минут цена выше уплаченной на {a['mark'] if a['mark'] is not None else 0:+.2f} c; куплено после гола, которого ещё не было в счёте: {s['unseen']}")
        n, lost, v = s["exam"]
        L.append(f"экзамен (правила от 25 Dec 2026, отчёт 172): {n} ставок, проиграно {lost}: {v or 'идёт'}")
        for k, name in (("price", "цена"), ("minute", "минута"), ("day", "день")):
            for x, t in s["by"][k].items():
                L.append(f"  {name} {x}: {t['games']} / {t['lost']} проиграно / {t['pnl']:+.2f}$ / {t['c_share']:+.2f} c")
        for n, (pnl, k, w) in s["wallet"].items():
            L.append(f"  кошелёк ${cfg.wallet_usd:g}, до {n} акций на ставку: {pnl:+.2f}$ за {k} ставок, худший день {w:+.2f}$")
    return "\n".join(L) + "\n"
