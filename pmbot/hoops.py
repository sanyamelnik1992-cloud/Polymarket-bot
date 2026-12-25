"""Almost decided college basketball games, "Почти решённый матч" (reports/173): PAPER only, no orders, no keys.

The rule under test. In the men's and women's college basketball moneylines (Gamma series 10470 and 10471, 70-250 games a day from
November to March) the favourite near the end of a game is sold too cheaply. The chance of the leader comes from the score, the time left
and the price before the tip-off (`Model`: logistic regressions by seconds left, fitted on the seasons 2023-24 and 2024-25 only, plus a
tail calibration). A buy is allowed when the chance is >= 98 % at an ask of 0.90-0.985 with >= 1 c left after the fee, or >= 99 % at an ask
up to 0.995 with >= 0.5 c left; one side a game, held to the resolution.

Evidence on public trades (the first print of a game that meets the rule, the score 60 s OLD at that moment, 24 Dec 2026): men 2025-26
2 926 bets / 46 lost / +0.88 c a share (t 3.8), men 2026-27 592 / 10 / +1.06 c, women 2025-26 2 274 / 3 / +2.01 c (t 25), women 2026-27
197 / 0 / +2.32 c; with ESPN's own chance asked to agree 4 057 / 16 / +1.7 c. The same rule has NO edge in the NBA, the WNBA, the NHL and
football: those markets are watched.

What the trades cannot show and this logger measures: how much is offered at those prices, for how long, and what is still there after
the exchange's delay (`secondsDelay` 1 s for a taker order in sports markets, plus ours). So a virtual order takes the asks that are in the
book `exec_ms` after the decision, never the ones seen at the decision.
"""
import json
import math
import re
import tomllib
from dataclasses import dataclass, field, fields
from statistics import NormalDist

import numpy as np

UA = "Mozilla/5.0 (compatible; research-script)"


# ---------------------------------------------------------------------------------------------------------------- configuration
@dataclass
class League:
    name: str                      # cbb / cwbb / itf ...: the first part of the exchange's slugs
    series: int                    # Gamma series id
    espn: str = ""                 # path of ESPN's public scoreboard ("" = the score comes from the exchange's own score socket)
    sport: str = "basketball"      # basketball (ESPN) / tennis (the exchange's socket)
    groups: str = "50"
    periods: int = 2               # 2 halves of 20 min (men), 4 quarters of 10 min (women)
    period_s: int = 1200
    lines: bool = False            # also its spreads ("Team (-7.5)") and totals ("O/U 145.5"): the model of the lines knows men's college games only


@dataclass
class Cfg:
    leagues: list = field(default_factory=list)
    out_dir: str = "data/hoops"
    model: str = "config/hoops_model.npz"
    lines_model: str = "config/hoops_lines.npz"
    hot: float = 0.97              # the books of the lines one side of which has at least this chance are watched
    rules: list = field(default_factory=lambda: [[0.98, 0.01, 0.90, 0.985], [0.99, 0.005, 0.95, 0.995]])   # chance, margin after the fee, ask from, to
    shares: float = 100.0          # a game at most
    min_usd: float = 1.05          # the exchange refuses a marketable buy under $1
    max_open_usd: float = 10000.0  # all positions together (paper: every bet of the rule should be seen; what a small wallet could take is worked out in the summary)
    exec_ms: int = 1300            # our way to the exchange 0.3 s + the taker hold of the sports markets 1 s
    retry_s: float = 5.0           # between two orders of one game
    weak_s: float = 0.67           # no price before the tip-off: the leader is taken for a side of 25 % before the game
    pre_spread: float = 0.06       # the price before the tip-off counts only from a book at most this wide
    min_changes: int = 10          # the score / clock must have moved this often since we watch (a game without live data never does)
    stale_s: float = 180.0         # ... and within this time (breaks and the end excepted)
    fetch_age_s: float = 45.0      # the last good answer of the score source may be this old
    espn_agree: bool = True        # ESPN's own live chance, when it shows one, must meet the rule as well
    final_chance: float = 0.9995   # after the final whistle
    final_s: int = 1800            # ... for this long
    espn_every_s: float = 7.0
    before_s: int = 900            # books from 15 min before the tip-off
    discover_every_s: int = 900
    settle_every_s: int = 300
    horizon_h: float = 30.0
    keep_days: float = 4.0
    wallet_usd: float = 300.0      # the summary also shows what a wallet of this size could have done


