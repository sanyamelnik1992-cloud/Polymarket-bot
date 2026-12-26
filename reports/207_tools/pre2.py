"""The live rule before the games (15 and 5 c, $10 each, gap 25 c; offered at the OLD BEST BID, sold at the best bid ten minutes before the start) against an offer that follows the next buyers down, and against more prices.
python pre2.py -> pre2.pkl"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
PR = (.03, .05, .06, .08, .10, .12, .15, .20, .25, .30, .40, .50, .60)
PLAYER = {"points", "rebounds", "assists", "threes", "steals", "blocks", "tennis_completed_match"}
def job(a_, ahead=48 * 3600, stop=600):
    ev, files = a_; I = {}
    for e in json.load(open(ev)):
        sp = e[0].split("-")[0]
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] not in PLAYER and sp not in ("ufc", "boxing", "zuffa") and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, sp, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[8])
    out = []
    for f in files:
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, sp, pay, eid, closed, vol, ty = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}; cum = np.cumsum(a[:, 4]) - a[:, 4]
            for s in (0, 1):
                sell = (a[:, 1] < .5) == (s == 0); h = np.flatnonzero(sell); h = h[(a[h, 0] >= st - ahead) & (a[h, 0] < st - stop)]
                if not len(h): continue
                b = np.flatnonzero(~sell); bt = a[b, 0]; bp = a[b, 2] if s == 0 else np.round(1 - a[b, 2], 5); bq = a[b, 4]
                hs = np.flatnonzero(sell); st_, sp_ = a[hs, 0], (a[hs, 2] if s == 0 else np.round(1 - a[hs, 2], 5))                       # the prices at which others sold this side = its best bids
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]
                ref = first.copy(); j = 0
                for i in range(len(h)):
                    while t[j] < t[i]: j += 1
                    if j < i: ref[i] = first[j:i + 1].max()
                for p in PR:
                    for i in np.flatnonzero((ref >= p + .18 - 1e-9) & (ref <= .985) & (low <= p - .01 + 1e-9)):
                        P = L.get(int(h[i]))
                        if first[i] <= p - .01 + 1e-9: got = q[i]
                        elif P is not None: x = P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float); got = float(P[x <= p - .01 + 1e-6, 1].sum())
                        else: got = q[i] * .5
                        if got < 1: continue
                        k0 = np.searchsorted(bt, t[i] + 3, "left"); fut = [(float(bt[k] - t[i]), float(bp[k]), float(bq[k])) for k in range(k0, min(k0 + 25, len(b)))]
                        # the best bid at the cut: the last price at which somebody sold this side before the start - 10 min (after our purchase), else a cent under the last buyer's price
                        w = np.flatnonzero((st_ > t[i] + 3) & (st_ < st - 600)); v = np.flatnonzero((bt > t[i] + 3) & (bt < st - 600)); at_cut = float(sp_[w[-1]]) if len(w) else (float(bp[v[-1]]) - .02 if len(v) else None)
                        out.append((p, float(t[i]), float(got), pay[s], eid, sp, c, s, float(ref[i]), closed, float(cum[h[i]]), ty, st, fut, at_cut, bool(first[i] >= p + .18)))
    return out
if __name__ == "__main__":
    A = [(f"games/{w}.json", sorted(glob.glob(f"games/{w}/orders/*.pkl"))) for w in WS]
    with ProcessPoolExecutor(4) as ex: Z = [x for z in ex.map(job, A) for x in z]
    pickle.dump(Z, open("pre2.pkl", "wb")); print(len(Z))
