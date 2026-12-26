"""Do the middle and the cheap ladder lose in the end game of soccer too? Return by minutes since the listed start, every order and first orders. python mid_min.py"""
import collections, glob, math, pickle, numpy as np
from joint import PR
from joint_an import IX
Z = sorted((x for f in sorted(glob.glob("joint/w*.pkl")) for x in pickle.load(open(f, "rb"))), key=lambda x: x[0])
def play(p, n, gap, cap, mode):
    busy, P = {}, []
    for t, c, s, g, mi, half, ref, first, closed, bef, pay, eid, G in Z:
        if g != "soccer+rest" or bef >= cap or (first if mode == "first" else ref) < max(p + gap, .40) - 1e-9 or G[IX[p]] < 1 or busy.get((c, s), 0) > t: continue
        busy[c, s] = closed; q = min(n, G[IX[p]]); P.append((mi, half, q * p, q * (pay - p), eid))
    return P
B = [(0, 30), (30, 60), (60, 75), (75, 90), (90, 100), (100, 105), (105, 110), (110, 115), (115, 120), (120, 130), (130, 400)]
print("minutes      " + "".join(f"{a:>5d}-{b:<6d}" for a, b in B))
for p, n, gap, cap in ((.20, 25, .30, 1e5), (.15, 33, .30, 1e5), (.12, 41, .30, 1e5), (.10, 50, .30, 1e5), (.06, 166, .34, 1e6), (.03, 266, .37, 1e6), (.02, 300, .38, 1e6)):
    for mode in ("every", "first"):
        P = play(p, n, gap, cap, mode); r = []
        for a, b in B:
            X = [x for x in P if a <= x[0] < b]; c, g = sum(x[2] for x in X), sum(x[3] for x in X)
            r.append(f"{g / c:+5.0%} {g / 109:+5.1f}" if len(X) > 7 else f"{'-':>11s}")
        print(f"{p:.2f} {mode}  " + " ".join(r))
