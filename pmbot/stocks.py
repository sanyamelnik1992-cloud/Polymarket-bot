"""US stocks on the last session of their market: the almost decided side that is still sold below its chance (reports/170). PAPER only, no orders, no keys.

The rule, frozen on 24 Dec 2026 22:00 UTC (fitted on the history 2023 - Feb 2026, checked on the public trades of 1 May - 23 Dec 2026):
- a market decided by the close of today's regular session (Up or Down, above a level, week's close above a level or in a range) or by a touch of a level in today's rest;
- its chance from the present price, the distance to the level and the usual rest of the day of that stock (chance by history, never a normal curve);
- purchase: a side with a chance >= 99.5 % at an ask of 0.95-0.99, at least half a cent under the chance after the fee, once a market, from 7 minutes after the open to
  1 minute before the close, held to the payout. No days of a rate decision of the Fed, no short sessions.
The group "cheap" is the same purchase when the best ask is 0.50-0.95: rare, it pays much more or the market knows something. It is recorded apart and not examined.
Prices: two public sources without keys, the index price of the exchange's perpetuals and the oracle price of Hyperliquid's stock perpetuals. When they disagree, no trade."""
import datetime as dt
import math
import re
import time
import tomllib
from dataclasses import dataclass, fields
from zoneinfo import ZoneInfo

import numpy as np

from pmbot.dates import js, ts

NY = ZoneInfo("America/New_York")
N = 390                                                        # minutes of a regular session
FEE = 0.05                                                     # the fee rate of these markets when Gamma gives none
MONTHS = "january february march april may june july august september october november december".split()
# Decision days of the Fed (federalreserve.gov, read 24 Dec 2026), holidays and short sessions of the NYSE (nyse.com, the same day)
FOMC = set("2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28 2026-12-09 "
           "2027-01-27 2027-03-17 2027-04-28 2027-06-09 2027-07-28 2027-09-15 2027-10-27 2027-11-17 2028-01-26".split())
HOLIDAYS = set("2026-12-25 2027-01-01 2027-01-18 2027-02-15 2027-03-26 2027-05-31 2027-06-18 2027-07-05 2027-09-06 2027-11-25 2027-12-24".split())
HALF = {"2026-11-27", "2026-12-24", "2027-11-26"}
LAST_DAY = "2027-12-31"                                        # the calendar above ends here: later days are not traded

# our name (as in the slugs of the markets): symbol of the exchange's perpetual, of Hyperliquid's, 1 = index or fund (its own tail table), text in the source of the market's rules
STOCKS = {**{x: (x.upper(), x.upper(), 0, f"Equity.US.{x.upper()}") for x in "aapl msft nvda tsla amzn meta pltr coin hood mstr rklb spcx mu skhy".split()},
          "googl": ("GOOG", "GOOGL", 0, "Equity.US.GOOGL"), "nflx": (None, "NFLX", 0, "Equity.US.NFLX"), "ewy": ("EWY", "EWY", 1, "Equity.US.EWY"),
          "usa500": ("SP500", None, 1, "us500-usd-regularhours"), "usa500-etf": ("SP500", None, 1, "Equity.US.SPY"), "spx": ("SP500", None, 1, "GSPC")}
CURVE = {"usa500": "spx", "usa500-etf": "spy"}                 # whose usual day it has

HIT = ("hit", "mhit")
EXAM_F = ("ud", "cab", "abw", "wk", "hit")                      # the families of the study; those of a month's end are recorded apart
_D = r"([a-z]+)-(\d{1,2})-(\d{4})"
SLUGS = [("ud", re.compile(rf"^([a-z0-9]+(?:-etf)?)-up-or-down-on-{_D}$")), ("cab", re.compile(rf"^([a-z0-9]+(?:-etf)?)-closes?-above-on-{_D}$")), ("abw", re.compile(rf"^([a-z0-9]+)-above-on-{_D}$")),
         ("wk", re.compile(rf"^([a-z0-9]+)-week-{_D}$")), ("hit", re.compile(rf"^will-([a-z0-9]+)-hit-week-of-{_D}$")), ("mab", re.compile(r"^([a-z0-9]+)-above-in-[a-z]+-\d{4}$")),
         ("mwk", re.compile(r"^(spx)-close-[a-z]+-\d{4}$")), ("mhit", re.compile(r"^(?:what-price-will-)?([a-z0-9]+)-hit-(?:in-)?[a-z]+-\d{4}$"))]
_P = r"\$?([\d,]+(?:\.\d+)?)"


