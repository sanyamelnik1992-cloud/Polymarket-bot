"""Bids at every price of the ladders BEFORE the games (from 48 h to 1 minute before the start): one order (S) and every order of the same second, held to the result and sold by an offer (a cent under what the next buyers pay,
from the third second on, not under 30 % of the old price). python pre.py -> pre.pkl"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
DS = [(.03, .23), (.06, .26), (.12, .32), (.20, .40), (.30, .50), (.40, .60), (.50, .70), (.60, .80)]
def job(w, ahead=48 * 3600, stop=60):
    I = {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, sp, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[8])
    out = []
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, sp, pay, eid, closed, vol, ty = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}; cum = np.cumsum(a[:, 4]) - a[:, 4]
            for s in (0, 1):
                sell = (a[:, 1] < .5) == (s == 0); h = np.flatnonzero(sell); h = h[(a[h, 0] >= st - ahead) & (a[h, 0] < st - stop)]
                if not len(h): continue
                b = np.flatnonzero(~sell); bt = a[b, 0]; bp = a[b, 2] if s == 0 else np.round(1 - a[b, 2], 5); bq = a[b, 4]           # those who BUY this side: price of the first share
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]
                for W, name in ((0, "same"), (None, "once")):
                    if W is None: ref = first
                    else:
                        ref = first.copy(); j = 0
                        for i in range(len(h)):
                            while t[j] < t[i] - W: j += 1
                            if j < i: ref[i] = first[j:i + 1].max()
                    for p, lo in DS:
                        for i in np.flatnonzero((ref >= lo - 1e-9) & (ref <= .985) & (low <= p - .01 + 1e-9)):
                            P = L.get(int(h[i]))
                            if first[i] <= p - .01 + 1e-9: got = q[i]
                            elif P is not None: x = P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float); got = float(P[x <= p - .01 + 1e-6, 1].sum())
                            else: got = q[i] * .5
                            if got < 1: continue
                            k0 = np.searchsorted(bt, t[i] + 3, "left"); fut = [(float(bt[k] - t[i]), float(bp[k]), float(bq[k])) for k in range(k0, min(k0 + 12, len(b))) if bp[k] - .01 >= .3 * ref[i]]
                            out.append((name, p, float(t[i]), float(got), pay[s], eid, sp, c, s, float(ref[i]), closed, float(cum[h[i]]), ty, st, fut))
    return out
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: Z = [x for z in ex.map(job, WS) for x in z]
    pickle.dump(Z, open("pre.pkl", "wb")); print(len(Z))
