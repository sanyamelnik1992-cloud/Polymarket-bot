"""Own check of the "slow GPU index" rule: every hour the index print against the one 3 h before, +-0.2 % turns the position; fills at the $1,000 impact price of the first book row after the order time;
fee 2.5 bp a side, hourly funding. The index values come from the solver in cidx.py; everything else is written here from scratch.   usage: gpu_chk.py DATA"""
import sys, math, datetime
import numpy as np
import cidx
H = 3600000
D = lambda m, d, h=0: int(datetime.datetime(2026, m, d, h, tzinfo=datetime.timezone.utc).timestamp() * 1000)


def rows(s):
    a = cidx.IM[s]
    a = a[~np.isnan(a[:, 1:5]).any(axis=1)]
    return a[np.argsort(a[:, 0])]


def run(s, t0, t1, delay=260000, look=3, thr=.002, fee=.00025, sig="index", extra=0.0):
    a = rows(s); T = a[:, 0]; ix = {w: v[0] for w, v in cidx.IX[s].items()}; fu = cidx.FU[s]
    mid = (a[:, 1] + a[:, 2]) / 2
    pos, day, n, eq, last = 0, {}, 0, 0.0, None
    w = t0
    while w < t1:
        k = np.searchsorted(T, w + delay)
        if k >= len(T): break
        if sig == "index":
            x, y = ix.get(w), ix.get(w - look * H)
        else:                                                     # the perp's own mid at the order time against `look` hours before
            i, j = k - 1, np.searchsorted(T, w + delay - look * H)
            x, y = (mid[i], mid[j]) if j < len(T) else (None, None)
        want = pos
        if x and y:
            q = x / y - 1
            want = 1 if q >= thr else -1 if q <= -thr else pos
        d = datetime.datetime.fromtimestamp((w) / 1000, datetime.timezone.utc).strftime("%m-%d")
        r = 0.0
        if last is not None and pos:                              # mark to the mid between decisions
            r += pos * (mid[k] / last - 1)
            f = fu.get(int(w))                                    # funding paid at the full hour just passed
            if f is not None: r -= pos * f
        if want != pos:
            m = mid[k]
            if pos: r -= abs((a[k, 3] if pos > 0 else a[k, 4]) / m - 1) + fee + extra
            r -= abs((a[k, 4] if want > 0 else a[k, 3]) / m - 1) + fee + extra
            pos = want; n += 1
        last = mid[k]
        day[d] = day.get(d, 0.0) + r
        w += H
    return day, n


def st(v):
    v = np.array(v); return f"sum {100*v.sum():+6.1f}% a day {100*v.mean():+5.2f}% t {v.mean()/(v.std(ddof=1)/math.sqrt(len(v))):+4.1f} worst {100*v.min():+5.1f}% plus {int((v>0).sum())}/{len(v)}"


A, B, C = D(12, 1), D(12, 13), D(12, 24, 6)
for name, kw in (("index, order 4 min after the hour", {}), ("index, order 1 h 4 min later", dict(delay=H + 260000)), ("index, 2 h later", dict(delay=2 * H + 260000)), ("index, +10 bp cost a side", dict(extra=.001)),
                 ("the perp's own price over 3 h", dict(sig="price")), ("the price over 6 h, 0.5 %", dict(sig="price", look=6, thr=.005)), ("index over 6 h, 0.2 %", dict(look=6)), ("index over 1 h, 0.2 %", dict(look=1))):
    R = {s: run(s, A, C, **kw) for s in ("H100", "B300", "B200")}
    days = sorted(set().union(*[r[0] for r in R.values()]))
    P = np.array([[R[s][0].get(d, 0.0) for s in R] for d in days])
    c = P.mean(axis=1); h = [i for i, d in enumerate(days) if d < "12-13"]; g = [i for i, d in enumerate(days) if d >= "12-13"]
    print(f"{name}\n   three chips: {st(c)} | 1-12 Dec {100*c[h].sum():+.1f}% | 13-24 Dec {100*c[g].sum():+.1f}% | H100 {st(P[:,0])} n {R['H100'][1]} | B300 {100*P[:,1].sum():+.1f}% n {R['B300'][1]} | B200 {100*P[:,2].sum():+.1f}% n {R['B200'][1]}")
