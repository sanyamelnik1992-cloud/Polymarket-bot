"""How much one goal can put into the upper ladder: cost and result of all purchases of one game within a minute, and of one game. python burst.py"""
import collections, glob, pickle, numpy as np
from joint_an import play, top, CHEAP, MID
Z = sorted((x for f in sorted(glob.glob("joint/w*.pkl")) for x in pickle.load(open(f, "rb"))), key=lambda x: x[0])
for nm, soccer in (("today's rule, no soccer", False), ("with soccer before the end game", True)):
    P = play(Z, (CHEAP, MID, top((.60, .50, .40, .30), soccer=soccer)))["top"]
    if soccer: P = [x for x in P if x[5] == "soccer+rest"]
    M, E = collections.defaultdict(lambda: [0., 0., 0]), collections.defaultdict(lambda: [0., 0., 0])
    for t, c, g, eid, closed, sp in P:
        for k, D in (((eid, int(t // 60)), M), (eid, E)): D[k][0] += c; D[k][1] += g; D[k][2] += 1
    for n2, D in (("one game, one minute", M), ("one game", E)):
        c = np.array([v[0] for v in D.values()]); g = np.array([v[1] for v in D.values()]); k = np.array([v[2] for v in D.values()])
        print(f"{nm:32s} {n2:22s} {len(c):5d} | cost median {np.median(c):5.2f}, 90 % {np.quantile(c, .9):5.2f}, 99 % {np.quantile(c, .99):5.2f}, max {c.max():5.2f} | over $25 {np.mean(c > 25):5.2%} | worst results {np.round(np.sort(g)[:6], 1)} | market sides max {k.max()}, > 4: {np.mean(k > 4):.1%}")
