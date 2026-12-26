"""The 20 and 12 cent bids in soccer's end game: which of them lose. python mid_cut2.py"""
import collections, glob, math, pickle, numpy as np
from joint_an import IX
Z = sorted((x for f in sorted(glob.glob("joint/w*.pkl")) for x in pickle.load(open(f, "rb"))), key=lambda x: x[0])
def play(p, n, mode, lo=90, hi=999):
    busy, P = {}, []
    for t, c, s, g, mi, half, ref, first, closed, bef, pay, eid, G in Z:
        if g != "soccer+rest" or bef >= 1e5 or (first if mode == "first" else ref) < max(p + .30, .40) - 1e-9 or G[IX[p]] < 1 or busy.get((c, s), 0) > t: continue
        busy[c, s] = closed; q = min(n, G[IX[p]])
        if (mi >= (35 if half else lo)) and mi < hi: P.append((mi, half, q * p, q * (pay - p), eid, ref, bef, s, t))
    return P
def st(P):
    if len(P) < 8: return f"{len(P)}"
    E = collections.defaultdict(float)
    for x in P: E[x[4]] += x[3]
    e = np.array(list(E.values())); c, g = sum(x[2] for x in P), sum(x[3] for x in P); return f"{len(P):4d} ${c / 109:5.1f} -> {g / 109:+5.1f} ({g / c:+4.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f}"
for p, n in ((.20, 25), (.12, 41)):
    for mode in ("every", "first"):
        P = play(p, n, mode); print(f"\n{p} {mode}: end game {st(P)}")
        print("   by the price before:", " | ".join(f"{a:.2f}-{b:.2f} {st([x for x in P if a <= x[5] < b])}" for a, b in ((.5, .6), (.6, .7), (.7, .8), (.8, .9), (.9, 1.)) ))
        print("   first-half markets:", st([x for x in P if x[1]]), "| whole game:", st([x for x in P if not x[1]]))
        print("   volume so far:", " | ".join(f"{a / 1e3:g}-{b / 1e3:g}k {st([x for x in P if a <= x[6] < b])}" for a, b in ((0, 5e3), (5e3, 2e4), (2e4, 1e5))))
        print("   first / second side:", st([x for x in P if x[7] == 0]), "|", st([x for x in P if x[7] == 1]))
