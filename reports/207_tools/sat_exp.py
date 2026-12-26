"""What a Saturday (and each hour of it) brought to the ladders in the autumn: first orders only. python sat_exp.py"""
import time, collections, numpy as np
import jump_an as A
Z = [x for x in A.Z if x[6] != "nba"]
for name, r, cap in (("cheap 6/3/2", A.CH, 1e6), ("middle 20/12", A.MI, 1e5), ("top (no soccer, nhl, nfl)", A.TO, 1e5)):
    P = A.play(Z if "top" not in name else [x for x in Z if A.grp(x[6]) != "soccer+rest" and x[6] not in ("nhl", "nfl")], "once", r, cap); D = collections.defaultdict(list); H = collections.Counter(); HG = collections.Counter()
    for x in P:
        g = time.gmtime(x[0]); D[time.strftime("%a", g), time.strftime("%m-%d", g)].append(x)
        if g.tm_wday == 5: H[g.tm_hour] += 1; HG[g.tm_hour] += x[2]
    days = {d for d in D}; print(name, "purchases a day:", {w: round(np.mean([len(v) for k, v in D.items() if k[0] == w]), 1) for w in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")})
    S = sorted((k[1], len(v), round(sum(x[1] for x in v)), round(sum(x[2] for x in v)), sum(x[2] > 0 for x in v)) for k, v in D.items() if k[0] == "Sat"); print("   Saturdays (date, purchases, $ in, income, won):", S)
    n = len(S); print("   by hour UTC on a Saturday:", {h: round(H[h] / n, 1) for h in range(24)})
