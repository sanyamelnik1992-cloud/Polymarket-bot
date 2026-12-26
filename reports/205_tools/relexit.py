"""Bids D cents under the best bid (games without the NBA), four ways out: held to the end; sold when the price is back by F of the fall, else at the market after T minutes. $10 a bid. python relexit.py"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]; DS = (.08, .10, .12, .15, .20, .30); S = 10.; WAYS = [(F, T) for F in (.5, .75, 1.) for T in (5, 15, 60)]
def job(w):
    I = {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if sp in R.OUT or sp == "nba": continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, sp, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[6])
    out = []
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I or not lv: continue
            st, sp, pay, eid, closed, rate = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}; T = a[:, 0]
            for s in (0, 1):
                down = (a[:, 1] < .5) == (s == 0); px = a[:, 2] if s == 0 else np.round(1 - a[:, 2], 5); wx = a[:, 3] if s == 0 else np.round(1 - a[:, 3], 5)
                h = np.flatnonzero(down); h = h[(T[h] >= st) & (T[h] < st + 14 * 3600)]
                if not len(h): continue
                t = T[h]; first = px[h]; low = wx[h]; q = a[h, 4]
                for W in (None, 0):
                    ref = first
                    if W is not None:
                        ref = first.copy(); j = 0
                        for i in range(len(h)):
                            while t[j] < t[i] - W: j += 1
                            if j < i: ref[i] = first[j:i + 1].max()
                    for D in DS:
                        p = np.floor((ref - D) * 100 + 1e-6) / 100
                        for i in np.flatnonzero((p >= .05) & (ref <= .985) & (low <= p - .01 + 1e-9)):
                            P = L.get(int(h[i]))
                            if first[i] <= p[i] - .01 + 1e-9: got = q[i]
                            elif P is not None: x = P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float); got = float(P[x <= p[i] - .01 + 1e-6, 1].sum())
                            else: continue
                            k = min(max(5, math.floor(S / p[i] + 1e-9)), got)
                            if k < 1: continue
                            j0 = np.searchsorted(T, t[i] + 3, "right"); r = []
                            up = ~down[j0:]; hi = np.where(up, wx[j0:], px[j0:]); tt = T[j0:]; bid = np.where(down[j0:], px[j0:], np.nan)
                            for F, m in WAYS:
                                tgt = min(.99, math.floor((p[i] + F * (ref[i] - p[i])) * 100 + .5) / 100); e = np.searchsorted(tt, t[i] + 60 * m); g = np.flatnonzero(hi[:e] >= tgt - 1e-9)
                                if len(g): r.append((tt[g[0]] - t[i], tgt - p[i])); continue
                                b = bid[e:]; b = b[np.isfinite(b)]                                                  # sold to the next bid that somebody met after that; none any more: the result
                                if len(b): fee = rate * b[0] * (1 - b[0]) if rate else 0.; r.append((60. * m, b[0] - fee - p[i]))
                                else: r.append((min(closed - t[i], 6e4), pay[s] - p[i]))
                            out.append((0 if W is None else 1, int(round(100 * D)), t[i], k, float(p[i]), float(ref[i]), pay[s] - p[i], eid, closed - t[i], r, sp))
    return out
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex: Z = [x for z in ex.map(job, WS) for x in z]
    pickle.dump(Z, open("relexit.pkl", "wb")); DAYS = 109
    def line(v, g):
        c = sum(x[3] * x[4] for x in v); E = collections.defaultdict(float)
        for x, y in zip(v, g): E[x[7]] += y
        e = np.array(list(E.values())); return f"{sum(g) / DAYS:+6.0f} {sum(g) / c:+6.1%} t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f} plus {np.mean([y > 0 for y in g]):3.0%}"
    for sp, nm in ((0, "at once"), (1, "same second")):
        for D in DS:
            v = [x for x in Z if x[0] == sp and x[1] == round(100 * D)]; print(f"\n{nm}, {100 * D:.0f} c under: {len(v) / DAYS:.0f} a day, ${sum(x[3] * x[4] for x in v) / DAYS:.0f}; held to the end {line(v, [x[3] * x[6] for x in v])}")
            for i, (F, m) in enumerate(WAYS): print(f"    back by {F:.0%}, at most {m:2d} min: {line(v, [x[3] * x[9][i][1] for x in v])}, median {np.median([x[9][i][0] for x in v]) / 60:.1f} min, dollars at work {sum(x[3] * x[4] * min(x[9][i][0], 9e4) for x in v) / DAYS / 86400:.0f}")
