"""RULE_WX_UP.md, tests 1 and 2: python wx_test.py FROM TO"""
import glob, sys, collections, math, time, pickle, numpy as np
import an
from an import *
from wx_mon import j, LAD, tt, ev, show
from wx_up import job2
A0, Z0 = sys.argv[1:3]
if __name__ == "__main__":
    seen = {}
    for f in sorted(glob.glob("t_wxmid_*.pkl")) + sorted(glob.glob("t_weather_*.pkl")):
        if A0 <= f[-14:-4] <= Z0: seen.setdefault(f[-14:-4], f)
    F = [seen[k] for k in sorted(seen)]; t0 = time.time()
    with Pool(3) as p:
        X = p.map(prep, F, chunksize=2); W = [w for _, x in X for w in x if w[2] in ("highest temp.", "lowest temp.")]; d = len(F); print(A0, Z0, d, "days", len(W), "markets with an order over 10 c")
        for nm, kw in (("gone at once", dict(strict=True)), ("gone after 1 s", dict(pull=1.))):
            P = [y for x in p.map(j, [(W[i::12], kw) for i in range(12)]) for y in x]; pickle.dump(P, open(f"up_{nm.replace(' ', '')}_{A0}.pkl", "wb")); print(nm); show("all", P, d); Q = sorted(P, key=lambda y: -y[2])
            show("without the 5 best", Q[5:], d)
            for m in sorted({k[:7] for k in seen}): show(m, [y for y in P if time.strftime("%Y-%m", time.gmtime(y[0])) == m], sum(k[:7] == m for k in seen))
            for k in ("highest temp.", "lowest temp."): show(k, [y for y in P if y[5] == k], d)
            for a, b in LAD: show(f"{a:.2f} by itself", [y for x in p.map(job2, [(W[i::6], a, b, kw) for i in range(6)]) for y in x if y[7][-1] == "1"], d)
    print(round(time.time() - t0), "s")
