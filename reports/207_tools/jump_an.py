"""python jump_an.py [jump.pkl] : income by the seconds since the last jump in another market of the same game"""
import pickle, collections, math, sys, numpy as np
from top2 import grp
Z = pickle.load(open(sys.argv[1] if len(sys.argv) > 1 else "jump.pkl", "rb")); DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 109
CH, MI, TO = {.06: 10., .03: 8., .02: 6.}, {.20: 5., .12: 5.}, {.60: 3., .50: 2.5, .40: 2., .30: 1.5}
def play(X, mode, rungs, cap):
    G = collections.defaultdict(dict); I = {}
    for x in X:
        if x[0] == mode and x[1] in rungs and x[11] < cap: k = (x[2], x[7], x[8]); G[k][x[1]] = max(x[3], G[k].get(x[1], 0.)); I[k] = x
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        x = I[t, c, s]; used = cost = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = x[10]; used += q; cost += q * p
        if used: P.append((t, cost, used * x[4] - cost, x[16], x[13], x[14], x[15], grp(x[6]), x[9], x[12]))
    return P
def line(P):
    if len(P) < 3: return f"{len(P):4d}"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; W[int(x[0] // 604800)] += x[2]
    e = np.array(list(E.values())); top = sum(sorted((x[2] for x in P), reverse=True)[:5]); return f"{len(P):4d} purchases ${c:6.0f} -> {g:+6.0f} ({g / c:+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}, no best five {g - top:+6.0f}, won {np.mean([x[2] > 0 for x in P]):.0%}, weeks {sum(v > 0 for v in W.values())}/{len(W)}"
B = ((0, 3), (3, 10), (10, 30), (30, 120), (120, 900), (900, 1e10))
if __name__ == "__main__":
    for g in ("soccer+rest", "esports", "ALL without nba"):
        X = [x for x in Z if (grp(x[6]) == g if g != "ALL without nba" else x[6] != "nba")]
        for name, r, cap in (("cheap", CH, 1e6), ("middle", MI, 1e5), ("top", TO, 1e5)):
            for mode in ("once", "same"):
                P = play(X, mode, r, cap); print(f"\n{g} {name} {'FIRST orders only' if mode == 'once' else 'every order'}: {line(P)}")
                for a, b in B: print(f"   other market jumped {a:>3g}-{b:<5g}s ago {line([x for x in P if a <= x[4] < b])}")
                print(f"   ... in the same second  {line([x for x in P if x[5] == 0])}\n   ... own market 1-30 s ago {line([x for x in P if x[6] <= 30])}")
