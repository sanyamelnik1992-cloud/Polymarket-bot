"""The makers' gain in games in play by how far under the first price of the order they stood. python makers2.py w41 ... """
import collections, glob, json, math, pickle, sys
sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
VOL = ((1e3, "< 1k"), (5e3, "1 - 5k"), (2e4, "5 - 20k"), (1e5, "20 - 100k"), (1e6, "0.1 - 1M"), (9e18, "> 1M"))
DEP = ((.005, "at the first price"), (.025, "1 - 2 c deeper"), (.055, "3 - 5 c"), (.105, "6 - 10 c"), (.205, "11 - 20 c"), (9, "deeper"))
def job(w):
    I = {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        for m in e[5]:
            s = R.start(e, m)
            if s and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, R.group(sp), float(m[4][0]), next(n for v, n in VOL if (m[5] or 0) < v), m[8], e[1])
    G = collections.defaultdict(lambda: np.zeros(3))
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, (a, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, sp, pay0, vol, typ, eid = I[c]
            for i in range(len(a)):
                t, up, top, low, q = a[i]; rel = t - st
                if not 0 <= rel < 14 * 3600: continue
                down = up < .5; pay = pay0 if down else 1 - pay0
                L = lv.get(i); first = top if down else 1 - top
                P = [(float(p) if down else 1 - float(p), float(n)) for p, n in L] if L is not None else [((top + low) / 2 if down else 1 - (top + low) / 2, q)]
                if not .02 < first < .98: continue
                for p, n in P:
                    d = 0. if L is None and abs(top - low) < .006 else first - p
                    k = (eid, sp, vol, next(nm for v, nm in DEP if d < v)); G[k] += (n, n * p, n * (pay - p))
    return dict(G)
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex: Z = [(w, k, v) for w, z in zip(sys.argv[1:], ex.map(job, sys.argv[1:])) for k, v in z.items()]
    pickle.dump(Z, open("makers2.pkl", "wb")); days = 7 * len(sys.argv[1:])
    def show(name, key, sel=lambda k: True):
        G = collections.defaultdict(lambda: collections.defaultdict(lambda: np.zeros(3)))
        for w, k, v in Z:
            if sel(k): G[key(k)][k[0]] += v
        print("\n" + name + ": a day: shares, dollars, gain; c a share, t by event")
        for k, ev in sorted(G.items(), key=lambda z: str(z[0])):
            A = np.array(list(ev.values())); q, d, g = A[:, 0].sum(), A[:, 1].sum(), A[:, 2]; print(f"  {str(k):52s} {q / days:10.0f} ${d / days:9.0f} {g.sum() / days:+8.0f} {100 * g.sum() / q:+7.2f} c ({g.sum() / d:+6.1%}), t {g.sum() / math.sqrt((g ** 2).sum()):+5.1f}")
    small = ("< 1k", "1 - 5k", "5 - 20k")
    show("by depth, markets under 20 000 shares", lambda k: k[3], lambda k: k[2] in small)
    show("by depth, bigger markets", lambda k: k[3], lambda k: k[2] not in small)
    show("at the first price, small markets, by sport", lambda k: k[1], lambda k: k[2] in small and k[3] == "at the first price")
    show("1 - 5 c deeper, small markets, by sport", lambda k: k[1], lambda k: k[2] in small and k[3] in ("1 - 2 c deeper", "3 - 5 c"))
