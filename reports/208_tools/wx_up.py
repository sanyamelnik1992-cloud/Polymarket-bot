"""Weather, dearer bids too: every price by itself, side "No" and side "Yes", gone at once (strict) and gone after a second. Explore on some months, then write the rule. python wx_up.py FROM TO"""
import glob, sys, collections, math, time, numpy as np
import an
from an import *
A0, Z0 = (sys.argv + ["", ""])[1:3]
RUNGS = [(p, 5. if p >= .12 else 10.) for p in (.70, .60, .50, .40, .30, .20, .15, .12, .06, .03)]
def job2(a): W, p, u, kw = a; return run(W, ((p, u),), **kw)
def ev(y): return y[7][:-1].rsplit("-", 1)[0]
def tt(z):
    E = collections.defaultdict(float)
    for y in z: E[ev(y)] += y[2]
    e = np.array(list(E.values())); return e.sum() / math.sqrt((e ** 2).sum()) if len(e) > 2 else 0.
if __name__ == "__main__":
    F = [f for f in sorted(glob.glob("t_wxmid_*.pkl") + glob.glob("t_weather_*.pkl")) if A0 <= f[-14:-4] <= Z0]; seen = {}
    for f in F: seen.setdefault(f[-14:-4], f)
    F = list(seen.values()); t0 = time.time()
    with Pool(3) as p:
        X = p.map(prep, F, chunksize=2); W = [w for _, x in X for w in x if w[2] in ("highest temp.", "lowest temp.")]; d = len(F); print(d, "days", sum(n for n, _ in X), "markets", len(W), "with an order over 10 c", round(time.time() - t0), "s")
        for nm, kw in (("gone at once", dict(strict=True)), ("gone after 1 s", dict(pull=1.))):
            jobs = [(W[i::6], a, b, kw) for a, b in RUNGS for i in range(6)]; R = p.map(job2, jobs, chunksize=1)
            for k, (a, b) in enumerate(RUNGS):
                P = [y for x in R[k * 6:k * 6 + 6] for y in x]
                for side, z in (("No", [y for y in P if y[7][-1] == "1"]), ("Yes", [y for y in P if y[7][-1] == "0"])):
                    if len(z) < 5: print(f"{nm:14s} {side:3s} {a:.2f} {len(z)}"); continue
                    c = sum(y[1] for y in z); g = sum(y[2] for y in z); h = sum(y[3] for y in z); print(f"{nm:14s} {side:3s} {a:.2f} ${b:<2.0f} {len(z) / d:6.2f} a day ${c / d:7.1f} -> {g / d:+7.2f} ({g / c:+5.0%}, t {tt(z):+5.1f}) held {h / d:+7.2f}")
    print(round(time.time() - t0), "s")
