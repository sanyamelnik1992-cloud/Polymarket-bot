"""The two dearer ladders with their purse: pulled 2 or 6 (10) cents under the line; 14-day starts 31 Aug - 24 Dec. python slack_purse.py"""
import sys; sys.path[:0] = [".", "../lad"]
import pickle, math, numpy as np
sys.argv = ["x"]
import test_slack_top as TT
from wx_purse import go
X = sorted(pickle.load(open("slack_top.pkl", "rb")), key=lambda x: x[1]); t0, t1 = X[0][1], X[-1][1]
def rows(Z, b, mode):
    busy, R = {}, []
    for p, t, got, pay, eid, sp, c, s, before, m, k, closed, ty, minute, vol in Z:
        if TT.DS[p] - m > b + 1e-9 or (mode == "S" and k != "S") or busy.get((c, s, p), 0) > t: continue
        q = min(5 if p >= .3 else math.floor(5 / p + 1e-9), got)
        if q >= 1: busy[c, s, p] = closed; R.append((t, p, q * p, q * (pay - p), closed, c, eid))
    return R
for lad, cap, stop in (("top", 25., 15.), ("mid", 40., 15.)):
    Z = [x for f in ("soccer", "esports", "rest") for x in TT.rows(X, lad, f)]; Z.sort(key=lambda x: x[1])
    for mode in ("S", "SW"):
        for b in (.021, .06, .10):
            R = rows(Z, b, mode); out = []
            for catch, half in ((1., False), (.6, True), (.3, True)):
                Y = [go(R, cap, stop, catch, half, s, a, a + 14 * 86400, 4) for a in np.arange(t0, t1 - 14 * 86400, 2 * 86400) for s in range(3 if catch < 1 else 1)]
                g = np.array([y[0] for y in Y]); out.append(f"catch {catch:.0%}{' half gain' if half else ''}: {g.mean():+7.1f} (at the stop {np.mean(g <= -stop + 3):3.0%})")
            print(f"{lad} {mode:2s} pulled {b:.2f} under | " + " | ".join(out), flush=True)
