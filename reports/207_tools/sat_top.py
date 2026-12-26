"""A usual Saturday of the upper ladder with soccer before the end game. python sat_top.py"""
import collections, glob, pickle, time, numpy as np
from joint_an import play, top, CHEAP, MID
Z = sorted((x for f in sorted(glob.glob("joint/w*.pkl")) for x in pickle.load(open(f, "rb"))), key=lambda x: x[0])
for mode in ("every", "first"):
    P = [x for x in play(Z, (CHEAP, MID, top((.60, .50, .40, .30))), mode)["top"] if x[5] == "soccer+rest"]; D = collections.defaultdict(list)
    for x in P: D[int(x[0] // 86400)].append(x)
    S = [D[d] for d in sorted(D) if time.gmtime(d * 86400).tm_wday == 5]; n = [len(v) for v in S]; g = [sum(x[2] for x in v) for v in S]; c = [sum(x[1] for x in v) for v in S]
    print(f"{mode}: {len(S)} Saturdays, purchases median {np.median(n):.0f} ({min(n)}-{max(n)}), cost {np.median(c):.0f}, result median {np.median(g):+.0f} mean {np.mean(g):+.0f}, in plus {np.mean([x > 0 for x in g]):.0%}, worst {min(g):+.0f}; in the last five", [round(x) for x in g[-5:]])
    H = collections.Counter(time.gmtime(x[0]).tm_hour for v in S for x in v); print("   by hour UTC", dict(sorted(H.items())))
