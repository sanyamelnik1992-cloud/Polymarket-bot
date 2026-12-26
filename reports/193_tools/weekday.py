"""The new in-game rule by day of the week, with $60 at once: purchases, dollars, gain a day. python weekday.py"""
import collections, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R, insec as I
def job(w):
    X = R.load("games", f"g_{w}", w)
    return {(n, m): I.run(X, r, lo, I.MODES[m], nba) for n, r, lo, nba in (("new", I.NEW, .4, 0), ("now", I.OLD, .1, .25)) for m in ("at once", "same second")}
def capped(A, cap=60.):
    """Only what $60 at once lets through; a gain frees the money after ten minutes, a loss after two hours."""
    out, open_ = [], []
    for a in A:
        open_ = [z for z in open_ if z[0] > a[0]]
        if sum(z[1] for z in open_) + a[1] > cap: continue
        open_.append((a[0] + (600 if a[2] > 0 else 7200), a[1])); out.append(a)
    return out
if __name__ == "__main__":
    ws = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
    with ProcessPoolExecutor(4) as ex: Z = list(ex.map(job, ws))
    for key in Z[0]:
        A = sorted((a for z in Z for a in z[key]), key=lambda a: a[0]); B = capped(A); D = collections.defaultdict(lambda: [0, 0., 0., 0, 0., 0.])
        for k, L in ((0, A), (3, B)):
            for a in L: d = D[time.strftime("%Y-%m-%d", time.gmtime(a[0] - 6 * 3600))]; d[k] += 1; d[k + 1] += a[1]; d[k + 2] += a[2]
        W = collections.defaultdict(list)
        for day, v in D.items(): W[time.strftime("%w %a", time.strptime(day, "%Y-%m-%d"))].append(v)
        print("\n", *key, "| all the sweeps, then what $60 at once lets through")
        for w, v in sorted(W.items()):
            m = np.mean(v, axis=0); g = [x[5] for x in v]
            print(f"  {w[2:]}  {len(v):2d} days: {m[0]:5.1f} a day ${m[1]:5.0f} -> {m[2]:+6.0f} | {m[3]:5.1f} a day ${m[4]:5.0f} -> {m[5]:+6.0f}, median {np.median(g):+5.0f}, worst {min(g):+5.0f}, days in plus {np.mean([x > 0 for x in g]):.0%}")