def load_cfg(path):
    raw = tomllib.load(open(path, "rb"))
    leagues = [League(name=k, **v) for k, v in (raw.pop("leagues", None) or {}).items()]
    names = {f.name for f in fields(Cfg)} - {"leagues"}
    bad = set(raw) - names
    if bad:
        raise ValueError(f"unknown keys in {path}: {sorted(bad)}")
    c = Cfg(leagues=leagues, **raw)
    if not leagues:
        raise ValueError("no leagues")
    if any(x.periods < 1 or x.period_s < 60 for x in leagues):
        raise ValueError("a league needs periods >= 1 of >= 60 s")
    if any(x.sport not in ("basketball", "tennis") or (x.sport == "basketball") != bool(x.espn) for x in leagues):
        raise ValueError("sport = basketball (with its espn path) or tennis (without one)")
    if any(x.lines and (x.sport != "basketball" or (x.periods, x.period_s) != (2, 1200)) for x in leagues):
        raise ValueError("lines = true: the model of spreads and totals was fitted on men's college games (2 x 20 minutes)")
    if not 0.9 <= c.hot <= 0.98:
        raise ValueError("hot is 0.90-0.98")
    for r in c.rules:
        if len(r) != 4 or not (0.9 <= r[0] < 1 and 0 < r[1] < 0.1 and 0.5 <= r[2] < r[3] < 1):
            raise ValueError(f"bad rule {r}: [chance 0.9-1, margin 0-0.1, ask from >= 0.5, to < 1]")
    if c.exec_ms < 1000:
        raise ValueError("exec_ms >= 1000: a taker order waits a second in the sports markets")
    if c.espn_every_s < 3:
        raise ValueError("espn_every_s >= 3 (a public address: be polite)")
    if not (c.shares >= 5 and c.max_open_usd > 0 and c.retry_s >= 1):
        raise ValueError("shares >= 5, max_open_usd > 0, retry_s >= 1")
    return c


# ---------------------------------------------------------------------------------------------------------------- the chance
def probit(p):
    """Inverse of the normal distribution function."""
    return NormalDist().inv_cdf(min(1 - 1e-12, max(1e-12, float(p))))


class Model:
    """P(the home side wins) from its lead, the seconds of play left and its strength (probit of its chance before the tip-off).
    Tables (reports/173_tools/games/own_fit.py): cen = centres of the bins of seconds left, B = [const, a point of the lead, strength] in each,
    cx / cy = |logit| -> how often the favoured side loses after all."""

    def __init__(self, path):
        z = np.load(path)
        self.cen, self.B, self.cx, self.ly = z["cen"], z["B"], z["cx"], np.log(z["cy"])

    def home(self, lead, left, strength):
        x = min(float(self.cen[-1]), max(float(self.cen[0]), float(left)))
        b = [float(np.interp(x, self.cen, self.B[:, i])) for i in range(3)]
        v = b[0] + b[1] * lead + b[2] * strength
        loss = math.exp(float(np.interp(abs(v), self.cx, self.ly)))
        return 1 - loss if v > 0 else loss


