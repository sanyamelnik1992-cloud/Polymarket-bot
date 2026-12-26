"""Income of the cheap ladder (live lines) by the volume of the market, soccer: per market that was played. python wvol.py"""
import json, collections, numpy as np, pickle
from top2 import grp
from slack_an import play, USD, Z
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
E = [0, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 1e6]; N = collections.Counter(); V = {}
for w in WS:
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if grp(sp) != "soccer+rest" or sp in ("ufc", "mma", "boxing", "mlb"): continue
        for m in e[5]: V[m[0]] = m[5] or 0; N[int(np.searchsorted(E, m[5] or 0, "right"))] += 1
G, C, K = collections.Counter(), collections.Counter(), collections.Counter()
P = {}
X = [x for x in Z if x[6] in V]
for t, cost, gain, eid, sp, p, m_, how in play(X, tuple(USD), {p: .28 for p in USD}): pass
# play() does not return the market: again by market
import math
def by_market(X, L=.28):
    D = collections.defaultdict(dict); I = {}
    for x in X:
        if x[9] >= L - 1e-9 and x[8] <= .985: k = (x[1], x[6], x[7]); D[k][x[0]] = max(x[2], D[k].get(x[0], 0.)); I[k] = x
    busy, out = set(), []
    for (t, c, s), d in sorted(D.items()):
        used = 0.
        for p in sorted(d, reverse=True):
            if (c, s, p) in busy: continue
            q = min(max(5, math.floor(USD[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy.add((c, s, p)); used += q; out.append((c, q * p, q * (I[t, c, s][3] - p)))
    return out
for c, co, g in by_market(X): b = int(np.searchsorted(E, V[c], "right")); G[b] += g; C[b] += co; K[b] += 1
tot = sum(G.values()); print("total income", round(tot), "of", round(sum(C.values())))
for b in sorted(N): print(f"volume {E[b - 1]:>8.0f} - {E[b] if b < len(E) else 0:>8.0f}: {N[b]:6d} markets, {K[b]:4d} purchases ${C[b]:6.0f} -> {G[b]:+7.0f} ({G[b] / tot:4.0%} of the income), a market {G[b] / N[b]:+.3f} $")
