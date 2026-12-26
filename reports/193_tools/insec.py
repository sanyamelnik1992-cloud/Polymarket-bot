"""The in-game rule with the order of trades inside one second as the exchange had them. Which orders hit a bid that rests at p under a side with a best bid >= line?
at once = the order itself began at the line or above; same second = also every later order of that second; +1 s, +2 s = also the orders of the next one / two seconds. python insec.py"""
import collections, json, math, pickle, random, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import DAY, t_by
NEW, OLD = ((.06, 10.), (.03, 8.), (.02, 6.)), ((.12, 4.), (.06, 10.), (.03, 10.))
MODES = {"at once": None, "same second": 0, "+1 s": 1, "+2 s": 2}
def run(X, rungs, lo, mode, nba, touch=False, gap=.2, hi=.985, hold=72.):
    pos, P = {}, []
    for x, sp, slug in X:
        eid, cid, s, t, top, ref, lv, D, late, lastbid, pay, closed, last, rate, fam, _, tick = x
        r = round(top if mode is None else ref[mode], 4)
        if r > hi or r < lo - 1e-9 or pos.get((cid, s), 0) > t or (sp == "nba" and not nba): continue
        k, parts, used = nba if sp == "nba" else 1., [], 0.0
        for p, S in rungs:
            if r < p + gap - 1e-9: continue
            under = sum(n for y, n in lv if y <= p - tick + 1e-6)
            if touch:                                          # only the orders that stopped exactly at our price: half of what was sold there
                if under > 0: continue
                q = min(max(5, math.floor(S * k / p + 1e-9)), .5 * sum(n for y, n in lv if abs(y - p) < 1e-6))
            else: q = min(max(5, math.floor(S * k / p + 1e-9)), under - used)
            if q >= 1: parts.append((q, p)); used += q
        if not parts: continue
        cost = sum(q * p for q, p in parts); left, stop, end = used, min(t + hold * 3600, closed or 9e18), t
        for z, n in D.get(r, ()):
            if z > stop + 3 or left <= 1e-9: break
            left -= min(left, n); end = z
        if left > 1e-9: end = stop
        v = pay if closed and closed <= t + hold * 3600 and pay is not None else late - rate * late * (1 - late) if late is not None else pay if pay is not None else lastbid
        pos[cid, s] = end; m = ((used - left) * r + left * v) / used; P.append((t, cost, used * m - cost, eid, sp, r, R.ends(slug, s), [(p, q * p, q * (m - p)) for q, p in parts], left <= 1e-9, v))
    return P
def job(w):
    X = R.load("games", f"g_{w}", w)
    return {(n, m, t): run(X, r, lo, MODES[m], nba, t) for n, (r, lo, nba) in {"new": (NEW, .4, 0), "old": (OLD, .1, .25), "old no nba": (OLD, .1, 0)}.items() for m in MODES for t in (False, True)}
if __name__ == "__main__":
    WK = {"twelve weeks": [f"w{k}" for k in (41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)], "September": ["w36", "w37", "w38", "w39"]}
    import datetime as dt
    for name, ws in WK.items():
        with ProcessPoolExecutor(3) as ex: Z = list(ex.map(job, ws))
        days = 28 if name == "September" else 81; print("\n==", name, days, "days")
        for key in Z[0]:
            A = sorted((a for z in Z for a in z[key]), key=lambda a: a[0]); c, g = sum(a[1] for a in A), [a[2] for a in A]
            if len(A) < 3: continue
            x = R.fortnights(A, .3, .5) if not key[2] else (0, 0); y = R.fortnights(A, .3, 1 / 3) if not key[2] else (0, 0)
            wk = sum(sum(a[2] for a in z[key]) > 0 for z in Z)
            print(f"{key[0]:11s}{key[1]:12s}{'stopped AT our price' if key[2] else 'went through':21s}{len(A) / days:6.1f} a day ${c / days:6.1f} {sum(g) / days:+7.1f} {sum(g) / c:+6.0%} t {t_by(g, [a[3] for a in A]):4.1f} weeks + {wk}/{len(Z)} in plus {np.mean([v > 0 for v in g]):4.0%}" + ("" if key[2] else f" | 30 %: half {x[0]:+5.0f} ended {x[1]:4.0%}, a third {y[0]:+5.0f} ended {y[1]:4.0%}"))