# ---------------------------------------------------------------------------------------------------------------------------------
def session(day):
    """(open, close) of the regular session of a New York date in unix seconds; None = the exchange is closed or the calendar does not know the day"""
    d = dt.date.fromisoformat(day)
    if d.weekday() > 4 or day in HOLIDAYS or day > LAST_DAY:
        return None
    o = dt.datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY).timestamp()
    return o, o + 60 * (210 if day in HALF else N)


def ny_day(t):
    return dt.datetime.fromtimestamp(t, NY).strftime("%Y-%m-%d")


def before(day):
    """the last session before a date"""
    d = dt.date.fromisoformat(day)
    while True:
        d -= dt.timedelta(days=1)
        if session(d.isoformat()):
            return d.isoformat()


def traded(day):
    """is this a day of the rule?"""
    return session(day) is not None and day not in HALF and day not in FOMC


def level(f, title):
    """(low, high) of what makes Yes true: the close is above low and below high (None = open side); touch markets: (level, +1 up / -1 down)"""
    s = (title or "").strip()
    num = lambda x: float(x.replace(",", ""))                  # noqa: E731
    if f in HIT:
        g = re.fullmatch(rf"([↑↓])\s*{_P}", s)
        return (num(g.group(2)), 1 if g.group(1) == "↑" else -1) if g else None
    if f in ("cab", "abw", "mab"):
        g = re.fullmatch(_P, s)
        return (num(g.group(1)), None) if g else None
    if g := re.fullmatch(rf"<\s*{_P}", s):
        return None, num(g.group(1))
    if g := re.fullmatch(rf">\s*{_P}", s):
        return num(g.group(1)), None
    if g := re.fullmatch(rf"{_P}\s*[-–]\s*{_P}", s):
        return num(g.group(1)), num(g.group(2))
    return None


def markets(e, now):
    """The markets of one event (as Gamma gives it) that a session's close or its rest decides: [dict]; an event we cannot read with certainty gives nothing."""
    slug = e.get("slug") or ""
    f = u = None
    for f, r in SLUGS:
        if g := r.match(slug):
            u = g.group(1)
            break
    if u not in STOCKS:
        return []
    out = []
    for m in e.get("markets") or []:
        toks, outs, end = js(m.get("clobTokenIds")), js(m.get("outcomes")), ts(m.get("endDate"))
        if m.get("closed") or m.get("acceptingOrders") is False or len(toks) != 2 or not end or end < now or STOCKS[u][3] not in (m.get("resolutionSource") or ""):
            continue
        day = ny_day(end)
        s = session(day)
        if not s or (end < s[1] if f == "mhit" else end != s[1]):
            continue
        if f == "ud":
            if outs != ["Up", "Down"]:
                continue
            lv = (None, None)
        else:
            lv = level(f, m.get("groupItemTitle"))
            if outs != ["Yes", "No"] or lv is None or (f not in HIT and lv[0] is not None and lv[1] is not None and lv[0] >= lv[1]):
                continue
        out.append({"cid": m["conditionId"], "f": f, "u": u, "day": day, "T": s[1], "toks": toks, "lo": lv[0], "hi": lv[1], "fee": float((m.get("feeSchedule") or {}).get("rate") or FEE), "slug": slug,
                    "q": m.get("question") or "", "vol": round(float(m.get("volumeNum") or 0)), "nr": bool(m.get("negRisk"))})
    return out


# ---------------------------------------------------------------------------------------------------------------------------------
CAP, HL, W, G = 0.03 ** 2, 15, 90, 0.7                          # own choices of the study, made before its first run
BINS = np.array([0, 10, 30, 60, 120, 200, 300, 390])            # minutes left
STEP = 0.1                                                      # of the distances in the tables


class Curve:
    """How much a stock usually moves in the rest of the day (R) and in the last 90 minutes (L) at each minute: exponential means of squared one-minute returns over the days before."""

    def __init__(self, r, last, n):
        self.r, self.last, self.n = np.asarray(r, float), np.asarray(last, float), float(n)

    @staticmethod
    def sums(path):
        """path = minute closes from the open on -> (squares so far, squares of the last 90 minutes) at each minute"""
        x = np.log(np.asarray(path, float))
        c = np.minimum(np.diff(x, prepend=x[0]) ** 2, CAP).cumsum()
        w = c.copy()
        w[W:] = c[W:] - c[:-W]
        return c, w

    def sigma(self, path):
        """size (in logs) of the move from the last minute of the path to the close"""
        m = len(path) - 1
        w = self.sums(path[-(W + 1):] if m >= W else path)[0][-1]          # the last 90 returns
        if self.n <= 6 or not self.last[m] > 0:
            return float("nan")
        return math.sqrt(self.r[m] / self.n * (w / (self.last[m] / self.n)) ** G)

    def add(self, path):
        """a finished full session of 390 minutes"""
        c, w = self.sums(path)
        a = 0.5 ** (1 / HL)
        self.r, self.last, self.n = self.r * a + c[-1] - c, self.last * a + w, self.n * a + 1


