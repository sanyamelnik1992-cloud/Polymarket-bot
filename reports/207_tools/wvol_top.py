"""Upper ladder in soccer before the end game: income by the volume of the market (final, and so far), a market and a place. python wvol_top.py"""
import collections, json, numpy as np, pickle
from top2 import grp
from late_soc import X, ST, TY, WS, DAYS
import late_soc4 as Q
E = [0, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 1e12]; N = collections.Counter(); V = {}
for w in WS:
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if grp(sp) != "soccer+rest" or sp in ("ufc", "mma", "boxing", "mlb"): continue
        for m in e[5]: V[m[0]] = m[5] or 0; N[int(np.searchsorted(E, m[5] or 0, "right"))] += 1
for mode in ("once", "same"):
    P = []
    # Q.play drops the condition id: rebuild with it
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol, bef, tot in X:
        if name != mode or p not in Q.PS or bef >= 1e5 or (t - ST[c]) / 60 >= (35 if TY[c] in Q.H1 else 90): continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, closed, bef)
    busy, inc, cost, k_ = {}, collections.Counter(), collections.Counter(), collections.Counter()
    for (t, c, s), d in sorted(G.items()):
        used = 0.; b = int(np.searchsorted(E, V[c], "right"))
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(5, d[p] - used)
            if q < 1: continue
            busy[c, s, p] = I[t, c, s][1]; used += q; inc[b] += q * (I[t, c, s][0] - p); cost[b] += q * p; k_[b] += 1
    T = sum(inc.values()); print(mode, "income", round(T), "on", round(sum(cost.values())))
    for b in sorted(N):
        print(f"   final volume {E[b - 1]:>7.0f}-{E[b] if b < len(E) else 0:<9.0f}: {N[b]:6d} markets, {k_[b]:4d} bids ${cost[b]:6.0f} -> {inc[b]:+6.0f} ({inc[b] / T:4.0%}), a market {inc[b] / N[b]:+.4f} $")
