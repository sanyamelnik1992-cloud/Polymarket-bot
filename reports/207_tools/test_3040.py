"""The registered test B of RULE_SOCCER_30_40.md: soccer, $5 at 30 c (side from 50 c) and $5 at 40 c (side from 60 c), 3 - 30 August 2026, all kinds of markets, < 100 k shares traded so far.
python soc/test_3040.py"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, numpy as np
from concurrent.futures import ProcessPoolExecutor
import rule as R
from common import ts
A0, A1 = ts("2026-08-03T00:00:00Z"), ts("2026-08-31T00:00:00Z")
DS = [(.12, .42), (.20, .50), (.30, .50), (.40, .60), (.50, .70), (.60, .80)]
def job(args):
    files, IDS = args; out = []
    for f in files:
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in IDS: continue
            st, pay, eid, closed, vol, ty = IDS[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}; cum = np.cumsum(a[:, 4]) - a[:, 4]; tot = a[:, 4].sum()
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
                            if got >= 1: out.append((name, p, float(t[i]), float(got), pay[s], eid, c, s, closed, float(bef[i]) * (max(1., vol / tot) if tot else 1.), ty))
    return out
def play(X, mode, rungs, cap=1e5):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, c, s, closed, bef, ty in X:
        if name != mode or p not in rungs or bef >= cap or not A0 <= t < A1: continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, ty)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, ty = I[t, c, s]; used = cost = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; cost += q * p
        if used: P.append((t, cost, used * pay - cost, eid, ty))
    return P
def line(P, days=28):
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W, D = (collections.defaultdict(float) for _ in range(3))
    for x in P: E[x[3]] += x[2]; W[int((x[0] - A0) // 604800)] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values()) or [0.]); top = sum(sorted((x[2] for x in P), reverse=True)[:5])
    return f"{len(P):5d} purchases ${c:6.0f} -> {g:+6.0f} ({g / max(c, 1e-9):+5.0%}) t {e.sum() / max(1e-9, math.sqrt((e ** 2).sum())):+5.1f}, no best five {g - top:+6.0f}, weeks {[round(W[k]) for k in sorted(W)]}, worst day {min(D.values() or [0]):+.0f}"
if __name__ == "__main__":
    IDS = {}
    for e in json.load(open("soc/ev.json")):
        for m in e[5]:
            s = R.start(e, m)
            if s and sorted(map(str, m[4])) == ["0", "1"]: IDS[m[0]] = (s, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[8])
    F = sorted(glob.glob("soc/orders/*.pkl")) + sorted(glob.glob("soc/big/orders/*.pkl")); print(len(F), "files,", len(IDS), "markets")
    with ProcessPoolExecutor(4) as ex: X = [x for z in ex.map(job, [(F[k::16], IDS) for k in range(16)]) for x in z]
    pickle.dump(X, open("soc/x3040.pkl", "wb")); X = [x for x in X if x[4] in (0., 1., .5)]; R5 = {.30: 5., .40: 5.}
    once, same = play(X, "once", R5), play(X, "same", R5); print("first order only  ", line(once)); print("every order       ", line(same))
    # the registered sum: the first orders + a tenth of what the later ones add
    k1 = {(x[0], x[3]): x for x in once}; mix = [(t, c, g, e, ty) for t, c, g, e, ty in once] + [(t, c * .1, g * .1, e, ty) for t, c, g, e, ty in same] + [(t, -c * .1, -g * .1, e, ty) for t, c, g, e, ty in once]
    print("THE TEST (10 % late)", line(mix))
    for p in (.12, .20, .30, .40, .50, .60): print(f"  {p:.2f} $5: first {line(play(X, 'once', {p: 5.}))}\n            all  {line(play(X, 'same', {p: 5.}))}")
    for ty, _ in collections.Counter(x[4] for x in once).most_common(8): print(f"  {str(ty):30s} {line([x for x in once if x[4] == ty])}")
