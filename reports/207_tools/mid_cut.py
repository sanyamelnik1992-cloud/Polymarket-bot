"""The middle ladder inside its own limits ($40 at once, stop -$15): would it be better off without soccer's end game? python mid_cut.py"""
import collections, glob, pickle, numpy as np
from joint_an import IX, life, st
Z = sorted((x for f in sorted(glob.glob("joint/w*.pkl")) for x in pickle.load(open(f, "rb"))), key=lambda x: x[0])
def play(R, mode, cut):
    """R = {price: shares}; cut(p, g, minute, half) -> no bid"""
    busy, P = {}, []
    for t, c, s, g, mi, half, ref, first, closed, bef, pay, eid, G in Z:
        if bef >= 1e5: continue
        r = first if mode == "first" else ref; used = co = ga = 0.
        for p in sorted(R, reverse=True):
            if G[IX[p]] - used < 1 or r < max(p + .30, .40) - 1e-9 or cut(p, g, mi, half) or busy.get((c, s, p), 0) > t: continue
            q = min(R[p], G[IX[p]] - used); used += q; busy[c, s, p] = closed; co += q * p; ga += q * (pay - p)
        if used: P.append((t, co, ga, eid, closed, g))
    return P
end = lambda g, mi, half: g == "soccer+rest" and mi >= (35 if half else 90)
V = {"now 20 + 12": ({.20: 25, .12: 41}, lambda p, g, mi, h: False), "no 20 c in the end game": ({.20: 25, .12: 41}, lambda p, g, mi, h: p > .15 and end(g, mi, h)), "nothing in the end game": ({.20: 25, .12: 41}, lambda p, g, mi, h: end(g, mi, h)),
     "12 c only": ({.12: 41}, lambda p, g, mi, h: False), "20 + 12, $10 each before, none after": ({.20: 50, .12: 83}, lambda p, g, mi, h: end(g, mi, h))}
for mode in ("every", "first"):
    print("==", mode)
    for nm, (R, cut) in V.items():
        P = play(R, mode, cut); print(f"{nm:40s} {st(P, 109)} | {life(P, 40., 15., 109)}, 60 % x0.7 {life(P, 40., 15., 109, .6, .7)}, 30 % x0.5 {life(P, 40., 15., 109, .3, .5)}")
