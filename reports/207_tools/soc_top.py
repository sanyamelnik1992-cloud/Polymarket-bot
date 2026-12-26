"""Soccer in the third and second ladder when only the FIRST order of a second reaches us (h = 0) and when a share h of the later ones does, by kind of market, 16 weeks. python soc_top.py"""
import pickle, collections, math, json, glob, numpy as np
from top2 import grp
X = [x for x in pickle.load(open("capv.pkl", "rb")) if grp(x[6]) == "soccer+rest" and x[0] in ("same", "once")]
TYPE = {m[0]: m[8] for f in glob.glob("games/w*.json") for e in json.load(open(f)) for m in e[5]}
def play(mode, rungs, cap, kinds=None, gap=0.):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, s_, c, s, ref, closed, vol, bef, tot in X:
        if name != mode or p not in rungs or bef >= cap or (kinds and TYPE.get(c) not in kinds) or ref < p + gap - 1e-9: continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed = I[t, c, s]; used = cost = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; cost += q * p
        if used: P.append((t, cost, used * pay - cost, eid, TYPE.get(c)))
    return P
def show(P, days=109):
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W, D = collections.defaultdict(float), collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; W[int(x[0] // 604800)] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values())); return f"{len(P) / days:5.1f} a day ${c / days:6.1f} -> {g / days:+6.1f} ({g / c:+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f} weeks {sum(v > 0 for v in W.values())}/{len(W)} worst day {min(D.values()):+.0f}"
TO5 = {.60: 3., .50: 2.5, .40: 2., .30: 1.5}
for gap in (0., .30):
    for mode in ("once", "same"): print(f"third ladder, 5 shares, gap {max(gap, .2):.1f}, {'only the first order (h = 0)' if mode == 'once' else 'all orders of the second (h = 1)'}: {show(play(mode, TO5, 1e5, gap=gap))}")
for k in (2, 4): print(f"third ladder x{k}, first order only: {show(play('once', {p: u * k for p, u in TO5.items()}, 1e5))}")
print("by price, first order only, $5 each:"); [print(f"   {p:.2f}: {show(play('once', {p: 5.}, 1e5))}   | all {show(play('same', {p: 5.}, 1e5))[:40]}") for p in (.12, .20, .30, .40, .50, .60)]
print("by kind, first order only"); P = play("once", TO5, 1e5); [print(f"   {str(k):34s} {show([x for x in P if x[4] == k])}") for k, _ in collections.Counter(x[4] for x in P).most_common(10)]
