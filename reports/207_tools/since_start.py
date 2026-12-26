"""When do the falls come: minutes since the listed start of the game. Three live ladders, 16 weeks. python since_start.py"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import json, pickle, collections, math, numpy as np
import rule as R
from top2 import grp
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]; DAYS = 109
ST = {}
for w in WS:
    for e in json.load(open(f"games/{w}.json")):
        for m in e[5]:
            s = R.start(e, m)
            if s: ST[m[0]] = s
X = [x for x in pickle.load(open("capv.pkl", "rb")) if x[6] != "nba" and x[7] in ST and x[0] in ("same", "once")]; print(len(X))
def play(X, mode, rungs, cap):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol, bef, tot in X:
        if name != mode or p not in rungs or bef >= cap: continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, ref, sp)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, ref, sp = I[t, c, s]; used = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; P.append((t, q * p, q * (pay - p), eid, sp, (t - ST[c]) / 60))
    return P
B = [0, .25, .5, 1, 2, 3, 5, 10, 15, 30, 60, 90, 120, 180, 1e9]
for nm, U, cap in (("cheap 6 / 3 / 2 c", {.06: 10., .03: 8., .02: 6.}, 1e6), ("middle 20 / 12 c", {.20: 5., .12: 5.}, 1e5), ("upper 60 - 30 c, 5 shares", {.60: 3., .50: 2.5, .40: 2., .30: 1.5}, 1e5)):
    for g in (("soccer+rest",), ("esports",), None):
        Y = [x for x in X if g is None or grp(x[6]) in g]
        if g is None: Y = [x for x in Y if grp(x[6]) not in ("soccer+rest", "esports")]
        P = play(Y, "once", U, cap); T = sum(x[2] for x in P); print(f"{nm}, {g[0] if g else 'other sports'}: {len(P)} bids, {T / DAYS:+.1f} a day")
        cells = []
        for a, b in zip(B, B[1:]):
            Z = [x for x in P if a <= x[5] < b]
            if Z: cells.append(f"{a:g}-{b if b < 1e8 else 0:g} min {len(Z)}: ${sum(x[1] for x in Z) / DAYS:.2f} -> {sum(x[2] for x in Z) / DAYS:+.2f} ({sum(x[2] for x in Z) / max(T, 1e-9):.0%})")
        print("   " + " | ".join(cells))
