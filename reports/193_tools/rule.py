"""Bids during games: under which price of a side, and at which prices? Public trades, the filters of the live bot (no fights, no MLB, no "will the match be completed", under $1M traded).
A sweep = one order that runs through the book; ours are the shares it sold a tick or more under our price; sold again at the old best bid when buyers came back to it, else held to the end of the market.
The NBA with a quarter of the dollars, as live. An upper bound: every sweep is caught, and a bid that was left standing for longer is not in it (toplv2.py).
python rule.py DIR DAYS SWEEPS:EVENTS ...   (DIR/SWEEPS.pkl from gsim.py, DIR/EVENTS.json from ev_games.py; getweeks.sh makes both)"""
import collections, json, math, pickle, random, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from common import DAY, t_by, ts
OUT = {"ufc", "mma", "boxing", "mlb"}
def start(e, m): s = m[9] or e[7]; return ts(s.replace("+00", "").replace(" ", "T")) if s else None
def ends(slug, s): return s == 1 and any(k in slug for k in ("total", "points", "rebounds", "assists", "btts", "threes", "goalscorer", "corners", "first-", "to-score", "anytime"))
def life(A, t0, share=1., keep=1., rnd=None, days=14., stop=30., cap=60.):
    """14 days from t0: $60 at once, the end at -$30 realized; a gain comes after ten minutes, a loss after two hours. share = part of the sweeps caught, keep = part of every gain that is left."""
    real, open_, n = 0., [], 0
    for p in A:
        if p[0] < t0: continue
        if p[0] > t0 + days * 86400: break
        if share < 1 and rnd.random() > share: continue
        for z in [z for z in open_ if z[0] <= p[0]]: open_.remove(z); real += z[2]
        if real <= -stop: return real + sum(z[2] for z in open_), n, True
        if sum(z[1] for z in open_) + p[1] > cap: continue
        open_.append((p[0] + (600 if p[2] > 0 else 7200), p[1], p[2] if p[2] < 0 else p[2] * keep)); n += 1
    real += sum(z[2] for z in open_); return real, n, real <= -stop
def load(d, g, w):
    I = {}
    for e in json.load(open(f"{d}/{w}.json")):
        sp = e[0].split("-")[0]
        if sp in OUT: continue
        for m in e[5]:
            if m[8] != "tennis_completed_match" and (m[5] or 0) < 1e6: I[m[0]] = (start(e, m), sp, m[1])
    return [(x, I[x[1]][1], I[x[1]][2]) for x in pickle.load(open(f"{d}/{g}.pkl", "rb")) if x[1] in I and I[x[1]][0] is not None and 0 <= x[3] - I[x[1]][0] < 14 * 3600 and min(p for p, n in x[6]) <= .13]
def run(X, rungs, lo=.1, W=1, hold=72., nba=.25, gap=.2, hi=.985):
    pos, P = {}, []
    for x, sp, slug in X:
        eid, cid, s, t, top, ref, lv, D, late, lastbid, pay, closed, last, rate, fam, _, tick = x; r = round(ref[W], 4)
        if r > hi or r < lo - 1e-9 or pos.get((cid, s), 0) > t or (sp == "nba" and not nba): continue
        k, parts, used = nba if sp == "nba" else 1., [], 0.0
        for p, S in rungs:
            if r < p + gap - 1e-9: continue
            q = min(max(5, math.floor(S * k / p + 1e-9)), sum(n for y, n in lv if y <= p - tick + 1e-6) - used)
            if q >= 1: parts.append((q, p)); used += q
        if not parts: continue
        cost = sum(q * p for q, p in parts); left, stop, end = used, min(t + hold * 3600, closed or 9e18), t
        for z, n in D.get(r, ()):
            if z > stop + 3 or left <= 1e-9: break
            left -= min(left, n); end = z
        if left > 1e-9: end = stop
        v = pay if closed and closed <= t + hold * 3600 and pay is not None else late - rate * late * (1 - late) if late is not None else pay if pay is not None else lastbid
        pos[cid, s] = end; m = ((used - left) * r + left * v) / used; P.append((t, cost, used * m - cost, eid, sp, r, ends(slug, s), [(p, q * p, q * (m - p)) for q, p in parts]))
    return P
OLD, NEW = ((.12, 4.), (.06, 10.), (.03, 10.)), ((.06, 10.), (.03, 8.), (.02, 6.)); A0, B0 = "live now: 12 c $4, 6 c $10, 3 c $10", "NEW: 6 c $10, 3 c $8, 2 c $6, from 40 c"
V = {A0: (OLD, {}), "the same, from 40 c": (OLD, dict(lo=.4)), B0: (NEW, dict(lo=.4)), "live now, no NBA": (OLD, dict(nba=0)), "NEW, no NBA": (NEW, dict(lo=.4, nba=0)), "6 / 3 / 2 without the limit": (NEW, {}), "from 30 c": (NEW, dict(lo=.3)), "from 35 c": (NEW, dict(lo=.35)), "from 45 c": (NEW, dict(lo=.45)), "from 50 c": (NEW, dict(lo=.5)), "from 60 c": (NEW, dict(lo=.6)),
     "live now, pulled at once": (OLD, dict(W=0)), "NEW, pulled at once": (NEW, dict(lo=.4, W=0)), "live now, pulled after 2 s": (OLD, dict(W=2)), "NEW, pulled after 2 s": (NEW, dict(lo=.4, W=2)), "NEW, no NBA, pulled after 2 s": (NEW, dict(lo=.4, W=2, nba=0)), "NEW, no NBA, at once": (NEW, dict(lo=.4, W=0, nba=0))}
