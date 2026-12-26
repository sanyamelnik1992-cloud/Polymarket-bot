"""How often does a ladder reach its loss limit by bad luck, and what does it bring until then? python stops.py"""
import random, numpy as np
from cap2 import play, grp
CH = {.06: 10., .03: 8., .02: 6.}; MI = {.20: 5., .12: 5.}; TO = {.60: 3., .50: 2.5, .40: 2., .30: 1.5}
ns = lambda sp: grp(sp) in ("soccer+rest", "nhl", "nfl")
L = {"cheap": (play("same", CH), 60.), "mid": (play("same", MI, maxvol=1e5), 40.), "top": (play("same", TO, skip=ns, maxvol=1e5), 25.)}
def life(A, t0, share, keep, stop, cap, rnd, days, at=0.):
    real, open_, n = at, [], 0
    for t, c, g, eid, sp, closed in A:
        if t < t0: continue
        if t > t0 + days * 86400: break
        if rnd.random() > share: continue
        for z in [z for z in open_ if z[0] <= t]: open_.remove(z); real += z[2]
        if real <= -stop: return real + sum(z[2] for z in open_) - at, n, True
        if sum(z[1] for z in open_) + c > cap: continue
        open_.append((min(closed, t + 6 * 3600), c, g * keep if g > 0 else g)); n += 1
    real += sum(z[2] for z in open_); return real - at, n, real <= -stop
if __name__ == "__main__":
    for name, (A, cap) in L.items():
        T = [A[0][0] + d * 86400 for d in range(0, 92, 2)]
        for days in (14, 30):
            for at in ((0., -7.72) if name == "mid" else (0.,)):
                print(f"\n{name}, {days} days, now at {at:+.2f}")
                for share, keep in ((1., 1.), (.6, .7), (.3, .5)):
                    r = []
                    for stop in (15., 30., 45., 60., 90., 1e9):
                        rnd = random.Random(5); V = [life(A, t, share, keep, stop, cap, rnd, days, at) for t in T for _ in range(6)]; r.append(f"-{stop:.0f}: {np.mean([v[2] for v in V]):4.0%} end, {np.mean([v[0] for v in V]):+5.0f}" if stop < 1e8 else f"none: {np.mean([v[0] for v in V]):+5.0f}")
                    print(f"  caught {share:4.0%}, gain x{keep:g} | " + " | ".join(r))
