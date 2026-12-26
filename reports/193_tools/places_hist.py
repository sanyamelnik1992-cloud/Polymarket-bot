"""When there are fewer places than bids: which rung first? The new in-game rule on sixteen weeks, with the number of markets in play and the volume traded before each sweep. python places_hist.py"""
import collections, glob, json, math, pickle, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import inspect, rule as R, insec as I
NS = dict(vars(I)); exec(inspect.getsource(I.run).replace('left <= 1e-9, v))', 'left <= 1e-9, v, cid, s))').replace('def run(', 'def run_c('), NS); run_c = NS['run_c']
from common import t_by, ts
def job(w):
    M, V = {}, {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if sp in R.OUT or sp == "nba": continue
        for m in e[5]:
            s = R.start(e, m)
            if s and (m[5] or 0) < 1e6 and m[8] != "tennis_completed_match": M[m[0]] = (s, min(ts(m[3]) or 9e18, s + 14 * 3600))
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, z in pickle.load(open(f, "rb")).items():
            if c in M: a = z[0][::-1]; V[c] = (a[:, 0], np.cumsum(a[:, 4]))
    C = [c for c in M if c in V]; S, E = np.array([M[c][0] for c in C]), np.array([M[c][1] for c in C]); at = {c: i for i, c in enumerate(C)}
    out = []; X = R.load("games", f"g_{w}", w)
    for m in ("at once", "same second"):
        for a in run_c(X, I.NEW, .4, I.MODES[m], 0):
            t, c = a[0], a[10]
            if c not in at: continue
            live = np.flatnonzero((S <= t) & (E > t)); vol = np.array([V[C[i]][1][k - 1] if (k := np.searchsorted(V[C[i]][0], t - 1)) else 0. for i in live]); own = vol[np.flatnonzero(live == at[c])[0]]
            out.append((m, t, a[1], a[2], a[3], len(live), int((vol > own).sum()), a[7], own, a[4]))
    return out
if __name__ == "__main__":
    ws = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
    with ProcessPoolExecutor(3) as ex: Z = [x for z in ex.map(job, ws) for x in z]
    pickle.dump(Z, open("places_hist.pkl", "wb")); print(len(Z))
    for m in ("at once", "same second"):
        A = [z for z in Z if z[0] == m]; print("\n", m, len(A), "purchases; by the number of markets in play (public markets with trades)")
        for lo, hi in ((0, 500), (500, 1000), (1000, 2000), (2000, 3000), (3000, 4500), (4500, 99999)):
            B = [z for z in A if lo <= z[5] < hi]
            if B: print(f"  {lo:5d} - {hi:5d}: {len(B):4d} purchases ${sum(z[2] for z in B):6.0f} {sum(z[3] for z in B):+7.0f}; days {len({int(z[1] // 86400) for z in B})}")
