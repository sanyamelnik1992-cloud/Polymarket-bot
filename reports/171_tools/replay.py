#!/usr/bin/env python3
"""The rule of pmbot/dips.py on the tapes of closed markets (reports/171): the signals by the bot's own code, the purchases and sales by the trades of others.
python replay.py DIR [DIR ...]      (folders of tapes.py)

Purchase: the first trade from 1 to 60 minutes after the signal at which somebody could buy the side at least 20 cents under its old value (>= 5 shares), at that price.
Sale: our resting ask 3 cents under the old value when somebody buys above it, from 24 h after the purchase the first trade of a seller (>= 5 shares) after the fee, else the payout."""
import bisect
import calendar
import gzip
import json
import os
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from pmbot import dips as P                                    # noqa: E402

DAY = 86400.0
C = P.Cfg()
# today's rates; markets without a rate at that time pay the usual one of their family
RATE = {"finance_prices_fees": .05, "economics_fees": .01, "culture_fees": .01, "tech_fees": .05, "mentions_fees": .01, "politics_fees": .01, "politics_elections_fees": .05, "general_fees": .05, "weather_fees": .01}
FAMILY = {"politics": .031, "other": .031, "culture": .01, "geopolitics": .018, "ai": .048, "tweets": .01, "economy": .01, "mentions": .01, "weather": .042, "earnings": .012}
LAGS = ((60, 0), (300, 0), (900, 0), (1800, 0), (60, 1))         # (seconds after the signal, how many fitting trades go to others first)


def at(s):
    s = s.replace("T", " ")
    return calendar.timegm(tuple(int(s[a:b] or 0) for a, b in ((0, 4), (5, 7), (8, 10), (11, 13), (14, 16), (17, 19))))


def trade(tp, s, v, t0, T, close, won, rate, lag, skip, buys, sells):
    """one purchase `lag` seconds or more after the signal -> (time, ask, shares offered, result of the rule, its end, result without a sale to a bid, its end) or None"""
    j = [i for i in range(bisect.bisect_left(tp.t, t0 + lag), bisect.bisect_right(tp.t, t0 + 3600)) if i in buys and buys[i] <= v - C.drop + 1e-9 and buys[i] >= C.lo - 1e-9 and tp.n[i] >= 5]
    if skip:
        j = [i for i in j if tp.t[i] > tp.t[j[0]]]
    if not j:
        return None
    j = j[0]
    te, a, tg = tp.t[j], buys[j], P.target(v, C)
    n = len(tp.t)
    hit = next((tp.t[i] for i in range(bisect.bisect_right(tp.t, te), n) if i in buys and buys[i] > tg + 1e-9), None)
    b = next((i for i in range(bisect.bisect_left(tp.t, te + DAY), n) if i in sells and tp.n[i] >= 5), None)
    xt, xp, bid = (tp.t[b], sells[b], True) if b is not None and tp.t[b] < close else (close, won, False)
    c1 = a + P.fee(rate, a)
    held = (tg, hit) if hit is not None else (won, close)
    r = held if hit is not None and hit <= max(xt, te + DAY) else (xp - (P.fee(rate, xp) if bid else 0), xt)
    return te, a, tp.n[j], r[0] - c1, r[1], held[0] - c1, held[1]


def event(x):
    d, e = x
    f = os.path.join(d, "tapes", e[0] + ".json.gz")
    fam = P.fam(e[1])
    if not os.path.exists(f) or e[3] > C.event_volume or fam in ("price", "esports"):
        return []
    by, out = {}, []
    with gzip.open(f) as g:
        for r in json.load(g):
            by.setdefault(int(r[1]), []).append(r)
    for k, rows in by.items():
        _, end, closed, pr, ft = e[4][k]
        end = end or e[2]
        if len(rows) < 3 or not end or len(pr) != 2 or {str(pr[0]), str(pr[1])} != {"0", "1"}:
            continue
        rows.sort(key=lambda r: r[0])
        T, close = at(end), at(closed) if closed else at(end)
        rate = RATE.get(ft, .05) if ft else FAMILY.get(fam, .031) if end < "2026-05-01" else 0.0
        tp = P.Tape()
        tp.t, tp.p, tp.n = [r[0] for r in rows], [r[4] if r[2] == 0 else 1 - r[4] for r in rows], [r[5] for r in rows]
        tp.a = [(r[3] == 1) == (r[2] == 0) for r in rows]
        side = [({i: p for i, (p, a) in enumerate(zip(tp.p, tp.a)) if a}, {i: p for i, (p, a) in enumerate(zip(tp.p, tp.a)) if not a}),
                ({i: 1 - p for i, (p, a) in enumerate(zip(tp.p, tp.a)) if not a}, {i: 1 - p for i, (p, a) in enumerate(zip(tp.p, tp.a)) if a})]
        free = {0: 0.0, 1: 0.0}
        for i, t in enumerate(tp.t):
            z = tp.dip(i, C)
            if not z or t > T - DAY or t < free[z[0]]:
                continue
            s, v, a0 = z
            won = float(pr[s])
            r = [trade(tp, s, v, t, T, close, won, rate, lag, skip, *side[s]) for lag, skip in LAGS]
            out.append({"ev": e[0], "f": fam, "end": end[:10], "t0": t, "s": s, "v": v, "a0": a0, "burst": tp.burst(t), "by": r})
            free[s] = r[0][4] if r[0] else t + DAY
    return out


