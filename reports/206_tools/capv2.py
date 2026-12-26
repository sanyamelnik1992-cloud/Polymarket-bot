"""Does the FINAL volume of a market, which a bot cannot know, make the tests of the three ladders too good? The same ladders with the final volume and with the volume traded so far. python capv2.py"""
import pickle, collections, math, numpy as np
X = pickle.load(open("capv.pkl", "rb"))
CH, MI, TO = {.06: 10., .03: 8., .02: 6.}, {.20: 5., .12: 5.}, {.60: 3., .50: 2.5, .40: 2., .30: 1.5}
OTHER = ("ufc", "boxing", "zuffa", "mlb", "nba"); TOPOUT = ("nhl", "nfl")
import importlib.util, sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools"]
from top2 import grp
def play(mode, rungs, cap, which, sp=None, notsp=OTHER, soccer=True):
    G = collections.defaultdict(dict); I = {}
    for x in X:
        name, p, t, got, pay, eid, s_, c, s, ref, closed, vol, bef, tot = x
        if name != mode or p not in rungs or (sp and s_ not in sp) or (not sp and s_ in notsp) or (vol if which == "final" else bef) >= cap: continue
        if not soccer and grp(s_) in ("soccer+rest", "nhl", "nfl"): continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, vol, bef)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, vol, bef = I[t, c, s]; used = cost = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; cost += q * p
        if used: P.append((t, cost, used * pay - cost, eid, vol, bef))
    return P
def show(P, days=109):
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, D = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values())); d = np.array(list(D.values())); return f"{len(P) / days:5.1f} purchases a day, ${c / days:5.0f} -> {g / days:+6.1f} ({g / c:+5.0%}), t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f}, days in plus {np.mean(d > 0):.0%}, worst {d.min():+.0f}"
if __name__ == "__main__":
    import sys
    print("top 60-30 without soccer, NHL, NFL")
    for which in ("final", "so far"): print(f"  volume {which:7s} under 100,000: {show(play('same', TO, 1e5, which, soccer=False))}")
    for cap2 in (3e4, 3e5, 1e6): print(f"     so far under {cap2:10,.0f}: {show(play('same', TO, cap2, 'so far', soccer=False))}")
    for sp in (("nba",), ("ufc", "boxing", "zuffa"), ("mlb",)):
        print("\n", sp)
        for name, r, cap in (("cheap", CH, 1e6), ("middle", MI, 1e5), ("top", TO, 1e5)):
            for which in ("final", "so far"): print(f"  {name:7s} {which:7s} under {cap:9,.0f}: {show(play('same', r, cap, which, sp=sp))}")
            print(f"  {name:7s} so far  under 10,000,000: {show(play('same', r, 1e7, 'so far', sp=sp))}")