class Model:
    """The tables of the history: T = chance that the close ends beyond a level, TT = chance that the rest of the day touches it, by distance (in sigmas), time left and kind."""

    def __init__(self, path):
        with np.load(path, allow_pickle=False) as z:
            self.t, self.tt = z["T"], z["TT"]
            sym = [str(x) for x in z["sym"]]
            self.curves = {u: Curve(z["R"][i], z["L"][i], z["n"][i]) for i, u in enumerate(sym)}
            self.close = {u: float(z["close"][i]) for i, u in enumerate(sym)}
            self.close_day = str(z["close_day"])

    @staticmethod
    def _q(tab, z, left, g):
        b = min(max(int(np.searchsorted(BINS, left, "left")) - 1, 0), len(BINS) - 2)
        a = min(abs(z), 9.99) / STEP
        i = int(a)
        return float(tab[g, b, i] * (1 - a + i) + tab[g, b, i + 1] * (a - i))

    def beyond(self, z, left, g):
        """chance that the close ends on the other side of a level z sigmas away (z < 0: we are already there)"""
        q = self._q(self.t, z, left, g)
        return q if z >= 0 else 1 - q

    def chance(self, m, s, sig, left, prev=None):
        """(chance of Yes / Up, direction): direction +1 = a falling price is what could turn the present favourite, -1 = a rising one. None = cannot be said."""
        g = STOCKS[m["u"]][2]
        if m["f"] in HIT:
            z = math.log(m["lo"] / s) / sig * m["hi"]
            return (self._q(self.tt, z, left, g) if z > 0 else 1.0), -m["hi"]
        lo, hi = (prev, None) if m["f"] == "ud" else (m["lo"], m["hi"])
        if lo is None and hi is None:
            return None
        zl, zh = (math.log(s / lo) / sig if lo else math.inf), (math.log(hi / s) / sig if hi else math.inf)
        p = 1.0 - (self.beyond(zl, left, g) if lo else 0) - (self.beyond(zh, left, g) if hi else 0)
        return min(max(p, 0.0), 1.0), (1 if s >= (lo if abs(zl) <= abs(zh) else hi) else -1)


# ---------------------------------------------------------------------------------------------------------------------------------
@dataclass
class Cfg:
    out_dir: str = "data/stocks"
    model: str = "config/stocks_model.npz"
    chance: float = 0.995
    ask_lo: float = 0.95
    ask_hi: float = 0.99
    cheap_lo: float = 0.50           # the group "cheap": the best ask from here to under ask_lo
    edge: float = 0.005              # chance - ask - fee at least
    shares: int = 20                 # paper; the summary also works out two wallets
    min_shares: float = 5.0
    first_s: float = 420.0           # after the open
    last_s: float = 60.0             # before the close
    err_bp: float = 3.0              # error of the price, two sources agree
    err1_bp: float = 6.0             # one source only
    gap_bp: float = 10.0             # sources further apart than this: no trade
    frozen_s: float = 300.0          # a price that has not moved for so long: no trade
    touch_bp: float = 5.0            # today's extreme came so close to the level of a touch market: no trade
    min_bid: float = 0.85            # touch markets: somebody must still bid this for "not touched"
    poll_s: float = 10.0
    order_s: float = 1.0             # the paper order takes what is in the book this long after the decision
    list_s: float = 1800.0
    slow_s: float = 600.0
    spy_ratio: float = 10.0433       # S&P 500 index / its fund, measured on 24 Dec 2026 (it moves ~0.4 bp a day; the fund's next dividend is on 19 Mar 2027)
    spy_until: str = "2027-03-18"


def load_cfg(path):
    with open(path, "rb") as f:
        d = tomllib.load(f)
    c = Cfg()
    known = {x.name for x in fields(Cfg)}
    for k, v in d.items():
        if k not in known:
            raise ValueError(f"unknown key {k}: this bot is paper only")
        setattr(c, k, type(getattr(c, k))(v))
    if not (c.chance >= 0.99 and 0.9 <= c.ask_lo < c.ask_hi <= 0.99 and 0.3 <= c.cheap_lo < c.ask_lo and c.edge >= 0.003 and c.shares >= c.min_shares >= 5 and c.first_s >= 420 and c.last_s >= 60 and 0 < c.err_bp <= c.err1_bp
            and 0 < c.gap_bp <= 25 and c.poll_s >= 5 and c.order_s >= 1):
        raise ValueError("bad limits")
    return c


