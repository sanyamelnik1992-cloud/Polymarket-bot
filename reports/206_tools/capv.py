"""cap.py for ALL sports and all sizes of market, with the volume traded BEFORE the order (what a live bot knows), not only the final one. python capv.py -> capv.pkl"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
# (price, the least best bid of the side): the live ladders of 26 Dec
DS = [(.02, .40), (.03, .40), (.06, .40), (.12, .42), (.20, .50), (.30, .50), (.40, .60), (.50, .70), (.60, .80)]
def job(w):
    I = {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if sp not in ("ufc", "boxing", "zuffa", "mlb", "nba") and sp in R.OUT: continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, sp, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0)
    out = []
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, sp, pay, eid, closed, vol = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}; cum = np.cumsum(a[:, 4]) - a[:, 4]; tot = float(a[:, 4].sum())
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < st + 14 * 3600)]
                if not len(h): continue
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]; bef = cum[h]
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
                            if got >= 1: out.append((name, p, float(t[i]), float(got), pay[s], eid, sp, c, s, float(ref[i]), closed, float(vol), float(bef[i]) * (max(1., vol / tot) if tot else 1.), tot))
    return out
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: Z = list(ex.map(job, WS))
    pickle.dump([x for z in Z for x in z], open("capv.pkl", "wb")); print(sum(map(len, Z)))
