"""NBA: sides that one basket can end for good (Under, No of a count) against all the others. Every late sale counted. python nba1.py"""
import pickle, collections, math, json, glob, sys, numpy as np
from capx2 import X, TYPE, CH, MI, TO
SLUG = {m[0]: m[1] for f in glob.glob("games/w*.json") for e in json.load(open(f)) for m in e[5]}
def ends(slug, s): return s == 1 and any(k in slug for k in ("total", "points", "rebounds", "assists", "threes", "steals", "blocks", "double", "first-", "to-score", "anytime"))
def play(mode, rungs, sp, side, maxvol=1e6):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, s_, c, s, ref, closed, vol in X:
        if name == mode and s_ in sp and vol < maxvol and p in rungs and (side is None or ends(SLUG.get(c, ""), s) == side): G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, ref)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, ref = I[t, c, s]; used = cost = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; cost += q * p
        if used: P.append((t, cost, used * pay - cost, eid, SLUG.get(c, ""), s, TYPE.get(c), ref, (closed - t) / 60))
    return P
def show(P):
    if len(P) < 8: return f"{len(P)}"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; W[int(x[0] // 604800)] += x[2]
    e = np.array(list(E.values())); top5 = sum(sorted((x[2] for x in P), reverse=True)[:5]); return f"{len(P):4d} ${c:5.0f} {g:+6.0f} {g / c:+5.0%} t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f} wk {sum(v > 0 for v in W.values())}/{len(W)}, no best five {g - top5:+5.0f}, won {np.mean([x[2] > 0 for x in P]):.0%}"
if __name__ == "__main__" and "nba1" in sys.argv[0]:
    ev = {e[1]: e[0] for f in glob.glob("games/w*.json") for e in json.load(open(f)) if e[0].startswith("nba-")}; days = {s[-10:] for s in ev.values()}; print(len(ev), "NBA games,", len(days), "days with games")
    for side, name in ((False, "sides nobody can end at once"), (True, "sides one basket ends")):
        print("\n" + name)
        for n, r in (("cheap", CH), ("mid", MI), ("top", TO)):
            for m in ("once", "same", "+1 s"): print(f"  {n:6s} {m:5s} {show(play(m, r, ('nba',), side))}")
    P = play("same", CH, ("nba",), False); print("\ncheap, open sides, by kind"); 
    for ty, _ in collections.Counter(x[6] for x in P).most_common(12): print(f"  {str(ty):28s} {show([x for x in P if x[6] == ty])}")
    print("by minutes to the close of the market"); 
    for a, b in ((0, 10), (10, 30), (30, 60), (60, 120), (120, 9999)): print(f"  {a:4d} - {b:<4d} {show([x for x in P if a <= x[8] < b])}")
