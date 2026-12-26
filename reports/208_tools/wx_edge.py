"""Weather, "No": the edge bucket whose "No" one reading ends for good ("highest: X or higher", "lowest: X or below") against all the others; the bot's ladder 12 / 6 / 3 at $4 / 8 / 8. python wx_edge.py"""
import re, sys, collections, time, numpy as np
from multiprocessing import Pool
from wx_run2 import job, load
LAD = ((.12, 4.), (.06, 8.), (.03, 8.))
def kind(slug):
    hi = slug.startswith("highest"); up, dn = bool(re.search(r"or-?higher$|or-?above$", slug)), bool(re.search(r"or-?below$|or-?lower$", slug))
    if up: return "edge, No dies at once" if hi else "edge, No is safe"
    if dn: return "edge, No dies at once" if not hi else "edge, No is safe"
    return "in between"
if __name__ == "__main__":
    with Pool(3) as p:
        for A, Z in (("2026-04-01", "2026-07-31"), ("2026-08-01", "2026-11-19"), ("2026-11-20", "2026-12-24")):
            d, W = load(A, Z, p); N = collections.Counter(kind(w[0]) for w in W); print(A, Z, d, "days", dict(N))
            for mode, kw in (("S", dict(strict=True)), ("SW", dict(strict=False))):
                R = [y for x in p.map(job, [(W[i::9], dict(lad=LAD, **kw)) for i in range(9)]) for y in x]
                for k in ("edge, No dies at once", "edge, No is safe", "in between"):
                    z = [r for r in R if kind(r[5]) == k]
                    if not z: continue
                    ev = collections.Counter()
                    for r in z: ev[r[6]] += r[3]
                    e = np.array(list(ev.values())); c = sum(r[2] for r in z); g = sum(r[3] for r in z); print(f"   {mode:2s} {k:24s}{len(z):5d} rungs ${c / d:6.2f} a day -> {g / d:+6.2f} ({g / c:+5.0%}), t by event {e.sum() / np.sqrt((e ** 2).sum()):4.1f}")
