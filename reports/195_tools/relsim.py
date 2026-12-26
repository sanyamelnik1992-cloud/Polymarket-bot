"""Bids during games D cents under the best bid (they follow it), gone at once when the price falls: only an order that itself starts at the best price and runs a tick or more past our price fills us.
One bid of $S a side and depth; sold again as soon as buyers pay the old best bid times BACK, else held to the end (72 h at most). All public orders, the exchange's order inside a second. python relsim.py w41 ..."""
import bisect, collections, glob, json, math, pickle, sys
sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
DS = (.05, .08, .10, .12, .15, .20, .25, .30, .40, .50); S = 10.
def job(w):
    I = {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if sp in R.OUT: continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and (m[5] or 0) < 1e6:
                I[m[0]] = (s, sp, [float(x) for x in m[4]] if sorted(map(str, m[4])) == ["0", "1"] else None, m[5] or 0, m[8], e[1], ts(m[3]) or 9e18, m[6])
    out = []
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I or not lv: continue
            st, sp, pay, vol, typ, eid, closed, rate = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; idx = {n - 1 - int(k): v for k, v in lv.items()}
            back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[k]): v for k, v in idx.items()}
            down = a[:, 1] < .5; t = a[:, 0]
            for i in sorted(L):
                rel = t[i] - st
                if not 0 <= rel < 14 * 3600: continue
                s = 0 if down[i] else 1; fl = (lambda p: p) if s == 0 else (lambda p: 1 - p)
                first = round(fl(a[i, 2]), 4)
                if not .15 <= first <= .985: continue
                P = [(round(float(fl(float(p))), 4), float(q)) for p, q in L[i]]; deep = first - min(p for p, _ in P)
                if deep < .06 - 1e-9: continue
                # what came after: buyers of our side at or over a price (orders that lift offers of side s = orders "up" for side s, and sells at bids that high)
                later = slice(i + 1, n); same = (down[later] == (s == 0)); tt = t[later]; hi = np.where(same, fl(a[later, 2]), fl(a[later, 3]) if s == 0 else 1 - a[later, 3]); q = a[later, 4]; k0 = np.searchsorted(tt, t[i] + 3, "right")
                r = {"eid": eid, "cid": c, "s": s, "t": t[i], "first": first, "sp": sp, "vol": vol, "typ": typ, "pay": None if pay is None else pay[s], "closed": closed, "rate": rate, "deep": deep, "lv": [(p, y) for p, y in P], "last": float(hi[-1]) if len(hi) else min(p for p, _ in P)}
                B = {}
                for b in (.8, .9, 1.0):
                    j = np.flatnonzero(hi[k0:] >= first * b - 1e-9)[:60] + k0; B[b] = [(float(tt[x]), float(q[x])) for x in j]
                r["back"] = B; out.append(r)
    return out
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex:
        for w, z in zip(sys.argv[1:], ex.map(job, sys.argv[1:])): pickle.dump(z, open(f"rel_{w}.pkl", "wb")); print(w, len(z), flush=True)