class LineModel:
    """P(the final margin of the home side / the final total ends above a line). Gradient-boosted trees (reports/173_tools/lines/fitl.py, fitted on the
    men's seasons 2023-24 and 2024-25, checked on 6 300 games of 2025-26: chances of 0.98-0.985 lost 1.7 %, 0.985-0.99 1.1 %, 0.99-0.995 0.5 %)
    kept as plain arrays, so the server needs no scikit-learn.
    margin: X = [lead of the home side - line, seconds left, strength of the home side, lead of the home side, overtime]
    total:  X = [points so far - line, seconds left, points a minute so far, the lead, overtime]"""

    def __init__(self, path):
        z = np.load(path)
        self.m = {}
        for k in ("spread", "total"):
            f, th, lt, r, v = (z[f"{k}_{x}"] for x in ("f", "th", "l", "r", "v"))
            n, m = f.shape
            off = np.arange(n, dtype=np.int64)[:, None] * m
            self.m[k] = (f.ravel().astype(np.int64), th.ravel(), (lt + off).ravel(), (r + off).ravel(), v.ravel().astype(np.float64), float(z[f"{k}_base"]), int(z[f"{k}_depth"]), off.ravel())

    def above(self, kind, rows):
        """rows: a list of the five numbers above -> array of P(the end is above the line)."""
        f, th, lt, r, v, base, depth, root = self.m[kind]
        X = np.asarray(rows, dtype=np.float32).reshape(-1, 5)
        at = np.arange(len(X))[:, None]
        i = np.broadcast_to(root, (len(X), len(root)))
        for _ in range(depth):
            j = np.where(X[at, f[i]] <= th[i], lt[i], r[i])
            if np.array_equal(j, i):
                break
            i = j
        return 1 / (1 + np.exp(-(base + v[i].sum(1))))


def line_chances(model, legs, home, home_pts, away_pts, left, overtime, strengths, elapsed):
    """P(outcome 0 wins) of spread and total legs in this state of the game: {cid: (lowest, highest)} over `strengths` (one probit of the home side's chance
    before the game, or two when it is not known). home = which of the game's outcomes plays at home; a spread leg names the outcome its line belongs to."""
    out, lead, pts = {}, home_pts - away_pts, home_pts + away_pts
    sp = [g for g in legs if g["kind"] == "spread"]
    to = [g for g in legs if g["kind"] == "total"]
    if sp:
        d = [lead + g["line"] if g["team"] == home else lead - g["line"] for g in sp]
        ps = [model.above("spread", [[x, left, s, lead, overtime] for x in d]) for s in strengths]
        for n, g in enumerate(sp):
            v = [float(p[n]) if g["team"] == home else 1 - float(p[n]) for p in ps]
            out[g["cid"]] = (min(v), max(v))
    if to:
        p = model.above("total", [[pts - g["line"], left, pts / max(elapsed, 60.0) * 60, abs(lead), overtime] for g in to])
        for n, g in enumerate(to):
            out[g["cid"]] = (float(p[n]), float(p[n]))
    return out


def line_lead(leg, home, home_pts, away_pts):
    """How far the score is above the line of a spread / total, seen from outcome 0 (at the end: > 0 = outcome 0 wins)."""
    if leg["kind"] == "total":
        return home_pts + away_pts - leg["line"]
    return (home_pts - away_pts if leg["team"] == home else away_pts - home_pts) + leg["line"]


def elapsed(lg, period, left):
    """Seconds played so far (the overtimes of 5 minutes included)."""
    full = lg.periods * lg.period_s
    return full - left if period <= lg.periods else full + (period - lg.periods) * 300 - left


def seconds_left(lg, period, clock):
    """Seconds of play left: the regulation time, or what the clock shows in an overtime."""
    if period <= 0:
        return lg.periods * lg.period_s
    clock = min(max(0.0, clock), lg.period_s)
    return (lg.periods - period) * lg.period_s + clock if period <= lg.periods else clock


# ---------------------------------------------------------------------------------------------------------------- the rule
def cap_price(chance, margin, fee):
    """The highest price p with chance - p - fee * p * (1 - p) >= margin."""
    v = chance - margin
    if v <= 0:
        return 0.0
    if fee <= 0:
        return v
    d = (1 + fee) ** 2 - 4 * fee * v
    return ((1 + fee) - math.sqrt(max(0.0, d))) / (2 * fee)


def allowed(chance, rules, fee, tick=0.001):
    """(lowest ask, highest ask) the rules allow at this chance, or None. The highest one is rounded DOWN to the tick."""
    lo = hi = None
    for f, m, a, b in rules:
        if chance < f:
            continue
        p = min(b, math.floor(cap_price(chance, m, fee) / tick + 1e-6) * tick)
        if p < a - 1e-9:
            continue
        lo = a if lo is None else min(lo, a)
        hi = p if hi is None else max(hi, p)
    return None if hi is None else (lo, round(hi, 4))


