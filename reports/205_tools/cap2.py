"""Income by the dollars a bid, every ladder with its own bids, every order of the second counted (mode same) or the first one only (once); held to the result. python cap2.py"""
import pickle, collections, math, sys, numpy as np
from top2 import grp
X = pickle.load(open("cap.pkl", "rb")); DAYS = 109
def orders(mode):
    G = collections.defaultdict(dict)
    for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol in X:
        if name == mode: G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)) ; I[t, c, s] = (pay, eid, sp, closed, vol, ref)
    return sorted(G.items())
I = {}; O = {m: orders(m) for m in ("same", "once")}
def play(mode, rungs, skip=lambda sp: False, maxvol=1e6, cap=1e9):
    """rungs: {price: dollars}. One open purchase a rung, market and side; what the higher rungs took is gone for the lower ones."""
    busy, P, open_ = {}, [], []
    for (t, c, s), d in O[mode]:
        pay, eid, sp, closed, vol, ref = I[t, c, s]
        if skip(sp) or vol >= maxvol: continue
        used = cost = got = 0.
        for p in sorted(d, reverse=True):
            if p not in rungs or busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; cost += q * p
        if used: P.append((t, cost, used * pay - cost, eid, sp, closed))
    return P
def show(P):
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); D, E = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: D[int(x[0] // 86400)] += x[2]; E[x[3]] += x[2]
    e = np.array(list(E.values())); v = np.array([D.get(k, 0.) for k in range(min(D), max(D) + 1)]); cum = np.cumsum(v); dd = (np.maximum.accumulate(np.maximum(cum, 0)) - cum).max()
    return f"{len(P) / DAYS:5.1f} a day ${c / DAYS:7.1f} {g / DAYS:+7.1f} {g / c:+5.0%} t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f} days in plus {np.mean(v > 0):.0%} worst {v.min():+6.0f} deepest fall {dd:5.0f}"
if __name__ == "__main__":
    CH = {.06: 10., .03: 8., .02: 6.}; MI = {.20: 5., .12: 5.}; TO = {.60: 3., .50: 2.5, .40: 2., .30: 1.5}
    ns = lambda sp: grp(sp) in ("soccer+rest", "nhl", "nfl")
    for mode in ("same", "once"):
        print("\n#", mode)
        for k in (1, 2, 4, 8, 16): print(f"  cheap x{k:<3d}", show(play(mode, {p: S * k for p, S in CH.items()})))
        for k in (1, 2, 4, 8, 16): print(f"  mid   x{k:<3d}", show(play(mode, {p: S * k for p, S in MI.items()}, maxvol=1e5)))
        for k in (1, 2, 4, 8, 16): print(f"  top   x{k:<3d}", show(play(mode, {p: S * k for p, S in TO.items()}, skip=ns, maxvol=1e5)))
