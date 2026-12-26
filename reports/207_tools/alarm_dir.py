"""Same-second purchases split by what a goal does to the side: "dead" = Under / No of both teams to score / No goal (a goal can only hurt it), "open" = the others. python alarm_dir.py JUMP.pkl DAYS LADDER..."""
import sys, collections, math, pickle, numpy as np
from top2 import grp
Z = pickle.load(open(sys.argv[1], "rb")); days = float(sys.argv[2]); LAD = {"cheap": ({.06: 10., .03: 8., .02: 6.}, 1e6), "mid": ({.20: 5., .12: 5.}, 1e5), "top": ({.60: 3., .50: 2.5, .40: 2., .30: 1.5}, 1e5)}
Z = [x for x in Z if grp(x[6]) == "soccer+rest" and x[6] not in ("ufc", "boxing", "zuffa", "mlb", "mma")]
def dead(ty, s): return s == 1 and ("total" in ty or "both_teams" in ty)
for lad in sys.argv[3:]:
    RU, cap = LAD[lad]
    for mode in ("once", "same"):
        X = sorted((x for x in Z if x[0] == mode and x[1] in RU and x[11] < cap), key=lambda x: x[2]); busy = {}; P = []
        for x in X:
            k = (x[7], x[8], x[1])
            if busy.get(k, 0) > x[2]: continue
            n = min(max(5, math.floor(RU[x[1]] / x[1] + 1e-9)), x[3])
            if n < 1: continue
            busy[k] = x[10]; ty = x[12]; P.append((x[14] == 0, "dead" if dead(ty, x[8]) else "win/draw" if ty in ("moneyline", "", "?") else "open", n * x[1], n * (x[4] - x[1]), x[5]))
        print(f"{lad} {'first orders' if mode == 'once' else 'every order '}")
        for j in (True, False):
            for d in ("dead", "win/draw", "open"):
                z = [r for r in P if r[0] == j and r[1] == d]
                if not z: continue
                E = collections.defaultdict(float)
                for r in z: E[r[4]] += r[3]
                e = np.array(list(E.values())); c = sum(r[2] for r in z); print(f"     {'jump same second' if j else 'no jump         '} {d:9s} {len(z):5d} ${c / days:6.2f} -> {sum(r[3] for r in z) / days:+7.2f} a day ({sum(r[3] for r in z) / c:+5.0%}, t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}, won {np.mean([r[3] > 0 for r in z]):3.0%})")
