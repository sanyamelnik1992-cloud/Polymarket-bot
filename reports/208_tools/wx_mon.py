"""Weather, side "No": the sum of the rungs at $5 (counted together, an order fills all rungs it passes), by month, gone at once / after 1 s; hours to the end, old price, volume. python wx_mon.py FROM TO"""
import glob, sys, collections, math, time, pickle, numpy as np
import an
from an import *
A0, Z0 = (sys.argv + ["", ""])[1:3]; LAD = tuple((p, 5.) for p in (.60, .50, .40, .30, .20)) + ((.12, 5.), (.06, 10.), (.03, 10.))
def j(a):
    W, kw = a; out = []
    for w in W:
        w = (*w[:5], w[5], *w[6:])
        out += [y for y in run([w], LAD, **kw) if y[7][-1] == "1"]
    return out
def ev(y): return y[7][:-1].rsplit("-", 1)[0]
def tt(z, key=ev):
    E = collections.defaultdict(float)
    for y in z: E[key(y)] += y[2]
    e = np.array(list(E.values())); return e.sum() / math.sqrt((e ** 2).sum()) if len(e) > 2 else 0.
def show(nm, z, d):
    if len(z) < 5: print(f"  {nm:22s} {len(z)}"); return
    c = sum(y[1] for y in z); g = sum(y[2] for y in z); print(f"  {nm:22s} {len(z) / d:6.2f} a day ${c / d:7.1f} -> {g / d:+7.2f} ({g / c:+5.0%}, t {tt(z):+5.1f}, by day {tt(z, lambda y: int(y[0] // 86400)):+5.1f})")
if __name__ == "__main__":
    F = [f for f in sorted(glob.glob("t_wxmid_*.pkl")) if A0 <= f[-14:-4] <= Z0]; V = {}
    with Pool(3) as p:
        X = p.map(prep, F, chunksize=2); W = [w for _, x in X for w in x if w[2] in ("highest temp.", "lowest temp.")]; d = len(F); V = {w[0]: w[7] for w in W}
        for nm, kw in (("gone at once", dict(strict=True)), ("gone after 1 s", dict(pull=1.))):
            P = [y for x in p.map(j, [(W[i::12], kw) for i in range(12)]) for y in x]; pickle.dump(P, open(f"up_{nm.replace(' ', '')}_{A0}.pkl", "wb")); print(nm); show("all", P, d)
            for m in sorted({f[-14:-7] for f in F}): show(m, [y for y in P if time.strftime("%Y-%m", time.gmtime(y[0])) == m], sum(f[-14:-7] == m for f in F))
            for a, b in ((0, 6), (6, 9), (9, 12), (12, 18), (18, 24), (24, 36), (36, 60), (60, 999)): show(f"{a}-{b} h to end", [y for y in P if a <= y[6] / 3600 < b], d)
            for a, b in ((0, .5), (.5, .6), (.6, .7), (.7, .8), (.8, .9), (.9, 1.01)): show(f"was {a:g}-{b:g}", [y for y in P if a <= y[8] < b], d)
            for a, b in ((0, 2e3), (2e3, 5e3), (5e3, 1e4), (1e4, 3e4), (3e4, 1e5), (1e5, 1e9)): show(f"volume {a:g}-{b:g}", [y for y in P if a <= V[y[7][:-1]] < b], d)
            for k in ("highest temp.", "lowest temp."): show(k, [y for y in P if y[5] == k], d)
