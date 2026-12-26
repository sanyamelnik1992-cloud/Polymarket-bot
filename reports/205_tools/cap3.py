"""All three ladders during games together with bigger bids: income a day, money in the market, falls. Part of the falls caught and only part of every gain left. python cap3.py"""
import random, collections, numpy as np
from cap2 import play, grp, DAYS
CH = {.06: 10., .03: 8., .02: 6.}; MI = {.20: 5., .12: 5.}; TO = {.60: 3., .50: 2.5, .40: 2., .30: 1.5}
ns = lambda sp: grp(sp) in ("soccer+rest", "nhl", "nfl")
def all_(kc, km, kt): return sorted(play("same", {p: S * kc for p, S in CH.items()}) + play("same", {p: S * km for p, S in MI.items()}, maxvol=1e5) + play("same", {p: S * kt for p, S in TO.items()}, skip=ns, maxvol=1e5))
def sim(A, share, keep, wallet, rnd, days=30, t0=None):
    cash, open_, peak, low, start, skipped, n = wallet, [], 0., 0., wallet, 0, 0; best = wallet; D = collections.defaultdict(float)
    for t, c, g, eid, sp, closed in A:
        if t < t0: continue
        if t > t0 + days * 86400: break
        if rnd.random() > share: continue
        for z in [z for z in open_ if z[0] <= t]: open_.remove(z); cash += z[1] + z[2]
        if c > cash: skipped += 1; continue
        g = g * keep if g > 0 else g; cash -= c; n += 1; open_.append((min(closed, t + 6 * 3600), c, g)); peak = max(peak, sum(z[1] for z in open_))
        eq = cash + sum(z[1] for z in open_); best = max(best, eq); low = max(low, best - eq)
    tot = cash + sum(z[1] + z[2] for z in open_) - start
    return tot / days, peak, low, skipped / max(n + skipped, 1)
if __name__ == "__main__":
    for k in ((1, 1, 1), (2, 2, 2), (4, 4, 4), (8, 8, 8)):
        A = all_(*k); T = [A[0][0] + d * 86400 for d in range(0, 78, 3)]
        for share, keep in ((1., 1.), (.5, .7), (.3, .5)):
            for w in ((200, 1e9) if k[0] == 1 else (400, 1e9) if k[0] == 2 else (1000, 1e9) if k[0] == 4 else (2500, 1e9)):
                rnd = random.Random(3); R = [sim(A, share, keep, w, rnd, t0=t) for t in T for _ in range(3)]; v = np.array(R)
                print(f"x{k[0]} caught {share:.0%} gain x{keep:g} wallet {'any' if w > 1e8 else '$' + str(w):>6}: {v[:, 0].mean():+7.1f} a day (months {np.percentile(v[:, 0], 5):+6.1f} .. {np.percentile(v[:, 0], 95):+6.1f}, below zero {np.mean(v[:, 0] < 0):.0%}), in the market at most {np.percentile(v[:, 1], 95):5.0f}, deepest fall of a month {np.median(v[:, 2]):4.0f} / {np.percentile(v[:, 2], 95):4.0f}, no money for {v[:, 3].mean():.0%}")
