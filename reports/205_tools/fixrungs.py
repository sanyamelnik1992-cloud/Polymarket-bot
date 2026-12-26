"""Bids D cents under the best bid during games, pulled at once / within the same second / a second late. Fills by all public orders in the exchange's order. python relslow.py"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]; DS = [(p, g) for p in (.03, .06, .09, .12, .16, .20, .25, .30, .35, .40, .45, .50, .55, .60, .65, .70) for g in (.20, .25, .30)]; MODES = (("at once", None), ("same second", 0), ("+1 s", 1)); S = 10.
def job(w):
    I = {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if sp in R.OUT or sp == "nba": continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and (m[5] or 0) < 1e6 and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, sp, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18)
    out = collections.defaultdict(list)
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, sp, pay, eid, closed = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < st + 14 * 3600)]
                if not len(h): continue
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]
                for name, W in MODES:
                    if W is None: ref = first
                    else:
                        ref = first.copy(); j = 0
                        for i in range(len(h)):
                            while t[j] < t[i] - W: j += 1
                            if j < i: ref[i] = first[j:i + 1].max()
                    for D in DS:
                        p = np.full(len(h), D[0]); until = 0.; line_ = max(D[0] + D[1], .40)
                        for i in np.flatnonzero((ref >= line_ - 1e-9) & (ref <= .985) & (low <= p - .01 + 1e-9)):
                            if t[i] < until: continue
                            P = L.get(int(h[i]))
                            if first[i] <= p[i] - .01 + 1e-9: got = q[i]                      # the whole order comes after the fall: our bid is the best of all
                            elif P is not None: x = P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float); got = float(P[x <= p[i] - .01 + 1e-6, 1].sum())
                            else: got = q[i] * .5
                            k = min(max(5, math.floor(S / p[i] + 1e-9)), got)
                            if k < 1: continue
                            until = min(closed, t[i] + 14 * 3600); out[name, D].append((t[i], k * p[i], k * (pay[s] - p[i]), eid, sp, float(ref[i]), float(p[i])))
    return dict(out)
def line(A, days):
    if len(A) < 5: return "-"
    c, g = sum(a[1] for a in A), [a[2] for a in A]; E = collections.defaultdict(float)
    for a in A: E[a[3]] += a[2]
    e = np.array(list(E.values())); return f"{len(A) / days:6.1f} a day ${c / days:6.0f} -> {sum(g) / days:+6.0f} {sum(g) / c:+6.1%} t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f} in plus {np.mean([x > 0 for x in g]):3.0%}"
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex: Z = list(ex.map(job, WS))
    pickle.dump(Z, open("fixrungs.pkl", "wb"))
    for g in (.20, .25, .30):
        print(f"\nthe side at least {100 * g:.0f} c above the bid and from 40 c")
        for D in DS:
            if D[1] == g: print(f"  {100 * D[0]:3.0f} c  " + " | ".join(line([x for z in Z for x in z.get((name, D), [])], 109) for name, _ in MODES))
