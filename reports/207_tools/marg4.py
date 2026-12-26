"""The second dollar of the middle (20 / 12 c, $5) and upper (60 - 30 c, 5 shares) ladders by the price before the fall, 16 weeks. python marg4.py"""
import pickle, collections, math, numpy as np
from top2 import grp
from marg3 import line, DAYS
X = [x for x in pickle.load(open("capv.pkl", "rb")) if x[6] != "nba" and x[0] in ("same", "once")]
def play(X, mode, rungs, cap):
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
B = [(.40, .50), (.50, .60), (.60, .70), (.70, .80), (.80, .90), (.90, .986)]
for nm, U, no in (("middle 20 / 12 c $5", {.20: 5., .12: 5.}, ()), ("upper 60 - 30 c, 5 shares, no soccer / nhl / nfl", {.60: 3., .50: 2.5, .40: 2., .30: 1.5}, ("soccer+rest", "nhl", "nfl"))):
    Y = [x for x in X if grp(x[6]) not in no]
    for mode in ("once", "same"):
        one, two = play(Y, mode, U, 1e5), play(Y, mode, {p: 2 * u for p, u in U.items()}, 1e5); print(nm, "first" if mode == "once" else "every")
        for a, b in B:
            A = [v for k, v in one.items() if a <= v[3] < b]; D = [(v[0] - one.get(k, (0, 0))[0], v[1] - one.get(k, (0, 0))[1], *v[2:]) for k, v in two.items() if a <= v[3] < b]
            print(f"   {a:.2f}-{b:.2f}: now {line(A)} | second dollar {line([d for d in D if abs(d[0]) > 1e-9])}")