def take(asks, limit, shares, eaten=None):
    """A virtual FAK buy into `asks` ({price: size}): every ask <= limit, whole shares, cheapest first. `eaten` = {price: (size seen, taken)}:
    what we took from a level earlier and that nobody has refilled since; updated in place. Returns [(price, shares)]."""
    out, left = [], shares
    for p in sorted(asks):
        if p > limit + 1e-9 or left < 1:
            break
        s = asks[p]
        if eaten is not None and p in eaten:
            seen, got = eaten[p]
            s = s - got if s <= seen + 1e-9 else s        # the level grew: new offers, the old mark is void
        n = math.floor(min(s, left) + 1e-9)
        if n < 1:
            continue
        out.append((p, n))
        left -= n
        if eaten is not None:
            old = eaten.get(p)
            eaten[p] = (asks[p], n + (old[1] if old and asks[p] <= old[0] + 1e-9 else 0))
    return out


def cost_of(fills, fee):
    """Dollars paid for the fills, the taker fee included (fee * p * (1 - p) a share)."""
    return sum(n * (p + fee * p * (1 - p)) for p, n in fills)


# ---------------------------------------------------------------------------------------------------------------- the two sources of the games
def _list(x):
    if isinstance(x, str):
        try:
            return json.loads(x)
        except ValueError:
            return None
    return x


def parse_t(s):
    if not s:
        return None
    from datetime import datetime, timezone
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return None


def ids_of(event):
    """The numbers under which the exchange's score socket speaks of a game (most of its messages have no slug): "g" its gameId, "e" the number of the
    event (or of the main event, for one that only holds further markets of a game)."""
    return [f"{a}{event[k]}" for a, k in (("g", "gameId"), ("e", "id"), ("e", "parentEventId")) if event.get(k)]


def game_of(event, lg):
    """The moneyline of one Gamma event as a plain dict, None if it is not a two-sided game."""
    start = parse_t(event.get("startTime")) or parse_t(event.get("endDate"))
    for m in event.get("markets") or ():
        toks, outs = _list(m.get("clobTokenIds")), _list(m.get("outcomes"))
        if m.get("sportsMarketType") != "moneyline" or not toks or not outs or len(toks) != 2 or len(outs) != 2 or start is None:
            continue
        if {str(o).lower() for o in outs} & {"yes", "no", "draw"}:
            continue
        fs = m.get("feeSchedule") or {}
        home = None                                      # which outcome plays at home (Gamma's teams carry "ordering")
        for t in event.get("teams") or ():
            if t.get("ordering") == "home" and t.get("name") in outs:
                home = outs.index(t["name"])
        return {"slug": event.get("slug"), "lg": lg.name, "cid": m.get("conditionId"), "toks": [str(t) for t in toks], "outs": [str(o) for o in outs],
                "start": start, "home": home, "fee": float(fs.get("rate")) if fs.get("rate") is not None else 0.05, "delay": m.get("secondsDelay"),
                "vol": float(m.get("volumeNum") or 0), "nr": bool(m.get("negRisk")), "q": m.get("question") or "", "ids": ids_of(event)}
    return None


LINE = re.compile(r"\(([+-]?\d+(?:\.\d+)?)\)\s*$")
OU = re.compile(r"O/U\s+(\d+(?:\.\d+)?)\s*$")


