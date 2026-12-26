"""How far may a cheap bid stay when the price of its side sinks? A bid is placed when the side is sold at >= 40 c and stays until it is sold under L. The purchases by the price just before (ref), for a bid that has been armed.
Prices of the side = the first price of every order that sells it (its best bid then) and what buyers paid minus 2 c. python slack.py -> slack.pkl"""
import os, sys; sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", d) for d in ("193_tools", "191_tools")]
import collections, glob, json, math, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
OUT = {"ufc", "mma", "boxing", "mlb", "nba"}
def job(a_, lo=.40, PR=(.02, .03, .06)):
    ev, files = a_; I = {}
    for e in json.load(open(ev)):
        sp = e[0].split("-")[0]
        if sp in OUT: continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and (m[5] or 0) < 1e6 and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, sp, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[8])
    out = []
    for f in files:
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, sp, pay, eid, closed, ty = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}
            for s in (0, 1):
                sell = (a[:, 1] < .5) == (s == 0); pr = np.where(sell, a[:, 2] if s == 0 else 1 - a[:, 2], (a[:, 2] if s == 0 else 1 - a[:, 2]) - .02)
                low = a[:, 3] if s == 0 else np.round(1 - a[:, 3], 5)
                armed, m_, t_m = False, 1., -1.                 # m_ = the lowest price since the side was at 40 c; prices of the running second count only from the next second on
                pend, cur = [], -1.
                w = np.flatnonzero((a[:, 0] >= st - 3600) & (a[:, 0] < st + 14 * 3600))
                for i in w:
                    t = a[i, 0]
                    if t > cur:
                        for x in pend:
                            if x >= lo: armed, m_ = True, 1.
                            elif armed: m_ = min(m_, x)
                        pend, cur = [], t
                    if sell[i] and armed and t >= st:
                        first = pr[i]; before = max([first] + [x for x in pend]) if pend else first
                        for p in PR:
                            if low[i] > p - .01 + 1e-9: continue
                            P = L.get(int(i))
                            if first <= p - .01 + 1e-9: got = a[i, 4]
                            elif P is not None: x = P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float); got = float(P[x <= p - .01 + 1e-6, 1].sum())
                            else: got = a[i, 4] * .5
                            if got >= 1: out.append((p, float(t), float(got), pay[s], eid, sp, c, s, float(before), float(min(m_, before)), "S" if not pend or before <= first + 1e-9 else "W", closed, ty))
                    pend.append(pr[i])
    return out
if __name__ == "__main__":
    A = [(f"games/{w}.json", sorted(glob.glob(f"games/{w}/orders/*.pkl"))[k::2]) for w in WS for k in (0, 1)]
    with ProcessPoolExecutor(4) as ex: Z = [x for z in ex.map(job, A) for x in z]
    pickle.dump(Z, open("slack.pkl", "wb")); print(len(Z))
