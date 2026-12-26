"""Presence of the MIDDLE ladder (20 c under a side from 50 c, 12 c from 42 c; pulled 2 c lower) when orders are short: who is served first? python pres_mid.py FROM TO CLONES FAM [markets a clone] [slack]"""
import sys, calendar, time, random, numpy as np
import pres3
from pres import load, spells
from pres3 import volumes, queue, RULES
W = ((200, 0.), (500, .0108), (1000, .009), (2000, .0195), (5000, .0386), (10000, .034), (20000, .043), (50000, .045), (100000, .066), (1e12, 0.))
def weight(v): return next(w for b, w in W if v < b)
a, b = (calendar.timegm(time.strptime("2026-12-26 " + x, "%Y-%m-%d %H:%M")) * 1000 for x in sys.argv[1:3]); clones = [int(x) for x in sys.argv[3].split(",")]; fam = sys.argv[4].split(","); per = int(sys.argv[5]) if len(sys.argv) > 5 else 50; slacks = [float(x) for x in sys.argv[6].split(",")] if len(sys.argv) > 6 else [.02]
M, Q = load(a, b, fam); B, dur = b / 1000, (b - a) / 1000; V = volumes(); names = [s for s in sorted(Q) if V.get(s, 0.) < 1e5]; print(len(names), "markets with prices under 100 k shares")
for sl in slacks:
    S = {(s, side, p): spells(Q[s], side, lo - sl, B, lo=lo) for s in names for side in (0, 1) for p, lo in ((.20, .50), (.12, .42))}
    for v0, v1 in ((0, 1000), (1000, 5000), (5000, 20000), (20000, 1e12)):
        z = [len(v) for (s, k, p), v in S.items() if v0 <= V.get(s, 0) < v1 and v]; print(f"   slack {sl:.2f} volume {v0:g}-{v1:g}: {len(z)} places, {np.mean(z) * 3600 / dur if z else 0:.1f} spells an hour each")
    for c in clones:
        R = random.Random(1); J = []
        for k in range(c):
            off = R.uniform(0, dur) if k else 0.
            for s in (R.sample(names, min(per, len(names))) if c > 1 else names):
                v = V.get(s, 0.) * (R.uniform(.9, 1.1) if c > 1 else 1.); w_ = weight(v)
                if not w_: continue
                for side in (0, 1):
                    for p in (.20, .12):
                        for x, y in S[s, side, p]:
                            u, w = x - a / 1000 + off, y - a / 1000 + off
                            if u >= dur: u, w = u - dur, w - dur
                            J.append((u, min(w, dur), v, w_, (k, s, side, p)))
        J.sort(); print(f"{c:4d} games slack {sl:.2f} wanted {len(J) / dur:5.1f} orders a second |", " | ".join(f"{r}: " + " ".join(f"{queue(J, pc, dur, r, places=3000)[0]:4.0%}" for pc in (7, 15, 25)) for r in RULES), " (7, 15, 25 a second)")
