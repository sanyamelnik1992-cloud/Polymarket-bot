"""12 / 6 / 3 c at 4 / 10 / 10 $ (gap 20 c) in the other kinds of markets by SIDE: "No" of "will it happen" dies with the news, "Yes" only with time. python oside.py"""
import pickle, sys, collections, numpy as np
sys.path[:0] = ["/home/user/Polymarket-bot/reports/191_tools"]
from common import t_by, DAY
LAD = ((.12, 4.), (.06, 10.), (.03, 10.))
def buys(X):
    H, P = {}, []
    for x in sorted(X, key=lambda x: x[3]):
        eid, cid, s, t, top, low, near, tick, lv, dem, late, lastbid, pay, closed, last, rate, fam = x[:17]
        if pay is None: continue
        used = cost = 0.
        for i, (p, u) in enumerate(LAD):
            if top < p + .2 - 1e-9 or low > p - tick + 1e-6 or (cid, s, i) in H: continue
            q = min(max(5, int(u / p + 1e-6)), sum(z for y, z in lv if y <= p - tick + 1e-6) - used)
            if q >= 1: used += q; cost += q * p; H[cid, s, i] = 1
        if used: P.append((t, cost, used * pay - cost, eid, cid, s, top, low, fam, near, closed, pay))
    return P
def line(nm, A, days):
    if len(A) < 4: return print(f"{nm:44s}{len(A)} purchases " + str([(round(p[1]), round(p[2])) for p in A]))
    y, c = np.array([p[2] for p in A]), np.array([p[1] for p in A]); z = np.sort(y)
    print(f"{nm:44s}{len(A) / days:6.2f} a day ${c.sum() / days:6.1f} in {y.sum() / days:+7.1f} ({y.sum() / c.sum():+5.0%}, t by event {t_by(y, [p[3] for p in A]):4.1f}) won {np.mean([p[11] > .5 for p in A]):4.0%} | without 3 best {z[:-3].sum() / days:+6.1f}")
if __name__ == "__main__":
    for f in ("other/lad.pkl", "wide/lad.pkl"):
        X = pickle.load(open(f, "rb")); t = [x[3] for x in X]; days = (max(t) - min(t)) / DAY; print(f, len(X), "events", round(days), "days", collections.Counter(x[16] for x in X).most_common(12))
        for near in (False, True):
            P = [p for p in buys(X) if near or not p[9]]; print("  all" if near else "  not near")
            for s in (0, 1): line(f"   all, side {'Yes' if s == 0 else 'No'}", [p for p in P if p[5] == s], days)
            for fam, _ in collections.Counter(p[8] for p in P).most_common(12):
                for s in (0, 1): line(f"      {fam}, {'Yes' if s == 0 else 'No'}", [p for p in P if p[8] == fam and p[5] == s], days)
