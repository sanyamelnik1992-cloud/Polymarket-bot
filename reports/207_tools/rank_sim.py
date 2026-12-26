"""When there are not enough places: which share of the income stays when the places go to the busiest markets (the live rule), and which when they go by the kind of market first. python rank_sim.py [FILES] """
import collections, glob, pickle, sys, time, numpy as np
IDX = {"top": 7, "mid": 8, "cheap": 9}
def load(fs): 
    PL, B = [], []
    for f in fs: a, b = pickle.load(open(f, "rb")); PL += a; B += b
    PL.sort(key=lambda x: x[0]); return PL, B
def table(PL, B, lad):
    """income per place against the mean by sport x kind x volume"""
    j = IDX[lad]; VB = (0, 1000, 10000, 1e9); K = lambda x: (x[2], "half" if x[5] and x[2] == "soccer+rest" else "winner" if "moneyline" in x[4] else "exact" if "exact" in x[4] else "other")
    P, G, N = collections.Counter(), collections.Counter(), collections.Counter()
    for x in PL:
        if x[j]: P[K(x), int(np.searchsorted(VB, x[6], "right"))] += x[j]
    for x in B:
        if x[7] == lad: k = (K(x), int(np.searchsorted(VB, x[6], "right"))); G[k] += x[10]; N[k] += 1
    tp, ti = sum(P.values()), sum(G.values()); print(f"\n{lad}: income {ti:+.0f}; per place against the mean, by volume so far 0-1k | 1-10k | 10k+")
    for k in sorted({k for k, _ in P}): print(f"   {k[0]:12s} {k[1]:7s}", " | ".join(f"{(G[k, v] / ti) / (P[k, v] / tp) if P[k, v] else 0:6.1f} ({P[k, v] / tp:5.1%} places, {N[k, v]:4d} buys)" for v in (1, 2, 3)))
def soc(x): return x[2] == "soccer+rest"
KEYS = {"volume (live)": lambda x: (0, x[6]), "first-half first": lambda x: (soc(x) and x[5], x[6]),
        "first half, winner, rest": lambda x: (2 if soc(x) and x[5] else 1 if soc(x) and "moneyline" in x[4] and x[6] >= 300 else 0, x[6]),
        "the same, other sports first": lambda x: (3 if not soc(x) else 2 if x[5] else 1 if "moneyline" in x[4] and x[6] >= 300 else 0, x[6]),
        "first half, others, winner, rest": lambda x: (3 if soc(x) and x[5] else 2 if not soc(x) else 1 if "moneyline" in x[4] and x[6] >= 300 else 0, x[6])}
def sim(PL, B, lad, key, caps, when):
    j = IDX[lad]; T = np.array([x[0] for x in PL]); Kp = [key(x) for x in PL]; A = np.array([k[0] * 1e9 + k[1] for k in Kp], float); C = np.array([x[j] for x in PL], float); CID = np.array([hash(x[1]) for x in PL]); r = collections.defaultdict(lambda: [0., 0.]); tot = [0., 0.]; want = []
    for x in B:
        if x[7] != lad or not when(x[0]): continue
        a, b = np.searchsorted(T, x[0] - 600, "right"), np.searchsorted(T, x[0], "right"); k = key(x); me = k[0] * 1e9 + k[1]; m = (A[a:b] > me) & (CID[a:b] != hash(x[1])); rank = C[a:b][m].sum(); want.append(C[a:b].sum()); tot[0] += x[10]; tot[1] += x[10] if x[12] else 0
        for n in caps:
            if rank < n: r[n][0] += x[10]; r[n][1] += x[10] if x[12] else 0
    return tot, r, want
if __name__ == "__main__":
    fs = sys.argv[1:] or sorted(glob.glob("places/w*.pkl")); PL, B = load(fs)
    for lad in ("top", "mid", "cheap"): table(PL, B, lad)
    sat = lambda t: time.gmtime(t).tm_wday == 5 and 14 <= time.gmtime(t).tm_hour < 18
    for lad, caps in (("top", (250, 500, 1000, 2000, 4000)), ("mid", (250, 500, 1000, 2000, 3000)), ("cheap", (500, 1000, 2500, 5000, 10000))):
        for nm, when in (("Saturday 14 - 18 UTC", sat), ("all days", lambda t: True)):
            print(f"\n{lad}, {nm}: share of the income (every order / first) that stays with so many places")
            for k, key in KEYS.items():
                tot, r, want = sim(PL, B, lad, key, caps, when); print(f"   {k:34s}", "  ".join(f"{n}: {r[n][0] / tot[0]:4.0%}/{r[n][1] / tot[1]:4.0%}" for n in caps), f"  of {tot[0]:+.0f}/{tot[1]:+.0f}, wanted then median {np.median(want):.0f}, 90 % {np.quantile(want, .9):.0f}")