def job(z): X = load(*z); return {nm: run(X, r, **kw) for nm, (r, kw) in V.items()}
def fortnights(A, share, keep, n=8):
    rnd = random.Random(7); T = [k * DAY for k in range(int(A[0][0] // DAY) + 1, int(A[-1][0] // DAY) - 13)]; Z = [life(A, t, share, keep, rnd) for t in T for _ in range(n)]
    return (np.mean([z[0] for z in Z]), np.mean([z[2] for z in Z])) if Z else (float("nan"),) * 2
def pct(v): return f"${sum(x[1] for x in v):6.0f} {sum(x[2] for x in v):+7.0f} ({sum(x[2] for x in v) / max(sum(x[1] for x in v), 1e-9):+5.0%}, t {t_by([x[2] for x in v], [x[3] for x in v]) if len(v) > 2 else float('nan'):4.1f})"
def group(sp): return "esports" if sp in ("cs2", "dota2", "val", "lol", "valorant") else "nba" if sp == "nba" else "tennis" if sp in ("itf", "atp", "wta", "utr") else "hockey" if sp in ("nhl", "khl", "cehl") else "nfl" if sp in ("nfl", "cfb") else "basketball" if sp in ("cbb", "cwbb", "wnba", "euroleague") or sp.startswith("bk") else "soccer and others"
if __name__ == "__main__":
    d, days, WK = sys.argv[1], float(sys.argv[2]), [a.split(":") for a in sys.argv[3:]]
    with ProcessPoolExecutor(3) as ex: R = list(ex.map(job, [(d, g, w) for g, w in WK]))
    A = [a for r in R for a in r[A0]]; C, G = sum(a[1] for a in A), sum(a[2] for a in A); E = (.2, .3, .4, .5, .6, .7, .8, .9, 1.)
    print("the live ladder by the price of the side a second before the order")
    for a, b in zip(E, E[1:]):
        v = [x for x in A if a <= x[5] < b]
        if len(v) > 2: print(f"  {a:.1f} - {b:.1f}: {len(v):5d} {pct(v)}, {sum(x[1] for x in v) / C:4.0%} of the money, {sum(x[2] for x in v) / G:4.0%} of the income, in plus {np.mean([x[2] > 0 for x in v]):.0%}")
    v = [x for x in A if x[5] < .4 - 1e-9]; print(f"  under 40 cents: {len(v) / len(A):.0%} of the purchases, {sum(x[1] for x in v) / C:.0%} of the money, {sum(x[2] for x in v) / G:.0%} of the income")
    print(f"\n{'':44s}{'a day':>6s}{'in':>7s}{'gain':>8s}   %  (t)  | 1st / 2nd half | worst || 14 days at 30 % caught: half of every gain: mean, ended | a third: mean, ended")
    for nm in V:
        A = sorted((a for r in R for a in r[nm]), key=lambda a: a[0]); c, g = sum(a[1] for a in A), np.array([a[2] for a in A]); k = len(R) // 2; H = [sum(a[2] for r in z for a in r[nm]) / (days / 2) for z in (R[:k], R[k:])]; x, y = fortnights(A, .3, .5), fortnights(A, .3, .33)
        print(f"{nm:44s}{len(A) / days:6.1f}{c / days:7.1f}{g.sum() / days:+8.1f} {g.sum() / c:+5.0%} ({t_by(g, [a[3] for a in A]):4.1f}) | {H[0]:+5.0f} {H[1]:+5.0f} | {g.min():+5.0f} || {x[0]:+5.0f} {x[1]:4.0%} | {y[0]:+5.0f} {y[1]:4.0%}")
    for nm in list(V)[:3]:
        B = collections.defaultdict(list)
        for r in R:
            for a in r[nm]:
                for p, c, g in a[7]: B[p].append((0, c, g, a[3]))
        print("by bid,", nm, "|", ", ".join(f"{100 * p:g} c: {len(v)} {pct(v)}" for p, v in sorted(B.items(), reverse=True)))
    print("weeks, new | now:")
    for z, r in zip(WK, R): print("  ", z[1], " | ".join(f"{len(r[n]):4d} {pct(r[n])}" for n in (B0, A0)))
    for nm in (B0, A0):
        A = [x for r in R for x in r[nm]]; B = collections.defaultdict(list); print("by sport,", nm)
        for x in A: B[group(x[4])].append(x)
        for sp, v in sorted(B.items(), key=lambda z: -sum(x[2] for x in z[1])): print(f"   {sp:18s}{len(v):5d} {pct(v)}")
        for k in (True, False): v = [x for x in A if x[6] == k]; print(f"   {'one event ends it' if k else 'other sides':18s}{len(v):5d} {pct(v)}")
