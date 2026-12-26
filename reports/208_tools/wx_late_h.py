"""Test 4 passed: by hours after the listed end; when the exchange closes these markets; the bot's own ladder 12 / 6 / 3 at $4 / 8 / 8. python wx_late_h.py"""
import glob, sys, time, collections, pickle, numpy as np
sys.argv = ["x", "2026-08-01", "2026-12-24"]
from multiprocessing import Pool
from wx_late import prep
from wx_run2 import job
LAD = ((.12, 4.), (.06, 8.), (.03, 8.))
def ends(f): L, R = pickle.load(open(f, "rb")); return [(m["slug"], (m["closed"] - m["end"]) / 3600, m["end"]) for m in L]
if __name__ == "__main__":
    F = sorted(glob.glob("t_wxlate_*.pkl"))
    with Pool(3) as p:
        E = {s: (h, e) for x in p.map(ends, F) for s, h, e in x}; h = np.array([v[0] for v in E.values()]); print("closed so many hours after the listed end: 10/25/50/75/90/99 %", np.round(np.quantile(h, [.1, .25, .5, .75, .9, .99]), 1), "| more than 24 h:", f"{(h > 24).mean():.1%}", "| more than 48 h:", f"{(h > 48).mean():.2%}")
        X = p.map(prep, F); W = [w for _, x in X for w in x]
        for mode, kw in (("S", dict(strict=True)), ("SW", dict(strict=False))):
            R = sorted(y for x in p.map(job, [(W[i::9], dict(lad=LAD, **kw)) for i in range(9)]) for y in x); print(mode, len(R), "rungs", f"${sum(r[2] for r in R) / 146:.2f} -> {sum(r[3] for r in R) / 146:+.2f} a day")
            for a, b in ((2, 4), (4, 6), (6, 8), (8, 10), (10, 12), (12, 14), (14, 16), (16, 18), (18, 20), (20, 24), (24, 1e9)):
                z = [r for r in R if a <= (r[0] - E[r[5]][1]) / 3600 < b]
                if not z: continue
                ev = collections.Counter()
                for r in z: ev[r[6]] += r[3]
                e = np.array(list(ev.values())); c, g = sum(r[2] for r in z), sum(r[3] for r in z); print(f"   {a:g}-{b if b < 1e8 else 0:g} h: {len(z):4d} ${c:6.0f} -> {g:+6.0f} ({g / c:+.0%}, t {e.sum() / np.sqrt((e ** 2).sum()):.1f})", end="")
                q = [r for r in z if r[0] > time.mktime(time.strptime('2026-11-20', '%Y-%m-%d'))]; print(f"   | since 20 Nov {len(q)} ${sum(r[2] for r in q):.0f} -> {sum(r[3] for r in q):+.0f}")
