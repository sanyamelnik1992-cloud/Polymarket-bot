"""The three ladders together on one tape: what other rungs of the upper one would bring, and what they take from the middle one. python joint_an.py [autumn | FILE DAYS]"""
import collections, glob, math, pickle, random, sys, numpy as np
from joint import PR
IX = {p: i for i, p in enumerate(PR)}
CHEAP = dict(name="cheap", rungs={.06: 166, .03: 266, .02: 300}, line=lambda p: .40, cap=1e6, purse=60., stop=30., out=set(), cut=False)
MID = dict(name="mid", rungs={.20: 25, .12: 41}, line=lambda p: max(p + .30, .40), cap=1e5, purse=40., stop=15., out=set(), cut=False)
def top(rungs, soccer=True, out=("nhl", "nfl"), sh=5, low=None): return dict(name="top", rungs={p: sh for p in rungs}, line=lambda p: max(p + .20, .40), cap=1e5, purse=25., stop=15., out=set(out) | (set() if soccer else {"soccer+rest"}), cut=True, low=low or set())
def play(Z, bots, mode="every"):
    busy, P = {}, {b["name"]: [] for b in bots}; R = sorted(((p, n, b) for b in bots for p, n in b["rungs"].items()), key=lambda x: -x[0])
    for t, c, s, g, mi, half, ref, first, closed, bef, pay, eid, G in Z:
        r = first if mode == "first" else ref; used = 0.; end = g == "soccer+rest" and mi >= (35 if half else 90); acc = {}
        for p, n, b in R:
            if G[IX[p]] - used < 1 or g in b["out"] or bef >= b["cap"] or r < b["line"](p) - 1e-9 or (b["cut"] and end and p not in b.get("low", ())) or busy.get((c, s, p), 0) > t: continue
            q = min(n, G[IX[p]] - used); used += q; busy[c, s, p] = closed; a = acc.setdefault(b["name"], [0., 0.]); a[0] += q * p; a[1] += q * (pay - p)
        for k, (co, ga) in acc.items(): P[k].append((t, co, ga, eid, closed, g))
    return P
def st(P, days):
    if len(P) < 5: return f"{len(P):4d}"
    E, W, D = (collections.defaultdict(float) for _ in range(3))
    for x in P: E[x[3]] += x[2]; W[int(x[0] // 604800)] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values())); c, g = sum(x[1] for x in P), sum(x[2] for x in P)
    return f"${c / days:6.1f} -> {g / days:+6.1f} ({g / c:+4.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f} w {sum(v > 0 for v in W.values())}/{len(W)} worst day {min(D.values()):+4.0f}"
def life(P, purse, stop, days_all, share=1., keep=1., n=6, seed=5):
    """fortnights inside the limits: how often the loss limit ends the test, and the mean result"""
    rnd = random.Random(seed); T0 = P[0][0]; r = []
    for d in range(0, int(days_all) - 14, 2):
        for _ in range(n if share < 1 else 1):
            real, op, dead = 0., [], False
            for t, c, g, eid, closed, sp in P:
                if t < T0 + d * 86400: continue
                if t > T0 + (d + 14) * 86400: break
                if share < 1 and rnd.random() > share: continue
                for z in [z for z in op if z[0] <= t]: op.remove(z); real += z[2]
                if real <= -stop: dead = True; break
                if sum(z[1] for z in op) + c > purse: continue
                op.append((min(closed, t + 6 * 3600), c, g * keep if g > 0 else g))
            r.append((real + sum(z[2] for z in op), dead))
    return f"stop {np.mean([x[1] for x in r]):3.0%} {np.mean([x[0] for x in r]):+5.0f}"
SETS = {"now (60 50 40 30, no soccer)": top((.60, .50, .40, .30), soccer=False), "60 50 40 30": top((.60, .50, .40, .30)), "eight: 60 ... 25": top((.60, .55, .50, .45, .40, .35, .30, .25)),
        "50 45 40 35 30 25": top((.50, .45, .40, .35, .30, .25)), "45 40 35 30 25 17": top((.45, .40, .35, .30, .25, .17)), "40 35 30 25 17 15": top((.40, .35, .30, .25, .17, .15)),
        "40 35 30 25 15 10": top((.40, .35, .30, .25, .15, .10)), "35 30 25 17 15 10": top((.35, .30, .25, .17, .15, .10)), "40 30 25 15": top((.40, .30, .25, .15)), "35 25 15 8": top((.35, .25, .15, .08))}
if __name__ == "__main__":
    if len(sys.argv) > 2: Z, days = pickle.load(open(sys.argv[1], "rb")), float(sys.argv[2])
    else: Z, days = sorted((x for f in sorted(glob.glob("joint/w*.pkl")) for x in pickle.load(open(f, "rb"))), key=lambda x: x[0]), 109.
    for mode in ("every", "first"):
        print(f"\n== {mode}")
        for nm, tp in SETS.items():
            P = play(Z, (CHEAP, MID, tp), mode); s = sum(x[2] for k in P for x in P[k]) / days
            print(f"{nm:30s} top {st(P['top'], days)} | {life(P['top'], 25., 15., days)}, 60 % x0.7 {life(P['top'], 25., 15., days, .6, .7)} | mid {sum(x[2] for x in P['mid']) / days:+6.1f}, all three {s:+6.1f}")
