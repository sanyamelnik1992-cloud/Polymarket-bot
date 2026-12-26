"""Purchases of the three ladders in soccer by the seconds since a jump (>= 8 c) in another market of the same match. python alarm_hist.py JUMP.pkl DAYS [sport-filter]"""
import sys, collections, math, pickle, numpy as np
from top2 import grp
Z = pickle.load(open(sys.argv[1], "rb")); days = float(sys.argv[2]); SP = sys.argv[3] if len(sys.argv) > 3 else "soccer+rest"
LAD = {"cheap": ({.06: 10., .03: 8., .02: 6.}, 1e6), "mid": ({.20: 5., .12: 5.}, 1e5), "top": ({.60: 3., .50: 2.5, .40: 2., .30: 1.5}, 1e5)}
OUT = ("ufc", "boxing", "zuffa", "mlb", "mma")
Z = [x for x in Z if grp(x[6]) == SP and x[6] not in OUT]
print(len(Z), "rows", collections.Counter(x[0] for x in Z))
for lad, (RU, cap) in LAD.items():
    for mode in ("once", "same"):
        X = sorted((x for x in Z if x[0] == mode and x[1] in RU and x[11] < cap), key=lambda x: x[2]); busy = {}; P = []
        for x in X:
            k = (x[7], x[8], x[1])
            if busy.get(k, 0) > x[2]: continue
            n = min(max(5, math.floor(RU[x[1]] / x[1] + 1e-9)), x[3])
            if n < 1: continue
            busy[k] = x[10]; since, same = x[13], x[14]; P.append(("same second" if same == 0 else "1-3 s" if since <= 3 else "4-10 s" if since <= 10 else "11-30 s" if since <= 30 else "31-120 s" if since <= 120 else "calm", n * x[1], n * (x[4] - x[1]), x[5]))
        def show(nm, z):
            if not z: return
            E = collections.defaultdict(float)
            for r in z: E[r[3]] += r[2]
            e = np.array(list(E.values())); c = sum(r[1] for r in z); print(f"     {nm:12s} {len(z):5d} ${c / days:7.2f} -> {sum(r[2] for r in z) / days:+7.2f} a day ({sum(r[2] for r in z) / c:+5.0%}, t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}, won {np.mean([r[2] > 0 for r in z]):3.0%})")
        print(f"{lad} {'first orders' if mode == 'once' else 'every order '}"); show("all", P)
        for nm in ("same second", "1-3 s", "4-10 s", "11-30 s", "31-120 s", "calm"): show(nm, [r for r in P if r[0] == nm])
