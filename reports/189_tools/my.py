"""Own check of the esports helper: Dota 2 game winner, chance from minute + gold lead only (own logistic, games before 1 Oct 2026), own trades. python my.py"""
import calendar, collections, pickle, sys, time
import numpy as np
D = "/tmp/claude-0/s/591621585521/scratchpad/night/agents/esports/dl/"; F = "/tmp/claude-0/s/591621585521/scratchpad/night/esp/dota"
day = lambda s: calendar.timegm(time.strptime(s, "%Y-%m-%d"))
H = [h for h in pickle.load(open(D + "hist.pkl", "rb")) if h["st"] < day("2026-10-01") and len(h["g"]) >= 10]
def fit(x, y):
    """logit P = a + b x, Newton"""
    w = np.zeros(2); X = np.c_[np.ones(len(x)), x]
    for _ in range(25):
        p = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30))); g = X.T @ (y - p) - 1e-3 * w; h = (X * (p * (1 - p))[:, None]).T @ X + 1e-3 * np.eye(2); d = np.linalg.solve(h, g); w += d
        if abs(d).max() < 1e-7: break
    return w
M = {}
for m in range(3, 75):
    x, y = [], []
    for h in H:
        for k in (m - 1, m, m + 1):
            if k < len(h["g"]) and h["du"] >= 60 * k: x.append(h["g"][k] / 1000); y.append(h["w"])
    if len(x) > 3000: M[m] = fit(np.array(x), np.array(y, float)); last = m
print(len(H), "games to fit; minute", {m: tuple(np.round(M[m], 3)) for m in (5, 15, 25, 35, 45, 55) if m in M}, "last", last)
def chance(m, g):
    a, b = M[min(max(m, 3), last)]; return 1 / (1 + np.exp(-np.clip(a + b * g / 1000, -30, 30)))
mk = pickle.load(open(F + ".pkl", "rb")); A = np.load(F + ".npz")["a"]; A = A[np.lexsort((A[:, 1], A[:, 0]))]; j = A[:, 0].astype(int); lo = np.searchsorted(j, np.arange(len(mk))); hi = np.searchsorted(j, np.arange(len(mk)), side="right")
G = pickle.load(open(D + "games.pkl", "rb")); print(len(G), "games with a market")
def bets(age, gap=0, wide=False, a=0, b=2e9, dec=None):
    R = []
    for g in G:
        if not a <= g["W0"] < b or dec is not None and g["dec"] != dec: continue
        i = g["i"]; x = A[lo[i]:hi[i]]; m = mk[i]; fee = float(m["fee"] or .05); buy = x[:, 5] == 1; side = np.where(buy, x[:, 4], 1 - x[:, 4]).astype(int); p = np.where(buy, x[:, 2], 1 - x[:, 2]); t = x[:, 1] - 2.5 - age - g["W0"]
        # wall clock -> game clock
        gt = t.copy(); off = 0.
        for pt, d in sorted(g["pa"]):
            if pt < 0: continue
            e = pt + off; gt = np.where(t > e + d, gt - d, np.where(t > e, pt - (off - off) + 0 * t, gt)) if False else gt; off += d
        off = np.zeros(len(t)); acc = 0.
        for pt, d in sorted(g["pa"]):
            if pt < 0: continue
            s = pt + acc; off += np.clip(t - s, 0, d); acc += d
        gt = t - off; k = np.floor(gt / 60).astype(int); ok = (gt >= 60) & (x[:, 3] >= 5); kk = np.clip(k, 0, len(g["g"]) - 1); q = np.array([chance(z, g["g"][z]) for z in kk]) if len(kk) else np.zeros(0); q = np.where(side == g["rad"], q, 1 - q)
        net = q - p - fee * p * (1 - p)
        r = (q >= .95) & (p >= .9) & (p <= .985) & (net >= 0) if wide else ((q >= .98) & (p >= .9) & (p <= .985) & (net >= .01)) | ((q >= .99) & (p >= .95) & (p <= .995) & (net >= .005))
        z = np.flatnonzero(ok & r)
        if not len(z): continue
        n = z[0]
        if gap:
            z2 = z[(x[z, 1] >= x[n, 1] + gap) & (side[z] == side[n])]
            if not len(z2): continue
            n = z2[0]
        won = m["px"][side[n]] == 1.; R.append((g["ev"], won - p[n] - fee * p[n] * (1 - p[n]), p[n], q[n], won, x[n, 3], k[n]))
    return R
def show(nm, R):
    if not R: return print(nm, "nothing")
    g = np.array([r[1] for r in R]); e = collections.defaultdict(float)
    for r, v in zip(R, g - g.mean()): e[r[0]] += v
    s = sum(v * v for v in e.values()) ** .5 / len(R); print(f"{nm:44s} {len(R):4d} bets in {len(e):3d} series, lost {sum(not r[4] for r in R):2d} (said {sum(1 - r[3] for r in R):4.1f}), paid {np.mean([r[2] for r in R]):.3f}, {100 * g.mean():+5.2f} c a share (t {g.mean() / s:4.1f}), minute {np.median([r[6] for r in R]):.0f}")
P = (("1 Oct - 15 Nov", day("2026-10-01"), day("2026-11-16")), ("16 Nov - 24 Dec", day("2026-11-16"), day("2026-12-25")))
for nm, a, b in P:
    for age in (30, 60, 120, 300): show(f"{nm}, F, state {age} s old", bets(age, a=a, b=b))
    show(f"{nm}, F, 60 s, second buyer +20 s", bets(60, 20, a=a, b=b)); show(f"{nm}, W, 60 s", bets(60, wide=True, a=a, b=b)); show(f"{nm}, W, 60 s, second buyer", bets(60, 20, True, a, b))
    show(f"{nm}, F, 60 s, game markets only", bets(60, a=a, b=b, dec=False))