def blend(a, b, c):
    """the price of the two sources (None = missing) -> (price, error in logs) or (None, why)"""
    if a and b:
        if abs(math.log(a / b)) * 1e4 > c.gap_bp:
            return None, "gap"
        return math.sqrt(a * b), c.err_bp / 1e4
    x = a or b
    return (x, c.err1_bp / 1e4) if x else (None, "none")


def group(ask, c):
    """of a best ask"""
    return "main" if ask >= c.ask_lo - 1e-9 else "cheap" if ask >= c.cheap_lo - 1e-9 else None


def worth(ch, ask, fee, c):
    """does the rule buy a side of this chance at this ask?"""
    return ch >= c.chance and c.cheap_lo - 1e-9 <= ask <= c.ask_hi + 1e-9 and ch - ask - fee * ask * (1 - ask) >= c.edge - 1e-9


def offers(asks, ch, fee, c):
    """(group of the best ask, what the rule may buy of these asks [(price, shares), ...] in the band of that group, the best price first)"""
    a = sorted((float(p), float(n)) for p, n in asks)
    g = group(a[0][0], c) if a else None
    return g, [(p, n) for p, n in a if g and group(p, c) == g and worth(ch, p, fee, c)]


def payout(m, side, close, prev, hi, lo):
    """our own view of the result from our own prices: 1 / 0 for this side, None = we do not know"""
    if m["f"] in HIT:
        x = hi if m["hi"] > 0 else lo
        yes = None if x is None else (x >= m["lo"] if m["hi"] > 0 else x <= m["lo"])
    elif close is None or (m["f"] == "ud" and prev is None):
        yes = None
    elif m["f"] == "ud":
        yes = close > prev
    else:
        yes = (m["lo"] is None or close > m["lo"]) and (m["hi"] is None or close < m["hi"])
    return None if yes is None else int(yes == (side == 0))


# ---------------------------------------------------------------------------------------------------------------------------------
# Results. The exam was written on 24 Dec 2026, before the first purchase. Break-even is about 1.2 % lost; the study lost 0.16 % of 2 579.
EXAM = {"n": 500, "days": 15, "ok": 2, "fail": 5, "n2": 1000, "ok2": 6}


def pnl(p):
    return p["n"] * p["pay"] - p["cost"]


def exam(rows):
    """rows = the purchases of the group "main" in the study's families in order -> (verdict, counted, lost, days)"""
    for n, ok in ((EXAM["n"], EXAM["ok"]), (EXAM["n2"], EXAM["ok2"])):
        done = [p for p in rows[:n] if p.get("pay") is not None]
        bad, days = sum(p["pay"] < 0.4 for p in done), len({p["day"] for p in done})
        if n == EXAM["n"] and bad >= EXAM["fail"] or n == EXAM["n2"] and bad > ok:
            return "failed", len(done), bad, days
        if len(done) < n or days < EXAM["days"]:
            return "running", len(done), bad, days
        if bad <= ok:
            return ("passed" if sum(map(pnl, done)) > 0 else "failed"), len(done), bad, days
    return "failed", len(done), bad, days


def wallet(rows, start, frac=0.05, one=0.5):
    """One wallet: 5 % of it a purchase from what stood in the book, at most half of it on one direction, everything is paid out after the close.
    -> (profit, worst day, purchases, days, dollars that found no place)"""
    eq, worst, n, left = start, 0.0, 0, 0.0
    days = {}
    for p in sorted((p for p in rows if p.get("pay") is not None), key=lambda p: p["t"]):
        days.setdefault(p["day"], []).append(p)
    for d in sorted(days):
        cash, out, day = eq, {1: 0.0, -1: 0.0}, 0.0
        for p in days[d]:
            want, got, cost = frac * eq, 0, 0.0
            for a, k in p["off"]:
                x = a + p["rate"] * a * (1 - a)
                j = min(int(k), int((want - cost) / x + 1e-9))
                got, cost = got + j, cost + j * x
            if got < 5:
                continue
            if cost > cash or out[p["dir"]] + cost > one * eq:
                left += cost
                continue
            cash, n = cash - cost, n + 1
            out[p["dir"]] += cost
            day += got * p["pay"] - cost
        eq, worst = eq + day, min(worst, day)
    return eq - start, worst, n, len(days), left


