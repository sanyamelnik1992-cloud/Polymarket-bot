"""Where does a second dollar earn most? The three ladders at the live stake and at twice of it, by sport, 16 weeks, every order of the same second counted, volume as known at the moment. python marg.py"""
import pickle, collections, math, numpy as np
from top2 import grp
Z = pickle.load(open("capv.pkl", "rb")); G0 = collections.defaultdict(list)
for x in Z:
    if x[0] == "same": G0[x[6] if x[6] in ("nba", "ufc", "mlb", "boxing", "zuffa") else grp(x[6])].append(x)
CH, MI, TO = {.06: 10., .03: 8., .02: 6.}, {.20: 5., .12: 5.}, {.60: 3., .50: 2.5, .40: 2., .30: 1.5}
def play(X, rungs, cap):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, s_, c, s, ref, closed, vol, bef, tot in X:
        if p in rungs and bef < cap: G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed = I[t, c, s]; used = cost = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; cost += q * p
        if used: P.append((t, cost, used * pay - cost, eid))
    return P
def st(P):
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E = collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]
    e = np.array(list(E.values()) or [0.]); return c / 109, g / 109, e.sum() / max(1e-9, math.sqrt((e ** 2).sum()))
print(f"{'':14s}{'ladder':8s} live stake: $ a day -> income (t)      twice: $ -> income (t)      the added dollars: $ -> income, a dollar")
for g in sorted(G0, key=lambda g: -len(G0[g])):
    for name, r, cap in (("cheap", CH, 1e6), ("middle", MI, 1e5), ("top", TO, 1e5)):
        a, b, d = (st(play(G0[g], {p: u * k for p, u in r.items()}, cap)) for k in (1, 2, 4))
        if a[0] < .15: continue
        print(f"{g:14s}{name:8s} {a[0]:6.1f} -> {a[1]:+6.1f} (t {a[2]:+4.1f})   x2 {b[0]:6.1f} -> {b[1]:+6.1f} (t {b[2]:+4.1f})   +{b[0] - a[0]:5.1f} -> {b[1] - a[1]:+6.1f} {(b[1] - a[1]) / max(.01, b[0] - a[0]):+5.0%}   | x2 -> x4 +{d[0] - b[0]:5.1f} -> {d[1] - b[1]:+6.1f} {(d[1] - b[1]) / max(.01, d[0] - b[0]):+5.0%}")
