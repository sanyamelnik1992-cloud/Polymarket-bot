"""Weather "No": whole ladders by themselves (their rungs share one order's shares), with the purse of a live test. python wx_sets.py FROM TO"""
import sys, calendar, time, pickle, numpy as np
from multiprocessing import Pool
from wx_run2 import job, load
from wx_purse import go
A0, Z0 = sys.argv[1:3]
LADS = {"12/6/3 at 5 10 10": ((.12, 5.), (.06, 10.), (.03, 10.)), "12/6/3 at 5 5 5": ((.12, 5.), (.06, 5.), (.03, 5.)), "12/6/3 at 4 8 8": ((.12, 4.), (.06, 8.), (.03, 8.)), "12/6/3 at 5 5 10": ((.12, 5.), (.06, 5.), (.03, 10.)), "12/6/3 at 2 8 10": ((.12, 2.), (.06, 8.), (.03, 10.)),
        "8/4/2 at 5 10 10": ((.08, 5.), (.04, 10.), (.02, 10.)), "6/3 at 10 10": ((.06, 10.), (.03, 10.)), "12/6/3 at 10 20 20": ((.12, 10.), (.06, 20.), (.03, 20.))}
if __name__ == "__main__":
    ts = lambda d: calendar.timegm(time.strptime(d, "%Y-%m-%d")); t0, t1 = ts(A0), ts(Z0); D = (t1 - t0) / 86400
    with Pool(3) as p:
        d, W = load(A0, Z0, p)
        for nm, lad in LADS.items():
            for mode, kw in (("S", dict(strict=True)), ("SW", dict(strict=False))):
                R = sorted(y for x in p.map(job, [(W[i::9], dict(lad=lad, **kw)) for i in range(9)]) for y in x); g = np.array([r[3] for r in R]); c = np.array([r[2] for r in R]); ev = {}
                for r in R: ev[r[6]] = ev.get(r[6], 0.) + r[3]
                e = np.array(list(ev.values())); print(f"{nm:28s} {mode:2s} {len(R) / d:5.1f} rungs a day ${c.sum() / d:6.1f} -> {g.sum() / d:+6.2f} ({g.sum() / c.sum():+5.0%}, t {e.sum() / np.sqrt((e ** 2).sum()):.1f})", end=" |")
                for cap, stop, catch, half in ((40., 15., 1., False), (40., 15., .5, True)):
                    X = [go(R, cap, stop, catch, half, s, a, a + 14 * 86400) for a in np.arange(t0, t1 - 14 * 86400, 86400) for s in range(3 if catch < 1 else 1)]
                    print(f" ${cap:.0f}/-{stop:.0f} {'all' if catch == 1 else 'half, half gain'} {np.mean([x[0] for x in X]) / 14:+5.2f} a day, ends {np.mean([x[3] for x in X]):3.0%}, worst fall {np.min([x[2] for x in X]):.0f} |", end="")
                print()
