"""The upper ladder in soccer before the end game (90 / 35 minutes): by the shares traded so far, every order counted. From the saved purchases of places/*.pkl. python vol_cut.py"""
import collections, glob, math, pickle, numpy as np
S = (("autumn", sorted(glob.glob("places/w*.pkl")), 109), ("August", ["places/aug_soccer.pkl"], 28), ("June - July", ["places/jun_soccer.pkl"], 63))
B = ((0, 300), (300, 1e3), (1e3, 3e3), (3e3, 1e4), (1e4, 3e4), (3e4, 1e5))
for lad in ("top", "mid"):
    for nm, fs, days in S:
        P = [x for f in fs for x in pickle.load(open(f, "rb"))[1] if x[7] == lad and x[2] == "soccer+rest" and "exact" not in x[4] and (lad == "mid" or x[13] < (35 if x[5] else 90))]
        print(f"{lad} {nm}: {len(P)} purchases, ${sum(x[9] for x in P) / days:.2f} -> {sum(x[10] for x in P) / days:+.2f} a day")
        for a, b in B:
            z = [x for x in P if a <= x[6] < b]
            if len(z) < 5: continue
            E = collections.defaultdict(float)
            for x in z: E[x[11]] += x[10]
            e = np.array(list(E.values())); c = sum(x[9] for x in z); f = [x for x in z if x[12]]; cf = sum(x[9] for x in f) or 1
            print(f"   {a:6.0f}-{b:<7.0f} {len(z):5d} ${c / days:6.2f} -> {sum(x[10] for x in z) / days:+6.2f} ({sum(x[10] for x in z) / c:+5.0%}, t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}) | first {len(f):4d} ({sum(x[10] for x in f) / cf:+5.0%})")
