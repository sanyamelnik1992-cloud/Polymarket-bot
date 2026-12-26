"""Twice (or more) the dollars only where the side was dear before the fall. Cheap ladder 6 / 3 / 2 c ($10 / 8 / 6). python high.py"""
import pickle, collections, math, random, numpy as np
from top2 import grp
U = {.06: 10., .03: 8., .02: 6.}
def play(X, mode, k_of, cap=1e6, rungs=U):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol, bef, tot in X:
        if name != mode or p not in rungs or bef >= cap: continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, ref, sp)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, ref, sp = I[t, c, s]; used = cost = 0.; k = k_of(ref, sp)
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(k * rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; cost += q * p
        if used: P.append((t, cost, used * pay - cost, eid, ref, sp, pay))
    return P
def life(P, share, keep, stop, cap=60., days=14, n=1500, seed=3):
    rnd = random.Random(seed); D = collections.defaultdict(list)
    for x in P: D[int(x[0] // 86400)].append(x)
    d0, d1 = min(D), max(D); V, H = [], 0
    for _ in range(n):
        a = rnd.randint(d0, d1 - days); v = 0.; hit = False
        for d in range(a, a + days):
            for x in D.get(d, ()):
                if rnd.random() > share: continue
                v += x[2] * keep if x[2] > 0 else x[2]
                if v <= -stop: hit = True; break
            if hit: break
        V.append(v); H += hit
    return np.mean(V) / days, H / n, np.quantile(V, .1)
def line(P, days):
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W, D = (collections.defaultdict(float) for _ in range(3))
    for x in P: E[x[3]] += x[2]; W[int(x[0] // 604800)] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values())); return f"{len(P) / days:4.1f} a day ${c / days:5.1f} -> {g / days:+6.1f} ({g / c:+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f} weeks {sum(v > 0 for v in W.values())}/{len(W)} worst day {min(D.values()):+4.0f}, dearest purchase ${max(x[1] for x in P):.0f}"
if __name__ == "__main__":
    X = [x for x in pickle.load(open("capv.pkl", "rb")) if x[6] not in ("nba",) and x[0] in ("same", "once")]
    for nm, f in (("today", lambda r, s: 1), ("x2 from 60 c", lambda r, s: 2 if r >= .6 else 1), ("x2 from 70 c", lambda r, s: 2 if r >= .7 else 1), ("x2 everywhere", lambda r, s: 2), ("x2 soccer from 60 c", lambda r, s: 2 if r >= .6 and grp(s) == "soccer+rest" else 1), ("x3 from 60 c", lambda r, s: 3 if r >= .6 else 1)):
        for mode in ("once", "same"):
            P = play(X, mode, f); print(f"{nm:20s} {'first' if mode == 'once' else 'every'} {line(P, 109)} | a fortnight (stop -$30): " + "; ".join(f"{int(a * 100)} % / {b:g}: ${life(P, a, b, 30.)[0]:+.0f} a day, ends {life(P, a, b, 30.)[1]:.0%}" for a, b in ((1., 1.), (.5, .7), (.3, .5))))
