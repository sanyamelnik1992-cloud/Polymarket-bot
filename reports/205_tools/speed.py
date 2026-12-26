"""How stale were the bids of a robot when they were hit: the best first price of all orders in the seconds before against its own price. python who2/speed.py NAME"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools"]
import collections, glob, math, pickle
import numpy as np
F = [f for f in pickle.load(open(f"who2/F_{sys.argv[1]}.pkl", "rb")) if f["pay"] is not None and f["buy"] and f["hold"] and f["rel"] is not None and f["rel"] >= 0]; need = {f["c"] for f in F}; A = {}
for g in glob.glob("games/w4[789]/orders/*.pkl") + glob.glob("games/w5*/orders/*.pkl"):
    for c, (z, lv) in pickle.load(open(g, "rb")).items():
        if c in need and (c not in A or len(z) > len(A[c])): A[c] = z
def line(v):
    if len(v) < 8: return f"{len(v):5d}"
    c, g = sum(f["q"] * f["p"] for f in v), [f["q"] * (f["pay"] - f["p"]) for f in v]; E = collections.defaultdict(float)
    for f, x in zip(v, g): E[f["ev"]] += x
    e = np.array(list(E.values())); return f"{len(v):5d} fills ${c:7.0f} -> {sum(g):+7.0f} {sum(g) / c:+6.1%} t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}"
G = collections.defaultdict(list); n = 0
for f in F:
    z = A.get(f["c"])
    if z is None: n += 1; continue
    down = (z[:, 1] < .5) == (f["s"] == 0); t = z[:, 0]; first = z[:, 2] if f["s"] == 0 else 1 - z[:, 2]
    m = down & (t <= f["t"]) & (t >= f["t"] - 3); same = down & (t == f["t"]); r3 = max(first[m].max() if m.any() else 0, f["first"]); r0 = max(first[same].max() if same.any() else 0, f["first"])
    d = "at the price" if f["deep"] < .025 else "2.5 - 8.5 c deep" if f["deep"] < .085 else "deeper"
    k = "first order of the fall" if r3 - f["first"] < .02 else "a later order, price fell in the same second" if r0 - f["first"] >= .02 else "a later order, price fell 1 - 3 s before"
    G[d, k].append(f); G["all", k].append(f)
print(len(F), "fills in games with the hold,", n, "without the tape")
for k in sorted(G): print(f"  {k[0]:18s} {k[1]:46s} {line(G[k])}")
