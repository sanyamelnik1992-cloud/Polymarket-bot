"""How many places does the ladder need over the whole life of the markets? The rank (shares traded so far) of the market of each purchase among all open ones whose "No" can hold a bid at that moment. python wx_rank2.py FROM TO"""
import collections, pickle, sys, numpy as np
from multiprocessing import Pool
from wx_all import load_all
A0, Z0 = sys.argv[1:3]
if __name__ == "__main__":
    with Pool(3) as p: D, W = load_all(A0, Z0, p)
    M = [(w[0], w[3], w[4], w[10], w[8][:, 0], np.cumsum(w[8][:, 4]), np.where(w[8][:, 1] > .5, 1 - w[8][:, 2], 1 - w[8][:, 2] - .01)) for w in W]; IX = {m[0]: i for i, m in enumerate(M)}; st, en, le = (np.array([m[k] for m in M], float) for k in (1, 2, 3)); print(D, "days,", len(M), "markets")
    for mode in ("S", "SW"):
        P = [r for r in pickle.load(open(f"wx_all_{mode}_2026-08-01.pkl", "rb")) if r[5] in IX]; X, cache = [], {}
        for r in P:
            h = int(r[0] // 1800)
            if h not in cache:
                T0 = h * 1800.; al = np.flatnonzero((st <= T0) & (en > T0)); k = np.array([np.searchsorted(M[i][4], T0) for i in al]); vol = np.array([M[i][5][j - 1] if j else 0. for i, j in zip(al, k)]); no = np.array([M[i][6][j - 1] if j else .5 for i, j in zip(al, k)])
                can = (no >= .23) & (no <= .985); od = np.argsort(-np.where(can, vol, -1), kind="stable"); cache = {h: ({int(al[k_]): n for n, k_ in enumerate(od)}, int(can.sum()), len(al))}
            rk, nc, na = cache[h]; X.append((rk.get(IX[r[5]], 9999), r[2], r[3], nc, na, (r[0] - le[IX[r[5]]]) / 3600))
        X = np.array(X); tot = X[:, 2].sum(); print(mode, len(X), "rungs", f"${X[:, 1].sum() / D:.1f} -> {tot / D:+.2f} a day; open at a time {np.median(X[:, 4]):.0f}, can hold a bid {np.median(X[:, 3]):.0f}")
        for n in (50, 100, 200, 300, 400, 500, 750, 1000, 1500, 9998): z = X[X[:, 0] < n]; print(f"   the {n:5d} busiest: {len(z) / D:5.2f} a day ${z[:, 1].sum() / D:6.2f} -> {z[:, 2].sum() / D:+6.2f} ({z[:, 2].sum() / tot:4.0%} of the income)")
