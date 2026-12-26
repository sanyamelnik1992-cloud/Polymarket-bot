"""How many bids of the wallet have to go at once when a goal falls (or an esports map ends)? The exchange takes 120 cancels at once from a wallet and 80 a second after that. Every bid that is wanted stands (no shortage of places).
python pull_burst.py FROM TO FAM"""
import sys, calendar, time, re, collections, numpy as np
from pres import load, spells
from pres3 import volumes
a, b = (calendar.timegm(time.strptime("2026-12-26 " + x, "%Y-%m-%d %H:%M")) * 1000 for x in sys.argv[1:3]); fam = sys.argv[3].split(",")
M, Q = load(a, b, fam); B = b / 1000; V = volumes(); G = lambda s: (re.match(r"(.*?\d{4}-\d\d-\d\d)", s) or [s, s])[1]
L = {"cheap": [(p, .40, .28) for p in (.06, .03, .02)], "mid": [(.20, .50, .48), (.12, .42, .40)], "top": [(p, p + .20, p + .18) for p in (.60, .50, .40, .30)]}
TOP35 = set(); _g = collections.defaultdict(list)          # the upper ladder: at most 35 markets of a game, first-half markets with >= 100 shares first, then the busiest (Traps.first, max_event = 70)
for s in Q:
    if "exact" not in M[s][2]: _g[G(s)].append((0 if ("first-half" in s or "halftime" in s) and V.get(s, 0.) >= 100 else 1, -V.get(s, 0.), s))
for v_ in _g.values(): TOP35 |= {x[2] for x in sorted(v_)[:35]}
P = collections.defaultdict(list); N = collections.defaultdict(lambda: collections.Counter()); games = collections.Counter(G(s) for s in Q)
for s, q in Q.items():
    if "exact" in M[s][2] or len(q) < 2: continue
    v = V.get(s, 0.); end = M[s][0] + 60 * (35 if "first-half" in s or "halftime" in s else 90)
    for nm, R in L.items():
        if nm != "cheap" and v > 1e5 or nm == "top" and M[s][1] == "soccer" and s not in TOP35: continue
        qq = q if nm != "top" or M[s][1] != "soccer" else q[q[:, 0] < end]; e = B if nm != "top" or M[s][1] != "soccer" else min(B, end)
        if len(qq) < 2: continue
        for side in (0, 1):
            for p, lo, pull in R:
                for x, y in spells(qq, side, pull, e, lo=lo):
                    N[nm][G(s)] += y - x
                    if y < e - 1: P[nm].append((y, G(s)))
print(len(Q), "markets,", len(games), "games;", {k: len(v) for k, v in P.items()}, "pulls")
for nms in (("cheap",), ("cheap", "mid"), ("cheap", "mid", "top")):
    Z = sorted(x for n in nms for x in P[n]); t = np.array([x[0] for x in Z]); out = []
    for w in (.1, .25, .5, 1., 2.):
        j = np.searchsorted(t, t + w); c = j - np.arange(len(t)); top, last = [], -9.
        for i in np.argsort(-c):
            if all(abs(t[i] - u) > 30 for u, _ in top): top.append((t[i], int(c[i])))
            if len(top) >= 8: break
        out.append(f"{w:g} s: " + " ".join(str(c_) for _, c_ in top))
        if w == 1.: T = top
    print("+".join(nms), "| biggest bursts |", " | ".join(out)); print("      ", " ".join(time.strftime("%H:%M:%S", time.gmtime(u)) + f"({c_})" for u, c_ in T))
for nm in L: print(nm, "bids standing on average a game", {k[-32:]: round(v / ((b - a) / 1000), 1) for k, v in N[nm].most_common(6)})
