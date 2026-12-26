"""Test 4 of RULE_WX_UP.md: "No" at 12 / 6 / 3 c from two hours after the listed end to the close of the market. python wx_late.py FROM TO"""
import collections, glob, pickle, sys, time, numpy as np
from multiprocessing import Pool
import an
from wx_run2 import job
A0, Z0 = sys.argv[1:3]; LAD = ((.12, 5.), (.06, 10.), (.03, 10.)); BIG = ((.60, 5.), (.50, 5.), (.40, 5.), (.30, 5.), (.20, 5.), (.12, 5.), (.06, 10.), (.03, 10.))
def prep(f):
    L, R = pickle.load(open(f, "rb"))
    for m in L: m["start"] = m["end"] + 7200
    pickle.dump((L, R), open(f".tmp_{f}", "wb")); n, W = an.prep(f".tmp_{f}"); import os; os.remove(f".tmp_{f}"); return n, W
if __name__ == "__main__":
    F = [f for f in sorted(glob.glob("t_wxlate_*.pkl")) if A0 <= f[-14:-4] <= Z0]
    with Pool(3) as p:
        X = p.map(prep, F); W = [w for _, x in X for w in x]; print(len(F), "days,", sum(n for n, _ in X), "markets still open two hours after the listed end,", len(W), "with an order over 10 c")
        for nm, lad in (("12/6/3 at 5 10 10", LAD), ("60 ... 3", BIG)):
            for mode, kw in (("S", dict(strict=True)), ("SW", dict(strict=False))):
                R = sorted(y for x in p.map(job, [(W[i::9], dict(lad=lad, **kw)) for i in range(9)]) for y in x); g, c = np.array([r[3] for r in R]), np.array([r[2] for r in R]); ev = collections.Counter(); mo = collections.defaultdict(lambda: [0, 0., 0.])
                for r in R: ev[r[6]] += r[3]; z = mo[time.strftime("%b", time.gmtime(r[0]))]; z[0] += 1; z[1] += r[2]; z[2] += r[3]
                e = np.array(list(ev.values())); print(f"{nm} {mode}: {len(R)} rungs ${c.sum():.0f} -> {g.sum():+.0f} ({g.sum() / max(1, c.sum()):+.0%}), a day ${c.sum() / len(F):.1f} -> {g.sum() / len(F):+.2f}, t by event {e.sum() / np.sqrt((e ** 2).sum()):.1f}; months", {k: f"{n}/{a:.0f}/{b:+.0f}" for k, (n, a, b) in mo.items()})
                if lad is BIG or True:
                    for q, _ in lad:
                        z = [r for r in R if abs(r[1] - q) < 1e-6]
                        if z: print(f"     {100 * q:.0f} c: {len(z)} ${sum(r[2] for r in z):.0f} -> {sum(r[3] for r in z):+.0f}", end=";")
                    print()
