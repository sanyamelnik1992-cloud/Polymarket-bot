"""The same three bids with M times the dollars: income, the deepest fall of a month and the wallet it asks for. python grow.py"""
import sys; sys.argv = ["x"]
src = open("relladder.py").read(); exec(src[:src.index("L = {")])
import bisect
BASE = [(.06, 10.), (.03, 8.), (.02, 6.)]; WIDE = [(.30, 10.), (.25, 10.), (.20, 10.), (.15, 10.), (.10, 10.), (.06, 10.), (.03, 8.), (.02, 6.)]
def months(P, share, keep, days=30, n=400, seed=3):
    rnd = random.Random(seed); T = [p[0] for p in P]; t0, t1 = T[0], T[-1]; out, dd, work = [], [], []
    for _ in range(n):
        a = rnd.uniform(t0, t1 - days * 86400); ev = []
        for i in range(bisect.bisect_left(T, a), bisect.bisect_left(T, a + days * 86400)):
            if rnd.random() < share: t, c, g, e, end = P[i]; ev.append((end, g * keep if g > 0 else g)); 
        ev.sort(); s = top = d = 0.
        for _, g in ev: s += g; top = max(top, s); d = max(d, top - s)
        out.append(s / days); dd.append(d)
    return np.mean(out), np.quantile(out, .05), np.mean(np.array(out) < 0), np.quantile(dd, .95)
for nm, B in (("6 / 3 / 2 c", BASE), ("30 / 25 / 20 / 15 / 10 / 6 / 3 / 2 c", WIDE)):
    print(nm)
    for M in (1, 2, 4, 8, 16, 32) if B is BASE else (1, 3, 10, 30):
        P = run([], [(p, S * M) for p, S in B]); c, g = sum(p[1] for p in P), [p[2] for p in P]; a = months(P, .3, .5); b = months(P, .3, 1 / 3)
        print(f"  x {M:2d} (${sum(S for _, S in B) * M:5.0f} a market): {len(P) / DAYS:4.1f} a day ${c / DAYS:6.0f} -> {sum(g) / DAYS:+6.0f} a day t {t_by(g, [p[3] for p in P]):4.1f}, worst {min(g):+6.0f} | 30 % caught, half of a gain: {a[0]:+6.1f} a day, bad month {a[1]:+6.1f}, months in the red {a[2]:4.0%}, deepest fall (95 %) ${a[3]:5.0f} | a third: {b[0]:+6.1f}, {b[1]:+6.1f}, {b[2]:4.0%}, ${b[3]:5.0f}", flush=True)
