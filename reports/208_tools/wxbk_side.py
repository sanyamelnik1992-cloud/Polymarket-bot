import pickle, collections, math, time, numpy as np
O = pickle.load(open("wxbk_up.pkl", "rb"))
def show(nm, z, d=1):
    if len(z) < 5: print(f"  {nm:30s} {len(z)}"); return
    E, D = collections.defaultdict(float), collections.defaultdict(float)
    for y in z: E[y[6]] += y[4]; D[int(y[2] // 86400)] += y[4]
    e, q = np.array(list(E.values())), np.array(list(D.values())); c = sum(y[3] for y in z); g = sum(y[4] for y in z); print(f"  {nm:30s} {len(z):5d} ${c:6.0f} -> {g:+7.0f} ({g / c:+5.0%}, t {e.sum() / math.sqrt((e ** 2).sum()):+.1f}, by day {q.sum() / math.sqrt((q ** 2).sum()):+.1f}) won {np.mean([y[4] > 0 for y in z]):.0%}")
for lat in (.15, .5, 2.):
    for side, k in (("No", "1"), ("Yes", "0")):
        P = [x for x in O if x[0] == lat and x[7][-1] == k]; show(f"gone after {lat} s, {side}", P)
        if lat == .15 or side == "No":
            for r in (.60, .50, .40, .30, .20, .12, .06, .03): show(f"   {r:.2f}", [x for x in P if x[1] == r])
P = [x for x in O if x[0] == .15 and x[7][-1] == "1"]
for mo in sorted({time.strftime("%Y-%m", time.gmtime(x[2])) for x in P}): show(mo, [x for x in P if time.strftime("%Y-%m", time.gmtime(x[2])) == mo])
