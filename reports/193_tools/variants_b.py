"""Ladders with a line of their own for every bid, pulled at once or a second late; fortnights with $60 at once and the end at -$30. python variants_b.py"""
import collections, math, random, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import DAY, t_by
V = {"proposal 6:10 3:8 2:6 from 40": ((.06, 10, .4), (.03, 8, .4), (.02, 6, .4)),
     "12:4 6:10 3:6 2:4 from 40": ((.12, 4, .4), (.06, 10, .4), (.03, 6, .4), (.02, 4, .4)),
     "12:6 6:8 3:6 2:4 from 40": ((.12, 6, .4), (.06, 8, .4), (.03, 6, .4), (.02, 4, .4)),
     "9:8 6:6 3:6 2:4 from 40": ((.09, 8, .4), (.06, 6, .4), (.03, 6, .4), (.02, 4, .4)),
     "4:10 3:8 2:6 from 40": ((.04, 10, .4), (.03, 8, .4), (.02, 6, .4)),
     "12:6 from 60, 6:8 from 40, 3:6 2:4 from 22": ((.12, 6, .6), (.06, 8, .4), (.03, 6, .23), (.02, 4, .22)),
     "6:10 from 40, 3:8 2:6 from 22": ((.06, 10, .4), (.03, 8, .23), (.02, 6, .22)),
     "12:10 from 60, 6:10 3:8 2:6 from 40 ($34)": ((.12, 10, .6), (.06, 10, .4), (.03, 8, .4), (.02, 6, .4)),
     "12:10 6:10 3:8 2:6 from 40 ($34)": ((.12, 10, .4), (.06, 10, .4), (.03, 8, .4), (.02, 6, .4)),
     "from 60 only: 12:8 6:8 3:5 2:3": ((.12, 8, .6), (.06, 8, .6), (.03, 5, .6), (.02, 3, .6)),
     "live now 12:4 6:10 3:10 from +20": ((.12, 4, .32), (.06, 10, .26), (.03, 10, .23))}
def run(X, L, mode, nba=0., hi=.985, hold=72.):
    pos, P = {}, []
    for x, sp, slug in X:
        eid, cid, s, t, top, ref, lv, D, late, lastbid, pay, closed, last, rate, fam, _, tick = x; r = round(top if mode is None else ref[mode], 4)
        if r > hi or pos.get((cid, s), 0) > t or sp == "nba" and not nba: continue
        parts, used = [], 0.
        for p, S, line in L:
            if r < line - 1e-9: continue
            q = min(max(5, math.floor(S / p + 1e-9)), sum(n for y, n in lv if y <= p - tick + 1e-6) - used)
            if q >= 1: parts.append((q, p)); used += q
        if not parts: continue
        cost = sum(q * p for q, p in parts); left, stop, end = used, min(t + hold * 3600, closed or 9e18), t
        for z, n in D.get(r, ()):
            if z > stop + 3 or left <= 1e-9: break
            left -= min(left, n); end = z
        if left > 1e-9: end = stop
        v = pay if closed and closed <= t + hold * 3600 and pay is not None else late - rate * late * (1 - late) if late is not None else pay if pay is not None else lastbid
        pos[cid, s] = end; P.append((t, cost, (used - left) * r + left * v - cost, eid, sp))
    return P
def job(w): X = R.load("games", f"g_{w}", w); return {(n, m): run(X, L, {"at once": None, "same second": 0}[m]) for n, L in V.items() for m in ("at once", "same second")}
if __name__ == "__main__":
    for name, ws, days in (("twelve weeks", [f"w{k}" for k in range(41, 53)], 81), ("September", ["w36", "w37", "w38", "w39"], 28)):
        with ProcessPoolExecutor(4) as ex: Z = list(ex.map(job, ws))
        for m in ("at once", "same second"):
            print(f"\n{name}, {m}")
            for n in V:
                A = sorted((a for z in Z for a in z[n, m]), key=lambda a: a[0]); c, g = sum(a[1] for a in A), [a[2] for a in A]
                F = [R.fortnights(A, sh, k, 6) for sh, k in ((.3, .5), (.3, 1 / 3), (.6, 1 / 3))]
                print(f"{n:46s}{len(A) / days:5.1f} a day ${c / days:6.1f} {sum(g) / days:+6.0f} {sum(g) / c:+5.0%} t {t_by(g, [a[3] for a in A]):4.1f}, in plus {np.mean([v > 0 for v in g]):3.0%}, weeks {sum(sum(a[2] for a in z[n, m]) > 0 for z in Z)}/{len(Z)} | 14 days: " + " | ".join(f"{x:+5.0f} ended {y:4.0%}" for x, y in F))
