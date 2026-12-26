"""Does a rung that bought and was sold again earn when it buys a second time on the same side of the same market? First orders only (gsim tables, 16 weeks). python again.py"""
import sys; import os; _R = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path[:0] = [os.path.join(_R, "193_tools"), os.path.join(_R, "191_tools")]
import collections, math, numpy as np
from concurrent.futures import ProcessPoolExecutor
import rule as R
WS = [36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52]
LAD = {"cheap": (((.06, 10.), (.03, 8.), (.02, 6.)), .20, .40, 1e6), "mid": (((.20, 5.), (.12, 5.)), .30, .42, 1e5), "top": (((.60, 3.), (.50, 2.5), (.40, 2.), (.30, 1.5)), .20, .40, 1e5)}
def job(a):
    w, nm = a; X = R.load("games", f"gb_w{w}", f"w{w}"); rungs, gap, lo, vmax = LAD[nm]; out = []; st = {}
    for x, sp, slug in sorted(X, key=lambda y: y[0][3]):
        eid, cid, s, t, top, ref, lv, D, late, lastbid, pay, closed, last, rate, fam, _, tick = x; r = round(ref[1], 4)
        if r > .985 or r < lo - 1e-9 or sp == "nba": continue
        z = st.setdefault((cid, s), {}); used = 0.
        for p, S in rungs:
            if r < p + gap - 1e-9: continue
            n, end = z.get(p, (0, 0.))
            if end > t: continue
            q = min(max(5, math.floor(S / p + 1e-9)), sum(n_ for y, n_ in lv if y <= p - tick + 1e-6) - used)
            if q < 1: continue
            used += q; left, stop, e = q, min(t + 72 * 3600, closed or 9e18), t
            for zz, m in D.get(r, ()):
                if zz > stop + 3 or left <= 1e-9: break
                left -= min(left, m); e = zz
            if left > 1e-9: e = stop
            v = pay if closed and closed <= t + 72 * 3600 and pay is not None else late - rate * late * (1 - late) if late is not None else pay if pay is not None else lastbid
            g = ((q - left) * r + left * v) - q * p; z[p] = (n + 1, e); out.append((n + 1, t, q * p, g, eid, sp, p, left > 1e-9))
    return nm, out
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex: Z = list(ex.map(job, [(w, nm) for nm in LAD for w in WS]))
    for nm in LAD:
        A = [x for n, o in Z if n == nm for x in o]; print(nm)
        for lab, f in (("1st", lambda k: k == 1), ("2nd", lambda k: k == 2), ("3rd", lambda k: k == 3), ("4th and later", lambda k: k > 3)):
            v = [x for x in A if f(x[0])]
            if not v: continue
            E = collections.Counter()
            for x in v: E[x[4]] += x[3]
            e = np.array(list(E.values())); c, g = sum(x[2] for x in v), sum(x[3] for x in v)
            print(f"   {lab:14s} {len(v):5d} rungs ${c / 109:7.2f} -> {g / 109:+7.2f} a day ({g / c:+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):4.1f}, held to the end {np.mean([x[7] for x in v]):.0%}, in plus {np.mean([x[3] > 0 for x in v]):.0%}")
