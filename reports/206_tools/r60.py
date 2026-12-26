"""One more bid in soccer between 25 and 40 cents, every order of the second counted: which price, how far under the best bid, which markets? python r30.py"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, numpy as np
from concurrent.futures import ProcessPoolExecutor
import rule as R
from common import ts
from top2 import grp
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]; PS = (.30, .40, .50, .60); GS = (.20, .30)
def job(w):
    I = {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if grp(sp) != "soccer+rest" or "soccer" not in (e[6] or []): continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and (m[5] or 0) < 1e5 and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, sp, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[8] or "?")
    out = []
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, sp, pay, eid, closed, ty = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < st + 14 * 3600)]
                if not len(h): continue
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]; ref = first.copy(); j = 0
                for i in range(len(h)):
                    while t[j] < t[i]: j += 1
                    if j < i: ref[i] = first[j:i + 1].max()
                for p in PS:
                    for g in GS:
                        until = 0.
                        for i in np.flatnonzero((ref >= p + g - 1e-9) & (ref <= .985) & (low <= p - .01 + 1e-9)):
                            if t[i] < until: continue
                            P = L.get(int(h[i])); x = None if P is None else (P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float))
                            got = q[i] if first[i] <= p - .01 + 1e-9 else float(P[x <= p - .01 + 1e-6, 1].sum()) if P is not None else q[i] * .5
                            k = min(5, got)
                            if k < 1: continue
                            until = min(closed, t[i] + 14 * 3600); out.append((p, g, "S" if first[i] >= p + g - 1e-9 else "W", grp(sp), ty, k * p, k * (pay[s] - p), eid, int(w[1:]), float(t[i]), s))
    return out
def show(v, D=109):
    if len(v) < 10: return f"{len(v)}"
    c, g = sum(x[5] for x in v), sum(x[6] for x in v); E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in v: E[x[7]] += x[6]; W[x[8]] += x[6]
    e = np.array(list(E.values())); return f"{len(v) / D:5.1f}/day ${c / D:5.1f} {g / D:+6.1f} {g / c:+5.0%} t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f} weeks {sum(x > 0 for x in W.values())}/{len(W)}"
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: A = [x for z in ex.map(job, WS) for x in z]
    pickle.dump(A, open("r60.pkl", "wb"))
    BIG = ("moneyline", "totals", "both_teams_to_score")
    print("soccer, five shares a bid, every sale of the second counted; events tagged soccer:", len({x[7] for x in A}))
    for p in PS:
        for g in GS:
            v = [x for x in A if x[0] == p and x[1] == g]; print(f"  {100 * p:.0f} c from {100 * (p + g):.0f} c | winner, totals, both score: {show([x for x in v if x[4] in BIG]):56s} | the other kinds: {show([x for x in v if x[4] not in BIG])}")
    for g in GS:
        v = [x for x in A if x[1] == g and x[4] not in BIG]; print(f"\nall four rungs, gap {g}, the other kinds: {show(v)}; first half of the weeks {show([x for x in v if x[8] <= 44], 56)}; second {show([x for x in v if x[8] > 44], 53)}")
        for ty, _ in collections.Counter(x[4] for x in v).most_common(16): z = [x for x in v if x[4] == ty]; print(f"    {ty:34s} {show(z):58s} first orders {show([x for x in z if x[2] == 'S'])}")