def lines_of(event, game):
    """The spreads and totals of a game as plain dicts. The line of a spread is read from the QUESTION ("Spread: Duke Blue Devils (-7.5)" = outcome 0 is that
    team and wins with a margin above 7.5): the field `line` had the wrong sign in November 2025."""
    out = []
    for m in event.get("markets") or ():
        kind = {"spreads": "spread", "totals": "total"}.get(m.get("sportsMarketType"))
        toks, outs = _list(m.get("clobTokenIds")), _list(m.get("outcomes"))
        if not kind or not toks or not outs or len(toks) != 2 or len(outs) != 2 or m.get("closed") or m.get("acceptingOrders") is False:
            continue
        team = None
        if kind == "total":
            if [str(o).lower() for o in outs] != ["over", "under"]:
                continue
            r = OU.search(m.get("question") or "")
            line = float(r.group(1)) if r else None
        else:
            r = LINE.search(m.get("question") or "")
            line = float(r.group(1)) if r else None
            if outs[0] not in game["outs"] or outs[1] not in game["outs"] or outs[0] == outs[1] or outs[0] not in (m.get("question") or ""):
                continue
            team = game["outs"].index(outs[0])
        if line is None or line == int(line):                   # a whole line can end in a draw: not in the study
            continue
        fs = m.get("feeSchedule") or {}
        out.append({"cid": m.get("conditionId"), "kind": kind, "line": line, "team": team, "toks": [str(t) for t in toks], "outs": [str(o) for o in outs],
                    "fee": float(fs.get("rate")) if fs.get("rate") is not None else 0.05, "vol": float(m.get("volumeNum") or 0), "nr": bool(m.get("negRisk")), "q": m.get("question") or ""})
    return out


STOP = {"state", "university", "of", "the", "college", "and", "a", "m", "north", "south", "east", "west", "southern", "northern", "eastern", "western",
        "central", "bulldogs", "tigers", "eagles", "wildcats", "bears", "panthers", "hawks", "lions", "cougars", "huskies", "warriors", "knights", "rams",
        "cardinals"}


