"""Presence of the UPPER ladder (60 / 50 / 40 / 30 c, 20 c under the best bid, pulled at 18) in soccer before the end game, when orders or places are short. python pres_top.py FROM TO CLONES [markets a clone]"""
import sys, calendar, time, random, numpy as np
from pres import load, spells
from pres3 import volumes, queue
W = ((200, 0.), (500, .0018), (1000, .0043), (2000, .0038), (5000, .0054), (10000, .0089), (20000, .0075), (50000, .0048), (100000, .0041), (1e12, 0.))
def weight(v): return next(w for b, w in W if v < b)
R4 = ((.60, .80), (.50, .70), (.40, .60), (.30, .50)); INC = {.60: 2.4, .50: 5.8, .40: 8.8, .30: 15.9}
a, b = (calendar.timegm(time.strptime("2026-12-26 " + x, "%Y-%m-%d %H:%M")) * 1000 for x in sys.argv[1:3]); clones = [int(x) for x in sys.argv[3].split(",")]; per = int(sys.argv[4]) if len(sys.argv) > 4 else 70
M, Q = load(a, b, ["soccer"]); B, dur = b / 1000, (b - a) / 1000; V = volumes()
cut = {s: M[s][0] + 60 * (35 if "first-half" in s or "halftime" in s else 90) for s in Q}; names = [s for s in sorted(Q) if V.get(s, 0.) < 1e5 and cut[s] > a / 1000 + 300]; print(len(names), "markets of", len(Q))
for gap in (.20, .30):
    S = {}
    for s in names:
        q = Q[s][Q[s][:, 0] < cut[s]]
        for side in (0, 1):
            for p, lo in R4: S[s, side, p] = spells(q, side, p + gap - .02, min(B, cut[s]), lo=p + gap) if len(q) else []
    for v0, v1 in ((0, 1000), (1000, 5000), (5000, 20000), (20000, 1e12)):
        z = [len(v) for (s, k, p), v in S.items() if v0 <= V.get(s, 0) < v1 and v]; print(f"   gap {gap:.2f} volume {v0:g}-{v1:g}: {len(z)} places, {np.mean(z) * 3600 / dur if z else 0:.1f} spells an hour each")
    for c in clones:
        R = random.Random(1); J = []
        for k in range(c):
            off = R.uniform(0, dur) if k else 0.
            for s in (R.sample(names, min(per, len(names))) if c > 1 else names):
                v = V.get(s, 0.) * (R.uniform(.9, 1.1) if c > 1 else 1.); w_ = weight(v)
                for side in (0, 1):
                    for p, _ in R4:
                        for x, y in S[s, side, p]:
                            u, w = x - a / 1000 + off, y - a / 1000 + off
                            if u >= dur: u, w = u - dur, w - dur
                            J.append((u, min(w, dur), v, w_ * INC[p], (k, s, side, p)))
        J.sort(); stand = sum(j[1] - j[0] for j in J) / dur
        print(f"{c:4d} games gap {gap:.2f}: wanted {stand:6.0f} places, {len(J) / dur:5.1f} orders a second |", " | ".join(f"{pl} places: " + " ".join(f"{r} " + "/".join(f"{queue(J, pc, dur, r, places=pl)[0]:.0%}" for pc in (2, 4, 6.7, 15)) for r in ("volume", "value")) for pl in (4000, 8000)), " (2, 4, 6.7, 15 a second)")
