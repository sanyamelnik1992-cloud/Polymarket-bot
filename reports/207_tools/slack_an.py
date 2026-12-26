import pickle, collections, math, sys, numpy as np
from top2 import grp
Z = pickle.load(open(sys.argv[1] if len(sys.argv) > 1 else "slack.pkl", "rb")); DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 109
USD = {.06: 10., .03: 8., .02: 6.}
def play(X, rungs, L, usd=USD, modes="SW"):
    """bids of `rungs`, each pulled when its side was sold under L[p]; one purchase a rung, side and market until the end"""
    G = collections.defaultdict(dict); I = {}
    for x in X:
        if x[0] in rungs and x[9] >= L[x[0]] - 1e-9 and x[10] in modes and x[8] <= .985: k = (x[1], x[6], x[7]); G[k][x[0]] = max(x[2], G[k].get(x[0], 0.)); I[k] = x
    busy, P = set(), []
    for (t, c, s), d in sorted(G.items()):
        x = I[t, c, s]; used = 0.
        for p in sorted(d, reverse=True):
            if (c, s, p) in busy: continue
            q = min(max(5, math.floor(usd[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy.add((c, s, p)); used += q; P.append((t, q * p, q * (x[3] - p), x[4], x[5], p, x[9], x[10]))
    return P
def line(P):
    if len(P) < 4: return f"{len(P)} purchases"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W, D = (collections.defaultdict(float) for _ in range(3))
    for x in P: E[x[3]] += x[2]; W[int(x[0] // 604800)] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values())); top = sum(sorted((x[2] for x in P), reverse=True)[:5])
    return f"{len(P) / DAYS:5.1f} a day ${c / DAYS:6.1f} -> {g / DAYS:+7.1f} ({g / c:+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}, no best five {(g - top) / DAYS:+6.1f}, weeks {sum(v > 0 for v in W.values())}/{len(W)}, worst day {min(D.values()):+.0f}"
if __name__ == "__main__":
    BANDS = [(.38, 1.), (.28, .38), (.20, .28), (.14, .20), (.10, .14), (.07, .10), (.0, .07)]
    for p in (.06, .03, .02):
        print(f"--- a bid at {p:.2f}, ${USD[p]:g}: purchases by the lowest price of the side since it was at 40 c")
        for a, b in BANDS:
            if b <= p + .01: continue
            Y = [x for x in Z if x[0] == p and a <= x[9] < b and x[8] <= .985]
            for modes in ("S", "SW"): print(f"   {a:.2f} - {b:.2f} {'first' if modes == 'S' else 'every'} {line(play(Y, (p,), {p: 0.}, modes=modes))}")
    print("the ladder 6 / 3 / 2 with pull lines"); 
    for name, L in (("38 / 38 / 38 (until 26 Dec)", (.38, .38, .38)), ("28 / 28 / 28 (live)", (.28, .28, .28)), ("28 / 20 / 20", (.28, .20, .20)), ("28 / 14 / 14", (.28, .14, .14)), ("28 / 10 / 10", (.28, .10, .10)), ("28 / 7 / 5", (.28, .07, .05)), ("20 / 10 / 10", (.20, .10, .10)), ("14 / 7 / 5", (.14, .07, .05))):
        Lm = dict(zip((.06, .03, .02), L)); print(f"   {name:28s} first {line(play(Z, tuple(USD), Lm, modes='S'))}"); print(f"   {'':28s} every {line(play(Z, tuple(USD), Lm))}")
