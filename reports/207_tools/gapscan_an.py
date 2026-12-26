"""python gapscan_an.py: return a share of money by price and distance, soccer before the end game, five shares"""
import pickle, collections, math, numpy as np
Z = pickle.load(open("gapscan.pkl", "rb")); DAYS = 109
def play(ps, g, mode="every", cap=1e5, sh=5, usd=0., Z=Z):
    """bids at the prices `ps`, each `g` under the best bid"""
    G = collections.defaultdict(dict); I = {}
    for p, t, got, pay, eid, c, s, ref, first, closed, bef, w in Z:
        if p not in ps or bef >= cap or (first if mode == "first" else ref) < p + g - 1e-9: continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, w)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, w = I[t, c, s]; used = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(usd / p + 1e-9)) if usd else sh, d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; P.append((t, q * p, q * (pay - p), eid, w, p))
    return P
def st(P):
    if len(P) < 12: return None
    E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; W[x[4]] += x[2]
    e = np.array(list(E.values())); c, g = sum(x[1] for x in P), sum(x[2] for x in P)
    return len(P), c / DAYS, g / DAYS, g / c, e.sum() / math.sqrt((e ** 2).sum()), sum(v > 0 for v in W.values()), len(W)
if __name__ == "__main__":
    GS = (.06, .08, .10, .12, .15, .20, .25, .30)
    for mode in ("every", "first"):
        print(f"\n== {mode}: return a dollar (t) [$ a day] by price (rows) and distance (columns), 5 shares, before the end game"); print("       " + "".join(f"{g:>20.2f}" for g in GS))
        for p in [round(.05 * k, 2) for k in range(2, 18)]:
            r = [st(play({p}, g, mode)) for g in GS]
            print(f"  {p:.2f} " + "".join(f"{'-':>20s}" if x is None else f"{x[3]:+7.0%} ({x[4]:+4.1f}) [{x[2]:4.1f}]" for x in r))
    for g in GS:
        for nm, ps in (("60 50 40 30", {.6, .5, .4, .3}), ("80 ... 20 every 10", {.8, .7, .6, .5, .4, .3, .2}), ("80 ... 10 every 5", {round(.05 * k, 2) for k in range(2, 17)})):
            a, b = st(play(ps, g)), st(play(ps, g, "first")); print(f"gap {g:.2f} {nm:20s} every {a[0]:5d} ${a[1]:6.2f} -> {a[2]:+6.2f} ({a[3]:+4.0%}) t {a[4]:+5.1f} weeks {a[5]}/{a[6]} | first {b[0]:5d} ${b[1]:6.2f} -> {b[2]:+6.2f} ({b[3]:+4.0%}) t {b[4]:+5.1f} weeks {b[5]}/{b[6]}")
