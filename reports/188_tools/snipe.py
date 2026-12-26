"""How soon after a jump is a bid that still stands above the new price sold to? Best bid of a side falls by >= 18 c against a second ago (t0 = that change); every later best bid L whose window's middle 1.5 s after t0
is under L - 2 c is a stale one: it ends by a taker's sale at L (hit) or without one (pulled). Kaplan - Meier of 'hit' by the age since t0. python snipe.py q5"""
import rb
from rb import *
B = [0, .01, .025, .05, .075, .1, .125, .15, .175, .2, .25, .3, .4, .5, .7, 1.]
def job9(f):
    out = []
    for s, t, b, a, tt, tsell, tp, tn in hour(f):
        w = rb.END.get(s)
        if w is None or len(t) < 20: continue
        st, en, op, fee = w; coin = s.split("-")[0]
        for sd in (0, 1):
            bb = np.round(b if sd == 0 else 1 - a, 4); aa = np.round(a if sd == 0 else 1 - b, 4); mid = (bb + aa) / 2; h = tsell == (sd == 0); hx, hp, hn = tt[h], np.round(tp[h] if sd == 0 else 1 - tp[h], 4), tn[h]
            old = bb[np.maximum(np.searchsorted(t, t - 1., side="right") - 1, 0)]; J = np.flatnonzero((old - bb >= .18 - 1e-6) & (t > st - 60) & (t < en - 10)); last = -9.
            for i in J:
                if t[i] - last < 3: continue
                last = t0 = t[i]; m = mid[np.searchsorted(t, t0 + 1.5, side="right") - 1]; big = old[i] - bb[i]; k = i
                while k < len(t) and t[k] < t0 + 1.:
                    L = bb[k]; e = k + 1
                    while e < len(t) and bb[e] == L: e += 1
                    te = t[e] if e < len(t) else t0 + 1.
                    if L >= .02 and m < L - .02:
                        z = (hx >= t[k] - .0005) & (hx <= min(te, t0 + 1.) + .003) & (np.abs(hp - L) < .0051)
                        out.append((coin, t0, L, old[i], m, t[k] - t0, (hx[np.flatnonzero(z)[0]] - t0) if z.any() else -1., min(te - t0, 1.), float(hn[z].sum()) if z.any() else 0., en - t0))
                    k = e
    return out
if __name__ == "__main__":
    F = sorted(glob.glob(f"{sys.argv[1]}/*.npz"))
    with Pool(4) as p: X = [x for r in p.map(job9, F, chunksize=2) for x in r]
    pickle.dump(X, open("snipe.pkl", "wb")); days = len(F) / 24
    print(len(X), "stale levels,", len({(x[0], x[1]) for x in X}), "jumps,", round(days, 1), "days; hit", sum(x[6] >= 0 for x in X))
    for nm, sel in (("all", lambda x: 1), ("L <= 15 c", lambda x: x[2] <= .15), ("L 15-40 c", lambda x: .15 < x[2] <= .4), ("L > 40 c", lambda x: x[2] > .4)):
        Y = [x for x in X if sel(x)]; S = 1.; r = []
        for lo, hi in zip(B, B[1:]):
            risk = sum(max(0., min(hi, x[6] if x[6] >= 0 else x[7]) - max(lo, x[5])) for x in Y); hits = sum(lo <= x[6] < hi for x in Y); S *= math.exp(-hits / risk * (hi - lo)) if risk > 0 else 1; r.append(f"{1000 * hi:.0f}ms {hits}/{S:.2f}")
        print(f"{nm:10s} {len(Y)} levels: hits in the bin / chance that a bid still there has NOT been hit by then:", "  ".join(r))
