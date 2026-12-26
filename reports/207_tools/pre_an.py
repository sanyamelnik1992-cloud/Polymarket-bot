"""python pre_an.py : dear bids before the games: held against sold by an offer"""
import pickle, collections, math, numpy as np
from top2 import grp
Z = pickle.load(open("pre.pkl", "rb")); print(len(Z), collections.Counter((x[0], x[1]) for x in Z).most_common(20)); DAYS = 109
def play(X, mode, rungs, cap=1e5, sale=True, hours=48.):
    G = collections.defaultdict(dict); I = {}
    for x in X:
        if x[0] == mode and x[1] in rungs and x[11] < cap and x[13] - x[2] <= hours * 3600: k = (x[2], x[7], x[8]); G[k][x[1]] = max(x[3], G[k].get(x[1], 0.)); I[k] = x
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        x = I[t, c, s]; used = cost = 0.; R_ = []
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            used += q; cost += q * p; R_.append(p)
        if not used: continue
        left, back, end = used, 0., x[10]
        if sale:
            for dt, bp, bq in x[14]:
                k = min(left, bq); back += k * (bp - .01); left -= k
                if left < .01: end = t + dt; break
        for p in R_: busy[c, s, p] = end
        P.append((t, cost, back + left * x[4] - cost, x[5], x[6], x[9], x[12], end - t, x[13] - t))
    return P
def line(P):
    if len(P) < 4: return f"{len(P)} purchases"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W, D = (collections.defaultdict(float) for _ in range(3))
    for x in P: E[x[3]] += x[2]; W[int(x[0] // 604800)] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values())); top = sum(sorted((x[2] for x in P), reverse=True)[:5])
    return f"{len(P) / DAYS:5.1f} a day ${c / DAYS:6.1f} -> {g / DAYS:+6.2f} ({g / c:+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}, won {np.mean([x[2] > 0 for x in P]):.0%}, no best five {(g - top) / DAYS:+6.2f}, weeks {sum(v > 0 for v in W.values())}/{len(W)}, worst day {min(D.values()):+.0f}, median time held {np.median([x[7] for x in P]) / 60:.0f} min"
TO, MI, GA = {.60: 3., .50: 2.5, .40: 2., .30: 1.5}, {.20: 5., .12: 5.}, {.06: 10., .03: 10.}
if __name__ == "__main__":
    for name, r in (("60-30 c, 5 shares", TO), ("60-30 c, $5 each", {p: 5. for p in TO}), ("20 / 12 c, $5", MI), ("6 / 3 c, $10", GA)):
        for mode in ("once", "same"):
            for sale in (False, True): print(f"{name:18s} {'first' if mode == 'once' else 'every'} {'offer' if sale else 'held '} {line(play(Z, mode, r, sale=sale))}")
    print("by price, $5, every order, offer"); [print(f"   {p:.2f} {line(play(Z, 'same', {p: 5.}))}") for p in (.03, .06, .12, .20, .30, .40, .50, .60)]
    print("by hours before the start, 60-30 c 5 shares, every order, offer"); P = play(Z, "same", TO); [print(f"   {a:>4g} - {b:<4g} h {line([x for x in P if a * 3600 <= x[8] < b * 3600])}") for a, b in ((0, .25), (.25, 1), (1, 3), (3, 12), (12, 48))]
    print("by sport"); [print(f"   {g:14s} {line([x for x in P if grp(x[4]) == g])}") for g, _ in collections.Counter(grp(x[4]) for x in P).most_common(9)]
