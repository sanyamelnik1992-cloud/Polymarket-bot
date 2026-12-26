"""Where does a second dollar earn most: by the price of the side before the fall. Cheap ladder 6 / 3 / 2 c ($10 / 8 / 6), 16 weeks, every order of the second. python marg3.py"""
import pickle, collections, math, numpy as np
from top2 import grp
X = [x for x in pickle.load(open("capv.pkl", "rb")) if x[6] != "nba" and x[0] in ("same", "once")]; DAYS = 109
def play(X, mode, rungs, cap=1e6):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol, bef, tot in X:
        if name != mode or p not in rungs or bef >= cap: continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, ref, sp)
    busy, P = {}, {}
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, ref, sp = I[t, c, s]; used = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; P[t, c, s, p] = (q * p, q * (pay - p), eid, ref, sp, t)
    return P
def line(P):
    if len(P) < 4: return f"{len(P)}"
    c, g = sum(x[0] for x in P), sum(x[1] for x in P); E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[2]] += x[1]; W[int(x[5] // 604800)] += x[1]
    e = np.array(list(E.values())); return f"{len(P):4d} ${c / DAYS:5.2f} -> {g / DAYS:+6.2f} a day ({g / max(c, 1e-9):+6.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f} weeks {sum(v > 0 for v in W.values())}/{len(W)}"
if __name__ == "__main__":
    U = {.06: 10., .03: 8., .02: 6.}; B = [(.40, .50), (.50, .60), (.60, .70), (.70, .80), (.80, .90), (.90, .986)]
    for mode in ("once", "same"):
        one, two = play(X, mode, U), play(X, mode, {p: 2 * u for p, u in U.items()})
        for g in ("all", "soccer+rest", "esports"):
            print(mode, g)
            for a, b in B:
                A = [v for k, v in one.items() if a <= v[3] < b and (g == "all" or grp(v[4]) == g)]; D = [(v[0] - one.get(k, (0, 0))[0], v[1] - one.get(k, (0, 0))[1], *v[2:]) for k, v in two.items() if a <= v[3] < b and (g == "all" or grp(v[4]) == g)]
                print(f"   price before {a:.2f}-{b:.2f}: today's dollars {line(A)} | the second as many {line([d for d in D if abs(d[0]) > 1e-9])}")
