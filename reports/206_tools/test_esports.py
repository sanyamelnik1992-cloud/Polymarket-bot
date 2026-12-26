"""The registered test of RULE_ESPORTS.md. python esp/test.py esp/ev_small.json esp"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, numpy as np
import rule as R
from common import ts
EV, D = sys.argv[1], sys.argv[2]; T0 = ts("2026-08-03T00:00:00Z")
LINE = {.20: .50, .12: .42, .60: .80, .50: .70, .40: .60, .30: .50, .06: .40, .03: .40, .02: .40}
LAD = {"middle live": {.20: 5., .12: 5.}, "middle x2": {.20: 10., .12: 10.}, "top live": {.60: 3., .50: 2.5, .40: 2., .30: 1.5}, "top x2": {.60: 6., .50: 5., .40: 4., .30: 3.}, "top x4": {.60: 12., .50: 10., .40: 8., .30: 6.}, "cheap live": {.06: 10., .03: 8., .02: 6.}}
CAP = {"cheap live": 1e6}
I = {}
for e in json.load(open(EV)):
    for m in e[5]:
        s = R.start(e, m)
        if s and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[1])
out = collections.defaultdict(list); n_orders = 0
for f in sorted(glob.glob(f"{D}/orders/*.pkl")):
    for c, (z, lv) in pickle.load(open(f, "rb")).items():
        if c not in I: continue
        st, pay, eid, closed, vol, slug = I[c]; n = len(z); n_orders += n; a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}; tot = a[:, 4].sum(); cum = (np.cumsum(a[:, 4]) - a[:, 4]) * (max(1., vol / tot) if tot else 1.)
        for s in (0, 1):
            h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < st + 14 * 3600)]
            if not len(h): continue
            t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]; bef = cum[h]; ref = first.copy(); j = 0
            for i in range(len(h)):
                while t[j] < t[i]: j += 1
                if j < i: ref[i] = first[j:i + 1].max()
            for lad, rungs in LAD.items():
                busy = {}
                for i in np.flatnonzero((low <= max(rungs) - .01 + 1e-9) & (ref >= .40 - 1e-9) & (ref <= .985) & (bef < CAP.get(lad, 1e5))):
                    P = L.get(int(h[i])); x = None if P is None else (P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float)); used = cost = 0.
                    for p in sorted(rungs, reverse=True):
                        if ref[i] < LINE[p] - 1e-9 or low[i] > p - .01 + 1e-9 or busy.get(p, 0) > t[i]: continue
                        av = q[i] if first[i] <= p - .01 + 1e-9 else float(P[x <= p - .01 + 1e-6, 1].sum()) if P is not None else q[i] * .5
                        k = min(max(5, math.floor(rungs[p] / p + 1e-9)), av - used)
                        if k < 1: continue
                        busy[p] = closed; used += k; cost += k * p
                    if used: out[lad].append((float(t[i]), cost, used * pay[s] - cost, eid, slug))
def show(P):
    if len(P) < 5: return f"{len(P)}"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; W[int((x[0] - T0) // 604800)] += x[2]
    e = np.array(list(E.values())); top = sum(sorted((x[2] for x in P), reverse=True)[:5]); return f"{len(P):4d} purchases ${c:5.0f} {g:+6.0f} ({g / c:+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f}, no best five {g - top:+5.0f}, weeks {[round(W[k]) for k in sorted(W)]}"
print(len(I), "markets,", n_orders, "orders,", len({x[2] for x in I.values()}), "series")
for lad in LAD: print(f"  {lad:12s}", show(out[lad]))
for a, b in (("middle live", "middle x2"), ("top live", "top x2"), ("top x2", "top x4")):
    c = sum(x[1] for x in out[b]) - sum(x[1] for x in out[a]); g = sum(x[2] for x in out[b]) - sum(x[2] for x in out[a]); print(f"  the added dollars {a} -> {b}: ${c:.0f} {g:+.0f} ({g / max(c, 1):+.0%})")
print("  middle x2 + top x2:", show(out["middle x2"] + out["top x2"]))
