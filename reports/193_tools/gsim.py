"""Bids at fixed low prices with a bot that needs W seconds to pull them: an order that trades under our price fills us when the best bid of the side stood at K x our price or higher at any moment of the last W seconds.
python gsim.py DIR OUT.pkl FROM TO -> one row an order: (eid, cid, s, t, top, {W: highest top of the last W s}, [(price, shares) up to 40 c], demand after it for each distinct target, late, lastbid, pay, closed, last, rate, fam, start)"""
import bisect, gc, glob, os, pickle, sys, time
from multiprocessing import Pool
R = os.path.dirname(os.path.abspath(__file__))
import numpy as np
from common import DAY, load, ts
O = {}; WS = (0, 1, 2, 5, 15)
def one(e):
    out = []; _, eid, event_end, evol, fam, markets = e[:6]
    for m in markets:
        z = O.get(m[0])
        if z is None or not z[1] and not np.any(z[0][:, 3] < .16) and not np.any(z[0][:, 3] > .84): continue
        o = len(z[0]) - 1 - np.argsort(z[0][::-1, 0], kind="stable"); back = np.empty(len(o), int); back[o] = np.arange(len(o)); a = z[0][o]; levels = {int(back[k]): v for k, v in z[1].items()}
        fine = any(np.any(np.abs(v[:, 0] * 100 - np.round(v[:, 0] * 100)) > 1e-3) for v in levels.values()) or np.any(np.abs(a[:, 2] * 100 - np.round(a[:, 2] * 100)) > 1e-3); tick = .001 if fine else .01
        last = ts(m[2]) or ts(event_end); closed = ts(m[3]); pay = [float(x) for x in m[4]] if sorted(map(str, m[4])) == ["0", "1"] and closed else None; rate = m[6]; up = a[:, 1] > .5; start = m[9] if len(m) > 9 else None
        start = ts(start.replace("+00", "").replace(" ", "T")) if start else ts(e[7]) if len(e) > 7 and e[7] else None
        for s in (0, 1):
            f = (lambda p: p) if s == 0 else (lambda p: np.round(1 - p, 5)); h = np.flatnonzero(up == (s == 1)); w = np.flatnonzero(up == (s == 0))
            if not len(h): continue
            ht, top_, low_ = a[h, 0], f(a[h, 2]), f(a[h, 3]); wt, ww = a[w, 0], f(a[w, 3])
            for q in np.flatnonzero(low_ <= .15):
                t, top = ht[q], float(top_[q])
                if not WIN[0] <= t < WIN[1]: continue
                i = bisect.bisect_left(ht, t - WS[-1]); ref = {W: max(top, max((float(top_[j]) for j in range(i, q) if ht[j] >= t - W), default=0.)) for W in WS}
                if ref[WS[-1]] < .16: continue
                lv = levels.get(int(h[q])); lv = [(float(low_[q]), float(a[h[q], 4]))] if lv is None else sorted(((float(x), float(y)) for x, y in zip(f(lv[:, 0].astype(float)), lv[:, 1])), reverse=True)
                D = {}
                for target in {round(x, 4) for x in ref.values()} | {round(top, 4)}:
                    if target < .16: continue
                    dem, tot = [], 0.
                    for i in range(bisect.bisect_right(wt, t + 3), len(wt)):
                        if tot >= 1000: break
                        if ww[i] > target + 5e-4: v = levels.get(int(w[i])); n = float(v[f(v[:, 0].astype(float)) > target + 5e-4, 1].sum()) if v is not None else a[w[i], 4]; dem.append((float(wt[i]), n)); tot += n
                    for i in range(q + 1, len(ht)):
                        if dem and tot >= 1000 and ht[i] > dem[-1][0]: break
                        if ht[i] > t + 3 and top_[i] >= target - 1e-9: v = levels.get(int(h[i])); dem.append((float(ht[i]), float(v[f(v[:, 0].astype(float)) >= target - 1e-6, 1].sum()) if v is not None else a[h[i], 4]))
                    dem.sort(); D[target] = dem[:40]
                t0 = t - 3; i = bisect.bisect_left(ht, t0 + 3 * DAY); seen = [top_[i]] if i < len(ht) else []
                if i - 1 > q and ht[i - 1] > t + 3: seen.append(top_[i - 1])
                over = closed or 9e18; late = None if over <= t0 + 3 * DAY or t0 + 3 * DAY > WIN[1] + DAY else float(min(seen)) if seen else float(low_[q])
                out.append((eid, m[0], s, t0, top, ref, [(p, n) for p, n in lv if p <= .4], D, late, float(top_[-1]) if len(ht) - 1 > q else float(low_[q]), pay[s] if pay else None, closed, last, rate, fam, start, tick))
    return out
def bids(X, p, K, S, W, hi=.98, per_event=99, hold=72., ok=None):
    """-> rows as fixed.line wants them"""
    H, P, EV = {}, [], {}
    for x in X:
        eid, cid, s, t, top, ref, lv, D, late, lastbid, pay, closed, last, rate, fam, start, tick = x
        r = round(ref[W], 4)
        if not K * p - 1e-9 <= r <= hi or H.get((cid, s), 0) > t or ok is not None and not ok(x): continue
        q = min(max(5, int(S / p + 1e-9)), sum(n for y, n in lv if y <= p - tick + 1e-6))
        if q < 1: continue
        e = [z for z in EV.get(eid, ()) if z > t]
        if len(e) >= per_event: continue
        left, stop, end = q, min(t + hold * 3600, closed or 9e18), t
        for z, n in D.get(r, ()):
            if z > stop + 3 or left <= 1e-9: break
            left -= min(left, n); end = z
        if left > 1e-9: end = stop
        v = pay if closed and closed <= t + hold * 3600 and pay is not None else late - rate * late * (1 - late) if late is not None else pay if pay is not None else lastbid
        H[cid, s] = end; EV[eid] = e + [end]; P.append((t, q * p, (q - left) * r + left * v - q * p, None if pay is None else q * (pay - p), eid, cid, s, r, top, q, end - t if left <= 1e-9 else None, x))
    return P
if __name__ == "__main__":
    WIN = [ts(sys.argv[3] + "T00:00:00Z"), ts(sys.argv[4] + "T00:00:00Z")]; t0 = time.time(); gc.disable()
    for f in sorted(glob.glob(os.path.join(sys.argv[1], "orders", "*.pkl"))):
        with open(f, "rb") as h: O.update(pickle.load(h))
    gc.enable(); gc.freeze(); E = load(os.path.join(sys.argv[1], "events.json"))
    with Pool(4) as p: X = [x for y in p.imap_unordered(one, E, chunksize=20) for x in y]
    X.sort(key=lambda x: x[3]); pickle.dump(X, open(sys.argv[2], "wb")); print(len(O), "markets,", len(X), "orders under 15 c with a best bid of 16 c or more in the last", WS[-1], "s,", round(time.time() - t0), "s")
