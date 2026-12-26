"""Ladders of bids that follow the best price (D cents under it) against the fixed ones, at once = only the first order of a fall. $60 at once, the test ends at -$30, a share of the chances caught. python relladder.py"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, math, pickle, random
import numpy as np
import rule as R
from releval import WS
from common import t_by
X = [r for w in WS for r in pickle.load(open(f"rel_{w}.pkl", "rb")) if r["sp"] != "nba"]; X.sort(key=lambda r: r["t"]); DAYS = 109
def run(rungs, fixed, lo=.15, hi=.985, gap=.2, line=.40):
    pos, P = {}, []
    for r in X:
        if pos.get((r["cid"], r["s"]), 0) > r["t"] or not lo <= r["first"] <= hi: continue
        parts, used = [], 0.
        for p, S in sorted([(math.floor((r["first"] - D) * 100 + 1e-6) / 100, S) for D, S in rungs] + [(p, S) for p, S in fixed if r["first"] >= max(line, p + gap) - 1e-9], reverse=True):
            if p < .02 - 1e-9: continue
            q = min(max(5, math.floor(S / p + 1e-9)), sum(n for y, n in r["lv"] if y <= p - .01 + 1e-6) - used)
            if q >= 1: parts.append((q, p)); used += q
        if not parts: continue
        v = r["pay"] if r["pay"] is not None else r["last"]; c = sum(q * p for q, p in parts); pos[r["cid"], r["s"]] = r["closed"]; P.append((r["t"], c, used * v - c, r["eid"], min(r["closed"], r["t"] + 72 * 3600)))
    return P
def capped(P, share, keep, usd=60., stop=30., days=14, n=400, seed=1):
    """n fortnights: each purchase is met with chance `share`, only `keep` of a gain is left, at most `usd` at work, the end at -stop -> share of fortnights that ended early, mean result, mean of the most money at work"""
    rnd = random.Random(seed); t0, t1 = P[0][0], P[-1][0]; T = [p[0] for p in P]; import bisect; out = []; ends = 0
    for _ in range(n):
        a = rnd.uniform(t0, t1 - days * 86400); open_, tot = [], 0.; i = bisect.bisect_left(T, a); dead = False
        while i < len(P) and P[i][0] < a + days * 86400:
            t, c, g, e, end = P[i]; i += 1
            for z in [z for z in open_ if z[0] <= t]: open_.remove(z); tot += z[2]
            if tot <= -stop: dead = True; break
            if rnd.random() > share: continue
            free = usd - sum(z[1] for z in open_); k = min(1., free / c)
            if k <= .05: continue
            open_.append((end, c * k, (g * keep if g > 0 else g) * k))
        if not dead: tot += sum(z[2] for z in open_); dead = tot <= -stop
        out.append(max(tot, -stop - 10) if dead else tot); ends += dead
    return ends / n, np.mean(out) / days
L = {"fixed 6 / 3 / 2 c (now)": ([], [(.06, 10), (.03, 8), (.02, 6)]), "20 c under $10": ([(.20, 10)], []), "30 c under $10": ([(.30, 10)], []), "40 c under $10": ([(.40, 10)], []), "20 + 30 + 40 c under, $5 each": ([(.2, 5), (.3, 5), (.4, 5)], []),
     "now + 30 c under $5": ([(.30, 5)], [(.06, 10), (.03, 8), (.02, 6)]), "now + 20 and 30 c under, $5 each": ([(.2, 5), (.3, 5)], [(.06, 10), (.03, 8), (.02, 6)]), "now + 12 c $5 + 20 c $5 fixed": ([], [(.2, 5), (.12, 5), (.06, 10), (.03, 8), (.02, 6)]), "now + 12 c $10 + 20 c $10 fixed": ([], [(.2, 10), (.12, 10), (.06, 10), (.03, 8), (.02, 6)])}
for k, (a, b) in L.items():
    P = run(a, b); c, g = sum(p[1] for p in P), [p[2] for p in P]; r = [capped(P, s, h) for s, h in ((.3, .5), (.3, 1 / 3))]
    print(f"{k:34s} {len(P) / DAYS:5.1f} a day ${c / DAYS:5.0f} -> {sum(g) / DAYS:+5.0f} {sum(g) / c:+5.0%} t {t_by(g, [p[3] for p in P]):4.1f} in plus {np.mean([x > 0 for x in g]):3.0%} | 30 % caught, half of a gain left: ended {r[0][0]:3.0%}, {r[0][1]:+5.1f} a day; a third left: {r[1][0]:3.0%}, {r[1][1]:+5.1f}")
