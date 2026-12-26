"""The registered test of RULE_NBA.md. python nba/test.py nba/ev_small.json nba"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, numpy as np
import rule as R
from common import ts
EV, D = sys.argv[1], sys.argv[2]; EVENING = len(sys.argv) > 3
def ends(slug, s): return s == 1 and any(k in slug for k in ("total", "points", "rebounds", "assists", "threes", "steals", "blocks", "double", "first-", "to-score", "anytime"))
LAD = {"cheap": ({.06: 10., .03: 8., .02: 6.}, {.06: .40, .03: .40, .02: .40}, 1e6), "mid": ({.20: 5., .12: 5.}, {.20: .50, .12: .42}, 1e5), "top": ({.60: 3., .50: 2.5, .40: 2., .30: 1.5}, {.60: .80, .50: .70, .40: .60, .30: .50}, 1e5)}
I = {}
for e in json.load(open(EV)):
    for m in e[5]:
        s = R.start(e, m)
        if s and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[1], m[8], e[0])
out = collections.defaultdict(list); n_orders = 0
for f in sorted(glob.glob(f"{D}/orders/*.pkl")):
    for c, (z, lv) in pickle.load(open(f, "rb")).items():
        if c not in I: continue
        st, pay, eid, closed, vol, slug, ty, ev = I[c]; n = len(z); n_orders += n; a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}
        for s in (0, 1):
            h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < st + 14 * 3600)]
            if not len(h): continue
            t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]
            for W, mode in ((None, "once"), (0, "same"), (1, "+1 s")):
                if W is None: ref = first
                else:
                    ref = first.copy(); j = 0
                    for i in range(len(h)):
                        while t[j] < t[i] - W: j += 1
                        if j < i: ref[i] = first[j:i + 1].max()
                for lad, (rungs, line, mv) in LAD.items():
                    if vol >= mv: continue
                    busy = {}
                    for i in np.flatnonzero((low <= max(rungs) - .01 + 1e-9) & (ref >= min(line.values()) - 1e-9) & (ref <= .985)):
                        P = L.get(int(h[i])); x = None if P is None else (P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float)); used = cost = 0.
                        for p in sorted(rungs, reverse=True):
                            if ref[i] < line[p] - 1e-9 or low[i] > p - .01 + 1e-9 or busy.get(p, 0) > t[i]: continue
                            av = q[i] if first[i] <= p - .01 + 1e-9 else float(P[x <= p - .01 + 1e-6, 1].sum()) if P is not None else q[i] * .5
                            k = min(max(5, math.floor(rungs[p] / p + 1e-9)), av - used)
                            if k < 1: continue
                            busy[p] = closed; used += k; cost += k * p
                        if used: out[mode, lad, ends(slug, s)].append((float(t[i]), cost, used * pay[s] - cost, eid, slug, s, ty, float(ref[i])))
def show(P):
    if len(P) < 5: return f"{len(P)} purchases"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[int((x[0] - 43200) // 86400) if EVENING else x[3]] += x[2]; W[int((x[0] - 1767571200) // 604800)] += x[2]
    e = np.array(list(E.values())); top = sum(sorted((x[2] for x in P), reverse=True)[:5]); return f"{len(P):4d} purchases ${c:5.0f} {g:+6.0f} {g / c:+5.0%} t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f}, no best five {g - top:+5.0f}, won {np.mean([x[2] > 0 for x in P]):.0%}, {'evenings' if EVENING else 'weeks'} {sum(v > 0 for v in (E if EVENING else W).values())}/{len(E if EVENING else W)}, worst {min((E if EVENING else W).values()):+.0f}"
print(len(I), "markets,", n_orders, "orders,", len({x[2] for x in I.values()}), "games")
print("THE TEST:", show(sum((out["same", l, e] for l in ("cheap", "mid") for e in ((False, True) if EVENING else (False,))), [])))
if EVENING:
    for lad in LAD: print(f"  {lad:6s}", "\n         ".join(f"{m:5s} {show(out[m, lad, False] + out[m, lad, True])}" for m in ("once", "same", "+1 s")))
    P = out["same", "cheap", False] + out["same", "cheap", True] + out["same", "mid", False] + out["same", "mid", True]
    for ty in sorted({str(x[6]) for x in P}): print(f"  {ty:24s}", show([x for x in P if str(x[6]) == ty]))
for side, name in ((False, "open sides"), (True, "sides one basket ends")):
    print("\n" + name)
    for lad in LAD: print(f"  {lad:6s}", "\n         ".join(f"{m:5s} {show(out[m, lad, side])}" for m in ("once", "same", "+1 s")))
json.dump({"|".join(map(str, k)): v for k, v in out.items()}, open(f"{D}/out.json", "w"))
