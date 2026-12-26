"""Bids during esports: what each price earns at a growing stake, every order of the same second counted, volume as known at the moment. python esp1.py"""
import pickle, collections, math, numpy as np
from top2 import grp
X = [x for x in pickle.load(open("capv.pkl", "rb")) if grp(x[6]) == "esports"]
def play(mode, rungs, cap=1e6, sel=None):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, s_, c, s, ref, closed, vol, bef, tot in X:
        if name != mode or p not in rungs or bef >= cap or (sel and not sel(s_, t)): continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, s_)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, s_ = I[t, c, s]; used = cost = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; cost += q * p
        if used: P.append((t, cost, used * pay - cost, eid, s_))
    return P
def show(P, days=109):
    if len(P) < 5: return f"{len(P)}"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, D, W = collections.defaultdict(float), collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; D[int(x[0] // 86400)] += x[2]; W[int(x[0] // 604800)] += x[2]
    e, d = np.array(list(E.values())), np.array(list(D.values())); return f"{len(P) / days:4.1f} a day ${c / days:6.1f} -> {g / days:+6.1f} ({g / c:+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f} weeks {sum(v > 0 for v in W.values())}/{len(W)} worst day {d.min():+.0f}"
if __name__ == "__main__":
    print(collections.Counter(x[6] for x in X).most_common(12))
    for p in (.06, .12, .20, .30, .40, .50, .60):
        for u in (5, 10, 20, 40): print(f"  {p:.2f} ${u:3d}: {show(play('same', {p: u}))}   | once {show(play('once', {p: u}))[:36]}")
    print("four top prices together"); 
    for k in (1, 2, 4, 8): print(f"  {5 * k:3d} shares: {show(play('same', {.60: 3. * k, .50: 2.5 * k, .40: 2. * k, .30: 1.5 * k}, 1e5))}")
    print("all nine prices as live, and bigger in the top ones");
    for k in (1, 2, 4, 8): print(f"  top x {k}: {show(play('same', {.06: 10., .03: 8., .02: 6., .20: 5., .12: 5., .60: 3. * k, .50: 2.5 * k, .40: 2. * k, .30: 1.5 * k}))}")
