"""Which soccer markets deserve the places of the upper ladder: income by kind of market and by volume so far against the bids they hold (places x hours). python places.py
A place = one rung on one side whose last price allows it; sampled every ten minutes of every game before the cut."""
import sys; sys.path[:0] = [".", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, numpy as np
from concurrent.futures import ProcessPoolExecutor
import rule as R
from common import ts
from top2 import grp
RU = (.60, .50, .40, .30); H1 = ("first_half", "halftime"); VB = (0, 100, 300, 1000, 3000, 10000, 30000, 1e5)
def job(w):
    I = {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if grp(sp) != "soccer+rest" or sp in ("ufc", "boxing", "zuffa", "mlb", "mma"): continue
        for m in e[5]:
            s = R.start(e, m)
            if s and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[8] or "?")
    pl, buys, seen = [], [], set()
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, pay, eid, closed, vol, ty = I[c]; seen.add(c); n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k_)]): v for k_, v in lv.items()}
            cum = np.concatenate([[0], np.cumsum(a[:, 4])]); tot = float(a[:, 4].sum()); f_ = max(1., vol / tot) if tot else 1.; half = any(x in ty for x in H1); end = st + 60 * (35 if half else 90)
            for t in np.arange(st, end, 600):
                i = int(np.searchsorted(a[:, 0], t, "right"))
                if not i: continue
                p0 = float(a[i - 1, 3]); v = float(cum[i]) * f_
                if v >= 1e5: continue
                for s, p in ((0, p0), (1, 1 - p0)):
                    k = sum(p >= x + .20 - 1e-9 for x in RU) if p < .985 else 0
                    if k: pl.append((ty, v, k, float(t), c, s))
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < end)]
                if not len(h): continue
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]; ref = first.copy(); j = 0
                for i in range(len(h)):
                    while t[j] < t[i]: j += 1
                    if j < i: ref[i] = first[j:i + 1].max()
                busy = {}
                for i in np.flatnonzero((ref >= .50 - 1e-9) & (ref <= .985) & (low <= ref - .21 + 1e-9)):
                    v = float(cum[h[i]]) * f_
                    if v >= 1e5: continue
                    P = L.get(int(h[i])); x = None if P is None else (P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float)); used = 0.
                    for p in RU:
                        if ref[i] < p + .20 - 1e-9 or low[i] > p - .01 + 1e-9 or busy.get(p, 0) > t[i]: continue
                        got = float(q[i]) if first[i] <= p - .01 + 1e-9 else float(P[x <= p - .01 + 1e-6, 1].sum()) if x is not None else float(q[i]) * .5
                        k = min(5., got - used)
                        if k < 1: continue
                        used += k; busy[p] = closed; buys.append((ty, v, p, k * p, k * (pay[s] - p), float(t[i]), eid, c, s, first[i] >= p + .20 - 1e-9))
    kinds = collections.Counter(v[5] for v in I.values()); return pl, buys, kinds, collections.Counter(I[c][5] for c in seen)
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex: RR = list(ex.map(job, [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]))
    PL, B = [x for r in RR for x in r[0]], [x for r in RR for x in r[1]]; pickle.dump((PL, B), open("places.pkl", "wb")); K = sum((r[2] for r in RR), collections.Counter())
    tp, ti, tf = sum(x[2] for x in PL), sum(x[4] for x in B), sum(x[4] for x in B if x[9]); print(f"{len(B)} purchases {ti:+.0f} every, {tf:+.0f} first; place-samples {tp}")
    def row(nm, a, b):
        p = sum(x[2] for x in a); c, g, g1 = sum(x[3] for x in b), sum(x[4] for x in b), sum(x[4] for x in b if x[9])
        print(f"{nm:34s} places {p / tp:5.1%} | {len(b):5d} buys, income every {g / ti:5.1%} ({g / c if c else 0:+4.0%}), first {g1 / tf:5.1%} | income per place against the mean {g / ti / (p / tp) if p else 0:4.1f}")
    for ty, _ in collections.Counter({k: sum(x[2] for x in PL if x[0] == k) for k in K}).most_common(14): row(f"{ty[:32]}", [x for x in PL if x[0] == ty], [x for x in B if x[0] == ty])
    for lo, hi in zip(VB, VB[1:]): row(f"traded so far {lo:g} - {hi:g}", [x for x in PL if lo <= x[1] < hi], [x for x in B if lo <= x[1] < hi])