def norm(s):
    s = (s or "").lower().replace("&", " and ").replace("é", "e")
    s = re.sub(r"['`ʻ’]", "", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\b(st|saint)\b", "state", s)            # "St" is both; the same spelling on both sides is all that matters
    return re.sub(r"\s+", " ", s).strip()


def espn_games(board):
    """ESPN's scoreboard answer -> [{id, t, st, per, clock, brk, home, away (points), names, words, p (its live chance of the home side)}]."""
    out = []
    for e in board.get("events") or ():
        try:
            c = e["competitions"][0]
            side = {t["homeAway"]: t for t in c["competitors"]}
            h, a = side["home"], side["away"]
            st = c.get("status") or e.get("status") or {}
        except (KeyError, IndexError, TypeError):
            continue
        ty = st.get("type") or {}
        names, words = {}, {}
        for k, t in (("home", h), ("away", a)):
            tm = t.get("team") or {}
            v = {norm(tm.get(f)) for f in ("location", "displayName", "shortDisplayName", "abbreviation")} | {norm(f"{tm.get('location') or ''} {tm.get('name') or ''}")}
            names[k] = v - {""}
            words[k] = {w for x in v for w in x.split()}
        pr = (((c.get("situation") or {}).get("lastPlay") or {}).get("probability") or {}).get("homeWinPercentage")
        out.append({"id": str(e.get("id")), "t": parse_t(e.get("date")), "st": ty.get("state"), "name": ty.get("name") or "", "per": int(st.get("period") or 0),
                    "clock": float(st.get("clock") or 0), "home": _num(h.get("score")), "away": _num(a.get("score")), "names": names, "words": words,
                    "p": float(pr) if pr is not None else None, "done": bool(ty.get("completed"))})
    return out


def _num(x):
    try:
        return float(x.get("value") if isinstance(x, dict) else x)
    except (TypeError, ValueError):
        return 0.0


def match(game, board):
    """The ESPN game of one exchange game and which of our outcomes plays at home: (espn game, 0 / 1), None when it is not certain. Three steps, each only
    when it leaves exactly one game: both names fit; one name fits and the other one shares a telling word (a team plays once a day); both share a
    telling word and the games start within 3 hours of each other (women's teams have other nicknames on ESPN: "Lady Demons")."""
    a, b = norm(game["outs"][0]), norm(game["outs"][1])
    wa, wb = set(a.split()) - STOP, set(b.split()) - STOP
    near = [(e, h, x, y) for e in board if e["t"] is not None and abs(e["t"] - game["start"]) < 12 * 3600 for h, x, y in ((1, "away", "home"), (0, "home", "away"))]
    for step in (lambda e, x, y: a in e["names"][x] and b in e["names"][y],
                 lambda e, x, y: (a in e["names"][x] and wb & e["words"][y]) or (b in e["names"][y] and wa & e["words"][x]),
                 lambda e, x, y: wa & e["words"][x] and wb & e["words"][y] and abs(e["t"] - game["start"]) < 3 * 3600):
        hit = [(e, h) for e, h, x, y in near if step(e, x, y)]
        if len(hit) == 1:
            return hit[0]
    return None


# ---------------------------------------------------------------------------------------------------------------- the paper results
def payout(prices, side):
    try:
        p = [float(x) for x in prices]
    except (TypeError, ValueError):
        return None
    return p[side] if len(p) == 2 and (sorted(p) == [0.0, 1.0] or p == [0.5, 0.5]) else None


def wallet_run(bets, wallet, shares):
    """What a wallet of `wallet` dollars would have made with at most `shares` a game: bets in time order, the money of a game comes back when its
    market is resolved. bets: [{t, back, price (with the fee), n, pay}]. Returns (pnl, games taken, worst day)."""
    cash, held, pnl, games, days = wallet, [], 0.0, 0, {}
    for b in sorted(bets, key=lambda b: b["t"]):
        for h in [h for h in held if h[0] <= b["t"]]:
            cash += h[1]
            held.remove(h)
        n = math.floor(min(b["n"], shares, cash / b["price"]))
        if n < 1 or n * b["price"] < 1.05:
            continue
        cash -= n * b["price"]
        held.append((b["back"], n * b["pay"]))
        r = n * (b["pay"] - b["price"])
        pnl += r
        games += 1
        d = int(b["t"] // 86400)
        days[d] = days.get(d, 0.0) + r
    return round(pnl, 2), games, round(min(days.values()), 2) if days else 0.0


EXAM = {"games": 100, "lost_pass": 1, "lost_close": 4, "last": 200, "lost_last": 4, "usd_day": 2.0}


def exam(done, cfg):
    """The rules of the paper exam, written on 24 Dec 2026 before the first game; the markets of the winner and the lines (spreads and totals) sit it apart,
    each with these limits. done: settled positions in time order.
    Among the first 100 games with a purchase: >= 4 lost -> closed; <= 1 lost, a plus and >= $2 a day for the paper wallet (100 shares a game at
    most) -> passed; else it goes on to 200 games: passed with <= 4 lost and the same two conditions, else closed. (At the prices of the study,
    ~0.97, three lost of a hundred are break-even; the study lost 0.1-1.7.) Returns (games counted, lost, verdict or None)."""
    a = done[:EXAM["games"]]
    lost = sum(1 for p in a if p["pay"] < 0.5)

    def good(ps):
        days = max(1.0, (ps[-1]["t"] - ps[0]["t"]) / 86400)
        pnl = wallet_run(as_bets(ps), cfg.wallet_usd, cfg.shares)[0]
        return pnl / days >= EXAM["usd_day"]
    if lost >= EXAM["lost_close"]:
        return len(a), lost, "не сдан"
    if len(done) < EXAM["games"]:
        return len(a), lost, None
    if lost <= EXAM["lost_pass"] and good(a):
        return len(a), lost, "сдан"
    if len(done) < EXAM["last"]:
        return len(done), sum(1 for p in done if p["pay"] < 0.5), None
    b = done[:EXAM["last"]]
    lost = sum(1 for p in b if p["pay"] < 0.5)
    return len(b), lost, "сдан" if lost <= EXAM["lost_last"] and good(b) else "не сдан"


def as_bets(ps):
    return [{"t": p["t"], "back": p.get("closed_t") or p["t"] + 4 * 3600, "price": p["cost"] / p["n"], "n": p["n"], "pay": p["pay"]} for p in ps]


def tot(ps):
    """Totals of a group of settled positions."""
    sh = sum(p["n"] for p in ps)
    cost = sum(p["cost"] for p in ps)
    pnl = sum(p["n"] * p["pay"] - p["cost"] for p in ps)
    per = [p["pay"] - p["cost"] / p["n"] for p in ps]
    mu = sum(per) / len(per)
    sd = math.sqrt(sum((x - mu) ** 2 for x in per) / (len(per) - 1)) if len(per) > 1 else 0.0
    mk = [p["mark"] - p["cost"] / p["n"] for p in ps if p.get("mark") is not None]
    return {"games": len(ps), "lost": sum(1 for p in ps if p["pay"] < 0.5), "shares": round(sh), "cost": round(cost, 2), "pnl": round(pnl, 2),
            "c_share": round(100 * pnl / sh, 2), "price": round(cost / sh, 4), "c_game": round(100 * mu, 2),
            "t": round(mu / (sd / math.sqrt(len(per))), 1) if sd > 0 else None, "promised": round(sum(1 - p["chance"] for p in ps), 1),
            "mark": round(100 * sum(mk) / len(mk), 2) if mk else None}


KINDS = {"game": "победитель матча", "spread": "разница в счёте", "total": "сумма очков"}


def summarize(pos, cfg, now, live=0):
    """Totals over the positions ({key: position}; one a game and kind of market): settled ones by kind, league, moment and day, the orders against the
    fills, the exam of the winners' markets and the one of the lines (spreads and totals together)."""
    done = sorted((p for p in pos.values() if p.get("pay") is not None and p.get("n")), key=lambda p: p["t"])
    s = {"t": round(now), "games": len(done), "open": sum(1 for p in pos.values() if p.get("n") and p.get("pay") is None), "live": live}
    s.update(orders=sum(p.get("orders", 0) for p in pos.values()), filled=sum(p.get("filled", 0) for p in pos.values()), windows=len(pos))
    if not done:
        return s

    s["all"] = tot(done)
    s["by"] = {}
    for key, fn in (("kind", lambda p: p.get("kind", "game")), ("league", lambda p: p["lg"]), ("phase", lambda p: p.get("phase", "play")), ("day", lambda p: p["day"])):
        g = {}
        for p in done:
            g.setdefault(fn(p), []).append(p)
        s["by"][key] = {k: tot(v) for k, v in sorted(g.items())}
    s["wallet"] = {f"{n:g}": wallet_run(as_bets(done), cfg.wallet_usd, n) for n in (15, 30, 50, 100)}
    s["exam"] = {}
    for k, ps in (("game", [p for p in done if p.get("kind", "game") == "game"]), ("lines", [p for p in done if p.get("kind", "game") != "game"])):
        if ps:
            s["exam"][k] = exam(ps, cfg)
    return s


def text(s, cfg):
    """The summary as plain text for the hourly report."""
    L = [f"Почти решённый матч (бумага, без заявок): закрыто ставок {s['games']}, ждут исхода {s['open']}, матчей идёт сейчас {s['live']}; заявок {s['orders']}, исполнено {s['filled']}"]
    a = s.get("all")
    if a:
        L.append(f"итог {a['pnl']:+.2f}$ на {a['shares']} акций по {a['price']:.3f} ({a['c_share']:+.2f} c на акцию), проиграно {a['lost']} (модель обещала {a['promised']}), t {a['t']}; "
                 f"через 5 минут цена выше уплаченной на {a['mark'] if a['mark'] is not None else 0:+.2f} c")
        for k, name in (("game", "победитель матча"), ("lines", "разница и сумма очков")):
            if k in s["exam"]:
                n, lost, v = s["exam"][k]
                L.append(f"экзамен «{name}» (правила от 24 Dec 2026, отчёт 173): {n} ставок, проиграно {lost}: {v or 'идёт'}")
        for k, name in (("kind", "рынок"), ("league", "лига"), ("phase", "момент"), ("day", "день")):
            for x, t in s["by"][k].items():
                L.append(f"  {name} {KINDS.get(x, x)}: {t['games']} / {t['lost']} проиграно / {t['pnl']:+.2f}$ / {t['c_share']:+.2f} c")
        for n, (pnl, g, w) in s["wallet"].items():
            L.append(f"  кошелёк ${cfg.wallet_usd:g}, до {n} акций на ставку: {pnl:+.2f}$ за {g} ставок, худший день {w:+.2f}$")
    return "\n".join(L) + "\n"
