"""The same limits for bids that follow the price when the way out is a sale: back at the old price, or at the market after 5 minutes (relexit.pkl). One bid a side; python relladder3.py"""
import sys; sys.argv = ["x"]
src = open("relladder.py").read(); exec(src[:src.index("L = {")])
Z = pickle.load(open("relexit.pkl", "rb")); W5 = 6   # ways: F x T = (.5, .75, 1) x (5, 15, 60): number 6 = back by 100 %, at most 5 minutes
from common import t_by
def pick(sp, Ds, way):
    v = sorted((x for x in Z if x[0] == sp and x[1] in Ds), key=lambda x: x[2]); P = []
    for x in v:
        dt, g = (min(x[8], 9e4), x[6]) if way is None else x[9][way]
        P.append((x[2], x[3] * x[4], x[3] * g, x[7], x[2] + dt))
    return P
for nm, Ds in (("15 c under", {15}), ("20 c under", {20}), ("30 c under", {30}), ("20 and 30 c under", {20, 30})):
    for sp, s_ in ((0, "at once"), (1, "same second")):
        for way, w_ in ((None, "held"), (6, "sold in 5 min"), (7, "sold in 15 min")):
            P = pick(sp, Ds, way); c, g = sum(p[1] for p in P), [p[2] for p in P]; r = [capped(P, .3, h, n=200) for h in (1., .5)]
            print(f"{nm:18s} {s_:12s} {w_:15s} {len(P) / DAYS:5.0f} a day ${c / DAYS:5.0f} -> {sum(g) / DAYS:+5.0f} {sum(g) / c:+5.0%} t {t_by(g, [p[3] for p in P]):5.1f} worst {min(g):+4.0f} | 30 % caught: all of a gain: ended {r[0][0]:4.0%} {r[0][1]:+5.1f} a day | half: {r[1][0]:4.0%} {r[1][1]:+5.1f}", flush=True)