FAM = {"ud": "вверх или вниз за день", "cab": "закрытие выше уровня", "abw": "неделя: выше уровня", "wk": "неделя: диапазон", "hit": "неделя: касание уровня", "mab": "месяц: выше уровня", "mwk": "месяц: диапазон",
       "mhit": "месяц: касание уровня"}


def _line(r):
    d = [p for p in r if p.get("pay") is not None]
    k = sum(p["n"] for p in d)
    return {"bought": len(r), "closed": len(d), "lost": sum(p["pay"] < 0.4 for p in d), "usd": round(sum(map(pnl, d)), 2), "cents": round(100 * sum(map(pnl, d)) / k, 2) if k else None,
            "open": len(r) - len(d), "open_usd": round(sum(p["cost"] for p in r if p.get("pay") is None), 2), "model": round(100 * sum(1 - p["ch"] for p in d) / len(d), 2) if d else None}


def summarize(pos, now):
    r = sorted(pos.values(), key=lambda p: p["t"])
    cheap = [p for p in r if p["g"] == "cheap"]
    r = [p for p in r if p["g"] == "main"]
    ex, mo = [p for p in r if p["f"] in EXAM_F], [p for p in r if p["f"] not in EXAM_F]
    v = exam(ex)
    s = {"t": round(now), "exam_f": _line(ex), "month": _line(mo), "cheap": _line(cheap), "fam": {f: _line(x) for f in FAM if (x := [p for p in r if p["f"] == f])}, "exam": {"verdict": v[0], "n": v[1], "lost": v[2], "days": v[3]},
         "one": _line(list({(p["day"], p["u"], p["dir"]): p for p in reversed(ex)}.values())), "own_wrong": sum(p.get("own") is not None and p.get("pay") in (0, 1) and p["own"] != p["pay"] for p in r + cheap)}
    s["wallets"] = {}
    for a in (300, 1000):
        w = wallet(ex, float(a))
        s["wallets"][str(a)] = {"usd": round(w[0], 2), "worst_day": round(w[1], 2), "n": w[2], "days": w[3], "no_room": round(w[4])}
    return s


def text(s, pos):
    f = lambda t: time.strftime("%d %b %H:%M", time.gmtime(t))                  # noqa: E731

    def line(name, x):
        return f"{name}: куплено {x['bought']}, закрыто {x['closed']}, проиграно {x['lost']}" + (f" (модель обещала {x['model']:.2f} %), {x['cents']:+.2f} цента на акцию, ${x['usd']:+.2f}" if x["closed"] else "") + (
            f"; открыто {x['open']} на ${x['open_usd']:.0f}" if x["open"] else "")
    out = [f"«Акции США», бумага. {f(s['t'])} UTC", "", line("всего (семьи из проверки)", s["exam_f"]), line("одна ставка на акцию, день и направление", s["one"])]
    out += ["  " + line(FAM[k], x) for k, x in s["fam"].items()]
    if s["cheap"]["bought"]:
        out.append(line("отдельно, дешёвые (ask 0.50–0.95, вне экзамена)", s["cheap"]))
    for a, w in s["wallets"].items():
        if w["days"]:
            out.append(f"кошелёк ${a}, 5 % на ставку, не больше половины в одну сторону: ${w['usd']:+.2f} за {w['days']} дн. (${w['usd'] / w['days']:+.2f} в день), ставок {w['n']}, худший день ${w['worst_day']:.2f}, не поместилось ${w['no_room']}")
    e = s["exam"]
    out += ["", f"экзамен: {dict(running='идёт', passed='СДАН', failed='НЕ СДАН')[e['verdict']]}: закрыто {e['n']} из {EXAM['n']} за {e['days']} дн. (нужно {EXAM['days']}), проиграно {e['lost']} (сдан при ≤ {EXAM['ok']}, закрываем при ≥ {EXAM['fail']}, "
                f"между ними до {EXAM['n2']} ставок и ≤ {EXAM['ok2']})", f"наш расчёт итога разошёлся с биржей: {s['own_wrong']}", ""]
    for p in sorted(pos.values(), key=lambda p: -p["t"])[:60]:
        r = "ждёт итога" if p.get("pay") is None else f"{'выиграла' if p['pay'] > 0.6 else 'ПРОИГРАЛА' if p['pay'] < 0.4 else 'пополам'} ${pnl(p):+.2f}"
        out.append(f"{f(p['t'])}  {p['n']} x {p['out']} по {p['ask']:.3f} (шанс {100 * p['ch']:.2f} %, до конца {(p['T'] - p['t']) / 60:.0f} мин)  {'[дешёвая] ' if p['g'] == 'cheap' else ''}{r}  | {p['q'][:100]}")
    return "\n".join(out) + "\n"
