"""Middle and upper ladder by the shares traded so far, every order of the second counted: are the busier markets (above 100 000) worth it? python vol_bins.py JOINT.pkl..."""
import sys, math, pickle, collections, numpy as np
PR = (.60, .55, .50, .45, .40, .35, .30, .25, .20, .17, .15, .12, .10, .08, .06, .03, .02); LAD = {"mid": ((.20, 5., .50), (.12, 5., .42)), "top": ((.60, 3., .80), (.50, 2.5, .70), (.40, 2., .60), (.30, 1.5, .50))}
Z = sorted((x for f in sys.argv[1:] for x in pickle.load(open(f, "rb"))), key=lambda x: x[0]); days = len({int(x[0] // 86400) for x in Z})
B = ((0, 1e4), (1e4, 3e4), (3e4, 1e5), (1e5, 2e5), (2e5, 5e5), (5e5, 1e9))
for lad, RU in LAD.items():
    for sp in ("soccer+rest", "esports", "other"):
        P = []; busy = {}
        for x in Z:
            if (x[3] if x[3] in ("soccer+rest", "esports") else "other") != sp or x[3] in (("nhl", "nfl") if lad == "top" else ()) or x[6] > .985: continue
            used = 0.
            for p, usd, lo in RU:
                if x[6] < lo - 1e-9 or busy.get((x[1], x[2], p), 0) > x[0]: continue
                k = min(max(5, math.floor(usd / p + 1e-9)), x[12][PR.index(p)] - used)
                if k < 1: continue
                used += k; busy[x[1], x[2], p] = x[8]; P.append((x[9], k * p, k * (x[10] - p), x[11], x[7] >= lo - 1e-9, x[0]))
        print(f"{lad} {sp}")
        for a, b in B:
            z = [r for r in P if a <= r[0] < b]
            if len(z) < 5: continue
            E = collections.defaultdict(float)
            for r in z: E[r[3]] += r[2]
            e = np.array(list(E.values())); c = sum(r[1] for r in z); f = [r for r in z if r[4]]; cf = sum(r[1] for r in f) or 1
            print(f"   {a / 1e3:5.0f}-{b / 1e3:<8.0f}k {len(z):5d} ${c / days:6.2f} -> {sum(r[2] for r in z) / days:+7.2f} a day ({sum(r[2] for r in z) / c:+5.0%}, t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}) | first {len(f):4d} ${cf / days:5.2f} -> {sum(r[2] for r in f) / days:+6.2f} ({sum(r[2] for r in f) / cf:+5.0%})")
