import pickle, collections, math, json, glob, numpy as np
X = pickle.load(open("capx.pkl", "rb")); DAYS = 109
TYPE = {m[0]: m[8] for f in glob.glob("games/w*.json") for e in json.load(open(f)) for m in e[5]}
def play(mode, rungs, sp, maxvol, ty=None):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, s_, c, s, ref, closed, vol in X:
        if name == mode and s_ in sp and vol < maxvol and p in rungs and (ty is None or ty(TYPE.get(c))): G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed = I[t, c, s]; used = cost = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; cost += q * p
        if used: P.append((t, cost, used * pay - cost, eid, TYPE.get(c)))
    return P
def show(P):
    if len(P) < 8: return f"{len(P)}"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; W[int(x[0] // 604800)] += x[2]
    e = np.array(list(E.values())); return f"{len(P):4d} ${c:6.0f} {g:+7.0f} {g / c:+5.0%} t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f} weeks {sum(v > 0 for v in W.values())}/{len(W)}"
CH = {.06: 10., .03: 8., .02: 6.}; MI = {.20: 5., .12: 5.}; TO = {.60: 3., .50: 2.5, .40: 2., .30: 1.5}
if __name__ == "__main__":
    for sp in (("ufc",), ("boxing", "zuffa"), ("mlb",), ("nba",)):
        for mv in (1e5, 1e6, 2e7):
            print("\n", sp, f"markets under ${mv:,.0f}  (sums of 109 days)")
            for n, r in (("cheap", CH), ("mid", MI), ("top", TO)): print(f"   {n:6s}", " | ".join(f"{m}: {show(play(m, r, sp, mv))}" for m in ("once", "same", "+1 s")))
    print("\nufc by kind, all bids from 2 to 60 c, same second"); r = {**CH, **MI, **TO}; P = play("same", r, ("ufc",), 1e6)
    for ty, n in collections.Counter(x[4] for x in P).most_common(12): print(f"   {str(ty):30s} {show([x for x in P if x[4] == ty])}")
