import pickle, collections, math, time, sys
sys.path[:0] = ["/home/user/Polymarket-bot/reports/191_tools"]
from common import t_by
tot = collections.defaultdict(list)
for d in ("q5", "b5", "q15", "b15"):
    KW, X = pickle.load(open(f"rb10_{d}.pkl", "rb")); a = KW.index((0., .05, 3., 0, 1.)); b = KW.index((.2, .05, 3., .05, 1.)); c = KW.index((.6, .05, 3., .05, 1.))
    for nm, k in (("at once", a), ("smart 200", b), ("smart 600", c)):
        for x, day in X: tot[nm] += [(d, day) + y for y in x[k]]
for nm in tot:
    P = tot[nm]; tr = [y for y in P if y[8] == "trade"]; st = [y for y in P if y[8] == "stale"]
    ev = lambda Y, w: t_by([y[5] * y[4] if w else y[4] for y in Y], [(int(y[2] // 900)) for y in Y])
    print(f"{nm}: trades {len(tr)} (events {len({int(y[2] // 900) for y in tr})}) ${sum(y[3] for y in tr):.0f} -> {sum(y[4] for y in tr):+.0f} (t by event {ev(tr, 0):.1f}); stale candidates {len(st)}, expected {sum(y[5] for y in st):.0f} hits {sum(y[5] * y[4] for y in st):+.0f}; all {sum(y[4] * y[5] for y in P):+.0f} t by event {ev(P, 1):.1f}")
    for i in (6, 7): 
        r = collections.defaultdict(lambda: [0, 0., 0.])
        for y in P: z = r[y[i]]; z[0] += y[5]; z[1] += y[5] * y[3]; z[2] += y[5] * y[4]
        print("    ", {k: f"{v[0]:.0f} ${v[1]:.0f} {v[2]:+.0f}" for k, v in sorted(r.items(), key=lambda q: str(q[0]))})
A = {(y[0], y[2], y[6], y[7]) for y in tot["at once"] if y[8] == "trade"}; E = [y for y in tot["smart 200"] if y[8] == "trade" and (y[0], y[2], y[6], y[7]) not in A]
print("extra purchases of the smart rule:", len(E), f"${sum(y[3] for y in E):.0f} -> {sum(y[4] for y in E):+.0f}, t by event {t_by([y[4] for y in E], [int(y[2] // 900) for y in E]):.1f}, in plus {sum(y[4] > 0 for y in E)}")
for y in sorted(E, key=lambda y: -y[4])[:12]: print("   ", y[0], time.strftime("%d %b %H:%M:%S", time.gmtime(y[2])), y[6], y[7], f"${y[3]:.1f} {y[4]:+.1f}, {y[9]:.0f} s left")
