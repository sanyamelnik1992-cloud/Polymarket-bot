"""Upper ladder, soccer before the end game: income and places by the shares traded so far, first-half markets and the rest. python half_vol.py"""
import collections, glob, pickle, numpy as np
VB = (0, 100, 200, 500, 1000, 2000, 5000, 1e9)
for nm, fs in (("autumn", sorted(glob.glob("places/w*.pkl"))), ("August", ["places/aug_soccer.pkl"]), ("June - July", ["places/jun_soccer.pkl"])):
    P, G, N = collections.Counter(), collections.Counter(), collections.Counter()
    for f in fs:
        PL, B = pickle.load(open(f, "rb"))
        for x in PL:
            if x[2] == "soccer+rest" and x[7] and "exact" not in x[4]: P[x[5], int(np.searchsorted(VB, x[6], "right"))] += x[7]
        for x in B:
            if x[2] == "soccer+rest" and x[7] == "top" and "exact" not in x[4]: k = (x[5], int(np.searchsorted(VB, x[6], "right"))); G[k] += x[10]; N[k] += 1
    tp, tg = sum(P.values()), sum(G.values()); print(nm, "shares traded so far:", " | ".join(f"{a:g}-{b:g}" for a, b in zip(VB, VB[1:])))
    for h in (True, False): print("   first half" if h else "   the rest  ", " | ".join(f"places {P[h, i] / tp:5.1%} income {G[h, i] / tg:5.1%} ({N[h, i]})" for i in range(1, len(VB))))
