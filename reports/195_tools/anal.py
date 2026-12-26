"""What the fills of some wallets earned: by the depth under the first price, the time from the start, the price, the sort of market. python who2/anal.py NAME"""
import collections, math, pickle, sys, time
import numpy as np
D = pickle.load(open(f"who2/ctx_{sys.argv[1]}.pkl", "rb")); M = D["meta"]; TG = set(D["tags"]) if len(sys.argv) < 3 else set(sys.argv[2:]); F = []
for c, tx in D["tx"].items():
    m = M.get(c)
    if not m: continue
    for h, rs in tx.items():
        for x in {(*r,) for r in rs if r[5] in TG}:
            s = x[1]; mine = [(r[3] if r[1] == s else round(1 - r[3], 5), r[4], r[5]) for r in rs if ((r[2] == "BUY") == (r[1] == s))]     # everybody who ends up long side s
            opp = [r for r in rs if not ((r[2] == "BUY") == (r[1] == s))]
            first = max(p for p, *_ in mine); F.append(dict(c=c, ev=m["ev"], t=x[0], s=s, p=x[3], q=x[4], w=x[5], first=first, deep=first - x[3], size=sum(q for _, q, _ in mine), n=len(mine), pay=m["pay"][s] if m["pay"] else None, rel=(x[0] - m["start"]) / 60 if m["start"] else None, typ=m["typ"], vol=m["vol"], hold=m["hold"], sp=(m["ev"] or m["slug"]).split("-")[0], rate=m["rate"], tick=m["tick"], closed=m["closed"], buy=x[2] == "BUY", rows=len(rs)))
print(len(F), "fills;", sum(f["buy"] for f in F), "buys"); V = [f for f in F if f["pay"] is not None and f["buy"]]; days = (max(f["t"] for f in F) - min(f["t"] for f in F)) / 86400
def line(v):
    q, c, g = sum(f["q"] for f in v), sum(f["q"] * f["p"] for f in v), [f["q"] * (f["pay"] - f["p"]) for f in v]; E = collections.defaultdict(float)
    for f, x in zip(v, g): E[f["ev"]] += x
    e = np.array(list(E.values())); return f"{len(v):5d} fills {len(E):4d} events ${c / days:6.0f} a day -> {sum(g) / days:+7.1f}  {100 * sum(g) / q:+6.2f} c a share {sum(g) / c:+6.1%} t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}"
print("all                  ", line(V))
def by(name, key, n=12, m=15):
    G = collections.defaultdict(list)
    for f in V: G[key(f)].append(f)
    print(name)
    for k, v in sorted(G.items(), key=lambda z: -len(z[1]) if n else str(z[0]))[:n or 99]:
        if len(v) >= m: print(f"   {str(k)[:26]:26s}", line(v))
cut = lambda x, bs, nm=lambda a, b: f"{a:g} .. {b:g}": next((nm(a, b) for a, b in zip(bs, bs[1:]) if a <= x < b), "?")
by("cents under the first price of the order", lambda f: cut(100 * f["deep"] + 1e-6, (0, .5, 1.5, 2.5, 4.5, 8.5, 15.5, 100)), 0)
by("minutes from the start", lambda f: "no start" if f["rel"] is None else cut(f["rel"], (-1e6, -1440, -180, -30, 0, 30, 60, 120, 1e6)), 0)
by("price", lambda f: cut(f["p"], (0, .05, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1)), 0)
by("sport", lambda f: f["sp"], 14); by("market", lambda f: f["typ"], 12); by("size of the whole order, shares", lambda f: cut(f["size"], (0, 5, 10.5, 25, 50, 100, 300, 1000, 1e9)), 0)
by("volume of the market in the end", lambda f: cut(f["vol"], (0, 1e3, 5e3, 2e4, 1e5, 1e6, 1e12)), 0); by("hold", lambda f: (f["hold"], f["rate"]), 6)
P = collections.defaultdict(lambda: np.zeros(4))
for f in V: P[f["w"], f["c"]][[f["s"], 2 + f["s"]]] += (f["q"], f["q"] * f["p"])
b = sum(min(x[0], x[1]) for x in P.values()); c = sum(min(x[0], x[1]) * (x[2] / x[0] + x[3] / x[1]) for x in P.values() if x[0] and x[1]); tot = sum(x[0] + x[1] for x in P.values()); print(f"both sides: {2 * b / tot:.0%} of the shares are pairs, a pair costs {c / b:.4f} on average" if b else "no pairs"); pickle.dump(F, open(f"who2/F_{sys.argv[1]}.pkl", "wb"))
