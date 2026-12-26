"""rb5 (public trades a cent under our price) + the expected cost of being sold to only because our bid still stands: the chance of a hit by the age since the jump (snipe.py, bids <= 15 c).
A bid goes `pull` s after the best bid came too near (fast = also at once when the best ASK of the side has fallen by >= 5 c against a second ago), `lat` s later it is off; again after `sett` s. python rb9.py q5"""
import rb
from rb import *
HX = np.array([0, .01, .025, .05, .075, .1, .125, .15, .175, .2, .25, .3, .4, .5, .7, 1., 2., 5.]); HY = np.array([1, .99, .98, .97, .93, .90, .87, .84, .80, .77, .70, .64, .53, .44, .30, .19, .05, .0])
def sim9(H, rungs, pull, lat, sett, fast, wd=1., gap=.2, back=.9, tail=10., slack=.02, head=900.):
    P = []
    for s, t, b, a, tt, tsell, tp, tn in H:
        w = rb.END.get(s)
        if w is None or len(t) < 20: continue
        tn_ = np.append(t[1:], max(w[1], t[-1]) + 20.); st, en, op, fee = w; coin, _, kind, _ = s.split("-"); i1 = np.maximum(np.searchsorted(t, t - wd, side="right") - 1, 0)
        for sd in (0, 1):
            bb = np.round(b if sd == 0 else 1 - a, 4); aa = np.round(a if sd == 0 else 1 - b, 4); mid = (bb + aa) / 2; h = tsell == (sd == 0); hx, hp, hn = tt[h], np.round(tp[h] if sd == 0 else 1 - tp[h], 4), tn[h]
            for p, u in rungs:
                need = max(5, math.floor(u / p + 1e-9)); far, near = bb >= p + gap - 1e-6, bb < p + gap - slack - 1e-6; up, dn = runs(far, t, tn_, sett), runs(near, t, tn_, pull) + lat
                if fast: dn = np.sort(np.concatenate((dn, runs(near & (aa <= aa[i1] - fast), t, tn_, 0.) + lat)))
                if not len(up): continue
                k = (hp <= p - .01 + 1e-6) & (hx > st - head) & (hx <= en - tail); x, q = hx[k], hn[k]; und = runs(bb < p - .005, t, tn_, 0.); und = und[(und > st - head) & (und <= en - tail)]; nr = runs(near, t, tn_, 0.); e = -1.; done = False
                while not done:
                    i = np.searchsorted(up, e, side="right")
                    if i >= len(up): break
                    beg = up[i]; j = np.searchsorted(dn, beg, side="right"); e = dn[j] if j < len(dn) else tn_[-1]
                    if beg > en - tail: break
                    m = (x > beg) & (x < e); f = und[(und > beg) & (und < e)]; z = x[m][0] if m.any() else np.inf
                    C = []
                    if len(f) and f[0] < z:
                        y = np.searchsorted(t, f[0] + 1., side="right") - 1
                        if mid[y] < p - .01:
                            n0 = nr[np.searchsorted(nr, f[0], side="right") - 1] if len(nr) else f[0]; C.append((f[0], float(need), 1 - np.interp(min(e, z) - n0, HX, HY), "stale"))      # exposed from the moment the price came near
                    if m.any(): C.append((z, min(need, q[m].sum()), 1., "trade")); done = True
                    for t1, n, wt, why in C:
                        if n < 1: continue
                        g = max(np.searchsorted(t, t1) - 1, 0); y = g
                        while y > 0 and bb[y] < p + gap - 1e-6 and t[g] - t[y] < 5: y -= 1
                        old = bb[y]; c = np.flatnonzero((t > t1 + 2) & (t < en) & (bb >= back * old - 1e-6)); gain = n * (op[sd] - p)
                        if len(c) and n * bb[c[0]] >= 1:
                            y = np.searchsorted(t, t[c[0]] + .4, side="right") - 1; v = bb[y] if bb[y] > 0 else bb[c[0]]; gain = n * (v - fee * v * (1 - v) - p)
                        P.append((t1, n * p, gain, wt, coin, p, why, en - t1))
    return P
A = ((.12, 10.), (.06, 10.), (.03, 10.)); KW = [(0., .05, 3., 0, 1.), (.1, .05, 3., 0, 1.)] + [(pl, .05, 3., f, wd) for wd in (.3, 1., 3.) for f in (.01, .03, .05, .1) for pl in (.2,)] + [(pl, .05, 3., .05, 1.) for pl in (.1, .3, .6, 1.)] + [(.2, .1, 3., .05, 1.), (.2, .03, 3., .05, 1.)]
def job(a):
    f, _ = a; H = hour(f); return [sim9(H, A, *k) for k in KW], f.split('/')[1][:10]
if __name__ == "__main__":
    t0 = time.time(); F = sorted(f for d in sys.argv[1].split(",") for f in glob.glob(f"{d}/*.npz"))
    with Pool(4) as p: X = p.map(job, [(f, 0) for f in F], chunksize=2)
    days = len(F) / 24; print(len(F), "hours", round(time.time() - t0), "s"); pickle.dump((KW, X), open(f"rb10_{sys.argv[1]}.pkl", "wb"))
    for k, (pl, l, st_, f, wd) in enumerate(KW):
        D = collections.Counter(); C = collections.Counter(); g = collections.Counter()
        for x, d in X:
            for y in x[k]: D[d] += y[3] * y[2]; C[y[6]] += y[3] * y[1] / days; g[y[6]] += y[3] * y[2] / days; g[(y[6], "n")] += y[3] / days
        v = np.array([D[d] for d in D]); o = np.sort(v); n = len(v)
        print(f"pull {1000 * pl:4.0f} + {1000 * l:3.0f} ms{f', at once if the ask fell {100 * f:.0f} c in {wd:.1f} s' if f else '':44s}: trades {g[('trade', 'n')]:4.1f} a day ${C['trade']:5.1f} in ${g['trade']:+6.1f} | stale {g[('stale', 'n')]:4.1f} a day ${C['stale']:5.1f} in ${g['stale']:+7.1f} | together ${v.sum() / days:+6.1f} a day (t {v.mean() / (v.std(ddof=1) / n ** .5):4.1f} by day), without the best day {o[:-1].sum() / (days - 1):+6.1f}, days in plus {np.mean(v > 0):.0%}")
