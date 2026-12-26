"""Who earned with bids that deep orders ran into during games. Only hash tags are printed. python who2/who.py w47 w48 ..."""
import collections, json, math, pickle, sys
import numpy as np
W = collections.defaultdict(lambda: collections.defaultdict(list)); days = 7 * len(sys.argv[1:]); tot = np.zeros(2); nsw = 0
for w in sys.argv[1:]:
    D = pickle.load(open(f"who2/mk_{w}.pkl", "rb")); X = [r for r in pickle.load(open(f"rel_{w}.pkl", "rb")) if r["deep"] >= .15 - 1e-9 and r["sp"] != "nba"]; nsw += len(X)
    for r in X:
        if r["pay"] is None: continue
        rows = [x for x in D["rows"].get(r["cid"], []) if r["t"] - 1 <= x[0] <= r["t"] + 1]; tx = collections.defaultdict(list)
        for x in rows: tx[x[5]].append(x)
        for q in tx.values():
            lv = []
            for x in q:
                own = x[1] == r["s"]; p = x[3] if own else round(1 - x[3], 4); buys = (x[2] == "BUY") == own      # who ends up long our side: buys it, or sells the other one
                lv.append((p, x[4], x[6], buys, x[7]))
            mk = [z for z in lv if z[3]]; first = r["first"]
            if len(lv) < 2 or min(z[0] for z in mk or [(1,)]) > first - .15 + 1e-6: continue
            for p, n, tg, _, a in mk:
                if p <= first - .15 + 1e-6: W[tg][(r["cid"], r["t"], r["s"])].append((p, n, first, r["pay"], r["sp"], r["eid"], w))
def row(v):
    c = sum(p * n for z in v.values() for p, n, *_ in z); g = {k: sum(n * (z0[3] - p) for p, n, *z0 in [(x[0], x[1], x[2], x[3], x[3]) for x in z]) for k, z in v.items()}
    return c, g
R = []
for tg, v in W.items():
    c = sum(x[0] * x[1] for z in v.values() for x in z); G = [sum(x[1] * (x[3] - x[0]) for x in z) for z in v.values()]; P = [x[0] for z in v.values() for x in z]; Q = [sum(x[0] * x[1] for x in z) for z in v.values()]; dd = [x[2] - x[0] for z in v.values() for x in z]
    R.append((sum(G), tg, len(v), c, np.median(P), np.quantile(P, .1), np.quantile(P, .9), np.median(Q), max(Q), np.median(dd), np.mean([g > 0 for g in G]), sorted(G)[-1], collections.Counter(z[0][4] for z in v.values()).most_common(4)))
R.sort(reverse=True); print(f"{days} days, {nsw} deep orders; at 15 c and more under the first price {len(R)} wallets bought for ${sum(r[3] for r in R) / days:.0f} a day -> {sum(r[0] for r in R) / days:+.0f}")
print("wallet  orders   paid     gain a day   % | price median (10-90 %) | c under the first price | $ an order median / most | won | best one | sports")
for r in R[:30]: print(f"{r[1]} {r[2]:5d} ${r[3] / days:6.1f} {r[0] / days:+8.1f} {r[0] / r[3]:+7.0%} | {r[4]:.3f} ({r[5]:.3f}-{r[6]:.3f}) | {100 * r[9]:3.0f} | ${r[7]:6.1f} / {r[8]:6.0f} | {r[10]:3.0%} | {r[11]:+6.0f} | " + " ".join(f"{k}{n}" for k, n in r[12]))
print("the most frequent ones")
for r in sorted(R, key=lambda r: -r[2])[:20]: print(f"{r[1]} {r[2]:5d} ${r[3] / days:6.1f} {r[0] / days:+8.1f} {r[0] / r[3]:+7.0%} | {r[4]:.3f} ({r[5]:.3f}-{r[6]:.3f}) | {100 * r[9]:3.0f} | ${r[7]:6.1f} / {r[8]:6.0f} | {r[10]:3.0%} | {r[11]:+6.0f} | " + " ".join(f"{k}{n}" for k, n in r[12]))
pickle.dump({k: dict(v) for k, v in W.items()}, open("who2/W.pkl", "wb"))
