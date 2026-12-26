"""Bids D cents under the best bid in games without the NBA: every fill with what a bot knows at that moment (volume so far, sort of market, minutes played). Speeds: at once / same second. $10 a bid, both sides, held to the end or valued at the price 5 minutes later. python relall.py -> relall.pkl"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]; DS = (.03, .04, .05, .06, .08, .10, .12, .15, .20, .25, .30, .40); S = 10.
def job(w):
    I = {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if sp in R.OUT or sp == "nba": continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, sp, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[8], m[5] or 0)
    out = []
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, sp, pay, eid, closed, typ, vol = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}; cum = np.cumsum(a[:, 4]) - a[:, 4]; T = a[:, 0]
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(T[h] >= st) & (T[h] < st + 14 * 3600)]
                if not len(h): continue
                t = T[h]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]
                for W in (None, 0):
                    ref = first
                    if W is not None:
                        ref = first.copy(); j = 0
                        for i in range(len(h)):
                            while t[j] < t[i] - W: j += 1
                            if j < i: ref[i] = first[j:i + 1].max()
                    for D in DS:
                        p = np.floor((ref - D) * 100 + 1e-6) / 100
                        for i in np.flatnonzero((p >= .02) & (ref <= .985) & (low <= p - .01 + 1e-9)):
                            P = L.get(int(h[i]))
                            if first[i] <= p[i] - .01 + 1e-9: got = q[i]
                            elif P is not None: x = P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float); got = float(P[x <= p[i] - .01 + 1e-6, 1].sum())
                            else: got = q[i] * .25
                            k = min(max(5, math.floor(S / p[i] + 1e-9)), got)
                            if k < 1: continue
                            j0 = np.searchsorted(T, t[i] + 300); aft = a[j0:j0 + 3]; px = [(x[2] if s == 0 else 1 - x[2]) for x in aft]
                            out.append((0 if W is None else 1, int(round(100 * D)), t[i], k * p[i], k * (pay[s] - p[i]), k * ((np.mean(px) if len(px) else pay[s]) - p[i]), eid, c, s, sp, typ, float(cum[h[i]]), (t[i] - st) / 60, float(ref[i]), float(p[i]), vol))
    return out
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex: Z = list(ex.map(job, WS))
    pickle.dump(Z, open("relall.pkl", "wb")); print([len(z) for z in Z])