def stat(rows, i=3):
    """(n, mean in cents, t, % lost); the error counts an event, and a day, as one"""
    v = [100 * r[i] for _, r in rows]
    if len(v) < 5:
        return len(v), 0.0, 0.0, 0.0
    m, se = sum(v) / len(v), 0.0
    for key in (lambda q, r: q["ev"], lambda q, r: int(r[0] // DAY)):
        g = {}
        for (q, r), x in zip(rows, v):
            g[key(q, r)] = g.get(key(q, r), 0.0) + x - m
        se = max(se, sum(x * x for x in g.values()) ** 0.5 / len(v))
    return len(v), m, m / se, 100 * sum(x < 0 for x in v) / len(v)


def show(name, rows, i=3):
    n, m, t, lost = stat(rows, i)
    print(f"  {name:44s} {n:6d}  {m:+6.2f} c  t {t:5.1f}  in the red {lost:3.0f} %  paid {100 * sum(r[1] for _, r in rows) / max(1, len(rows)):.0f} c")


def wallet(rows, W, frac=0.03):
    pos = {str(i): {"ev": q["ev"], "t": r[0], "n": int(min(r[2], 200)), "cost": r[1] * int(min(r[2], 200)), "got": (r[1] + r[3]) * int(min(r[2], 200)), "t_out": r[4], "left": 0} for i, (q, r) in enumerate(rows) if r[2] >= 5}
    usd, low, n, days = P.wallet(list(pos.values()), start=W, frac=frac)
    return f"${W:.0f}: {usd / days:+.2f} a day, deepest fall ${low:.0f}, {n / days:.1f} purchases a day"


def main():
    ev = []
    for d in sys.argv[1:]:
        with open(os.path.join(d, "events.json")) as f:
            ev += [(d, e) for e in json.load(f)]
    with Pool(min(4, os.cpu_count())) as p:
        sig = [r for x in p.imap_unordered(event, ev, chunksize=40) for r in x]
    S = {"found on: May - Sep 2026": lambda q: q["end"] >= "2026-05-01" and q["t0"] < 1790812800, "check: Oct - Dec 2026": lambda q: q["end"] >= "2026-05-01" and q["t0"] >= 1790812800, "check: ended before May 2026": lambda q: q["end"] < "2026-05-01"}
    for name, fn in S.items():
        a = [q for q in sig if fn(q)]
        b = [(q, q["by"][0]) for q in a if q["by"][0]]
        quiet = [x for x in b if x[0]["burst"] < C.quiet]
        print(f"{name}: {len(a)} signals, {sum(q['burst'] < C.quiet for q in a)} of them quiet, with a later purchase of somebody {len(b)} / {len(quiet)}")
        for nm, lo, hi in (("fewer than 10 trades in the last hour", 0, 10), ("10-20", 10, 21), ("more than 20", 21, 1e9)):
            show(nm, [x for x in b if lo <= x[0]["burst"] < hi])
        show("quiet, never sold to a bid", quiet, 5)
        for k, (lag, skip) in enumerate(LAGS[1:], 1):
            show(f"quiet, bought {lag // 60} min or more later" if not skip else "quiet, the first later offer went to another", [(q, q["by"][k]) for q in a if q["burst"] < C.quiet and q["by"][k]])
        for nm, k in (("", 0), (" (the first later offer went to another)", len(LAGS) - 1)):
            for W in (300.0, 1000.0):
                print(f"  quiet, 3 % a purchase{nm}, wallet", wallet([(q, q["by"][k]) for q in a if q["burst"] < C.quiet and q["by"][k] and q["t0"] >= 1746057600], W))
        for f in sorted({q["f"] for q, _ in quiet}, key=lambda f: -sum(q["f"] == f for q, _ in quiet)):
            show("    " + f, [x for x in quiet if x[0]["f"] == f])
    m = {}
    for q in sig:
        if q["burst"] < C.quiet and q["by"][0]:
            m.setdefault(time.strftime("%Y-%m", time.gmtime(q["t0"])), []).append((q, q["by"][0]))
    print("by month, quiet:", ", ".join(f"{k} {len(v)} / {stat(v)[1]:+.1f}" for k, v in sorted(m.items()) if len(v) >= 20))


if __name__ == "__main__":
    main()
