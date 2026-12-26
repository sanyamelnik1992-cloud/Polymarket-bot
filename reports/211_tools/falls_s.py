"""How the history's "S" (public trades: the order itself starts at the line of the ladder or above) looks on the exchange's millisecond clock: python falls_s.py FOLDER ... [since=] [until=]"""
import collections, sys
import falls_an as A
X, R, F = A.X, A.R, A.F
LINE = {.02: .28, .03: .28, .06: .28, .12: .40, .20: .48, .30: .48, .40: .58, .50: .68, .60: .78}
first = {}
for e in F:
    for s in e["sides"]:
        for ms, v in A.sales(e, s): first[e["slug"], e["t"], s, ms] = max(p for p, _ in v)
D = collections.defaultdict(lambda: [0, 0., 0., 0])
for x in X:
    slug, t, p, s, d, u, w, lad, ev, ms = x
    soc = "soccer" if A.FAM.get((slug, t)) == "soccer" else "other"
    k = "S" if first[slug, t, s, ms] >= LINE[p] - 1e-9 else "W"
    b = "book holds" if d < 0 else "0-60 ms" if d <= 60 else "60-300" if d <= 300 else "300-600" if d <= 600 else "600-1250" if d <= 1250 else "1250-5000" if d <= 5000 else ">5 s"
    r = D[lad, soc, k, b]; r[0] += 1; r[1] += u; r[2] += w; r[3] += w > 0
print("ladder, sport, order starts at the line (S) or under it (W), ms after the best price fell: rungs, money -> profit, won (every sale counted, one bid can appear several times)")
for k, r in sorted(D.items()): print(f"{k[0]:6s} {k[1]:7s} {k[2]} {k[3]:11s} {r[0]:4d} ${r[1]:6.0f} -> {r[2]:+7.1f} won {r[3]}")
