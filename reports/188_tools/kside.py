"""Which SIDE of which kind of market do the bids during games lose on? A side that one event can finish at once ("Under", "No" of "20 points or more") against the one that only time can finish.
Ladder of today 12 c $4, 6 c $10, 3 c $10, all sports, no cap of money (to see every purchase), twelve weeks. python kside.py"""
import collections, pickle, sys, numpy as np
from multiprocessing import Pool
import l177 as L
from common import t_by
LAD = ((.12, 4.), (.06, 10.), (.03, 10.))
def job(w):
    X, cur, tags = L.load(w); out = {}
    for W in (0, 1, 2): out[W] = [(p[0], p[1], p[2], p[3], p[4][12], p[4][3], L.fam(tags.get(p[3], ())), p[4][2], p[4][9], p[4][7], p[5]) for p in L.run(X, tags, rungs=LAD, only=None, vol=(0., 1e6), cap=1e9, E=99, W=W)[0]]
    return w, out
def line(nm, A, days):
    if len(A) < 8: return
    y, c = np.array([p[2] for p in A]), np.array([p[1] for p in A]); z = np.sort(y)
    print(f"{nm:52s}{len(A) / days:6.2f} a day ${c.sum() / days:6.1f} in {y.sum() / days:+7.1f} ({y.sum() / c.sum():+5.0%}, t {t_by(y, [p[3] for p in A]):4.1f}) won {np.mean([p[9] > .5 for p in A]):4.0%} | without 5 best {z[:-5].sum() / days:+6.1f}")
if __name__ == "__main__":
    with Pool(3) as p: R = dict(p.map(job, L.WK, chunksize=1))
    pickle.dump(R, open("kside.pkl", "wb")); d = sum(L.D.values())
    for W in (0, 1, 2):
        P = [q for w in L.WK for q in R[w][W]]; line(f"pull in {W} s: all", P, d)
        for s in (0, 1): line(f"   side {s}", [p for p in P if p[5] == s], d)
    P = [q for w in L.WK for q in R[w][0]]; K = collections.Counter(p[4] for p in P)
    for k, n in K.most_common(45):
        for s in (0, 1): line(f"   {k} side {s}", [p for p in P if p[4] == k and p[5] == s], d)
