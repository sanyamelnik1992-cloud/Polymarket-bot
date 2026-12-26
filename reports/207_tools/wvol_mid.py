"""Income of the middle ladder (20 / 12 c, $5) by the volume of the market so far, soccer and all: per market. python wvol_mid.py"""
import json, collections, numpy as np, pickle, math
from top2 import grp
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
E = [0, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 1e9]; N = collections.Counter(); V = {}
for w in WS:
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if grp(sp) != "soccer+rest" or sp in ("ufc", "mma", "boxing", "mlb"): continue
        for m in e[5]: V[m[0]] = m[5] or 0; N[int(np.searchsorted(E, m[5] or 0, "right"))] += 1
X = [x for x in pickle.load(open("capv.pkl", "rb")) if x[7] in V and x[0] in ("same", "once")]
for mode in ("once", "same"):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol, bef, tot in X:
        if name != mode or p not in (.20, .12) or bef >= 1e5: continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, closed)
    busy, inc, cost, k_ = {}, collections.Counter(), collections.Counter(), collections.Counter()
    for (t, c, s), d in sorted(G.items()):
        used = 0.; b = int(np.searchsorted(E, V[c], "right"))
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(5. / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = I[t, c, s][1]; used += q; inc[b] += q * (I[t, c, s][0] - p); cost[b] += q * p; k_[b] += 1
    tot = sum(inc.values()); print(mode, "income", round(tot), "on", round(sum(cost.values())))
    for b in sorted(N):
        if inc[b] or k_[b]: print(f"   volume {E[b - 1]:>7.0f}-{E[b] if b < len(E) else 0:<9.0f}: {N[b]:6d} markets, {k_[b]:4d} bids ${cost[b]:6.0f} -> {inc[b]:+6.0f} ({inc[b] / tot:4.0%}), a market {inc[b] / N[b]:+.4f} $")
