"""Rules on the tape.  import engine as e; e.taker(d1, d2, lo, hi) -> DataFrame of entries (first qualifying offer of the status quo per market)."""
import os, pickle, numpy as np, pandas as pd
D = "/tmp/claude-0/s/591621585521/scratchpad/night/agents/deadline/"
PK = os.environ.get("PACK", "")
Z = np.load(D + f"pack{PK}.npz")
t_, p_, s_, k_, off = Z["t"], Z["p"].astype(float), Z["s"].astype(float), Z["k"], Z["off"]
M = pd.read_pickle(D + f"pack{PK}_meta.pkl")
M["i"] = np.arange(len(M))
DAY = 86400.0


def rows(per="AB", klass=("event", "sport")):
    return M[M.per.isin(list(per)) & M.klass.isin(klass)]


def taker(m, d1, d2, lo, hi, minsh=5, side=1, warm=0):
    """first offer (side=1) or first bid hit (side=0) of S with price in [lo, hi) between T - d1 and T - d2 days"""
    out = []
    for r in m.itertuples():
        a, b = off[r.i], off[r.i + 1]
        t = t_[a:b]
        t0 = max(r.T - d1 * DAY, (r.created or 0) + warm)
        t1 = r.T - d2 * DAY
        i0, i1 = np.searchsorted(t, t0), np.searchsorted(t, t1)
        if i1 <= i0:
            continue
        sl = slice(a + i0, a + i1)
        ok = (k_[sl] == side) & (s_[sl] >= minsh) & (p_[sl] >= lo) & (p_[sl] < hi)
        j = np.argmax(ok)
        if not ok[j]:
            continue
        q = a + i0 + j
        out.append((r.Index, t_[q], p_[q], s_[q], q))
    e = pd.DataFrame(out, columns=["mi", "te", "pS", "sS", "row"])
    e = e.join(m, on="mi")
    e["h"] = (e["T"] - e["te"]) / DAY
    e["lock"] = (np.maximum(e["closedTs"], e["te"] + 600) - e["te"]) / DAY
    return e


def stat(d, price="pS", taker_fee=True, cl="cl"):
    if not len(d):
        return dict(n=0)
    p = d[price].to_numpy(float)
    w = (1 - d["happened"]).to_numpy(float)
    fee = d["feer"].to_numpy(float) * p * (1 - p) * (1 if taker_fee else 0)
    e = w - p - fee
    r = e / (p + fee)
    n = len(d)
    ec = pd.Series(e - e.mean()).groupby(d[cl].to_numpy()).sum(); se = np.sqrt((ec ** 2).sum()) / n
    rc = pd.Series(r - r.mean()).groupby(d[cl].to_numpy()).sum(); sr = np.sqrt((rc ** 2).sum()) / n
    lk = d["lock"].to_numpy(float)
    return dict(n=n, cl=d[cl].nunique(), L=int((w == 0).sum()), p=round(p.mean(), 4), lossp=round(100 * (1 - w.mean()), 2), need=round(100 * (1 - (p + fee).mean()), 2), c=round(100 * e.mean(), 2), t=round(e.mean() / se, 2) if se > 0 else np.nan,
                roi=round(100 * r.mean(), 2), t_roi=round(r.mean() / sr, 2) if sr > 0 else np.nan, lock=round(lk.mean(), 1), roi30=round(100 * 30 * r.sum() / lk.sum(), 2))


def buyE(m, d1, d2, lo, hi, minsh=5, prev=None, prev_lag=86400.0):
    """first offer of the EVENT side with price in [lo, hi) between T - d1 and T - d2 days; prev = (a, b): the last E-equivalent price at least prev_lag seconds older must be in [a, b)"""
    out = []
    for r in m.itertuples():
        a, b = off[r.i], off[r.i + 1]
        t = t_[a:b]
        i0, i1 = np.searchsorted(t, max(r.T - d1 * DAY, r.created or 0)), np.searchsorted(t, r.T - d2 * DAY)
        if i1 <= i0:
            continue
        sl = slice(a + i0, a + i1)
        pe = 1 - p_[sl]
        ok = (k_[sl] == 0) & (s_[sl] >= minsh) & (pe >= lo) & (pe < hi)
        if prev is not None and ok.any():
            j = np.where(ok)[0]
            kk = np.searchsorted(t, t[i0 + j] - prev_lag, side="right") - 1
            pv = np.where(kk >= 0, 1 - p_[a + np.maximum(kk, 0)], np.nan)
            ok2 = np.zeros_like(ok); ok2[j[(pv >= prev[0]) & (pv < prev[1])]] = True
            ok = ok2
        j = np.argmax(ok)
        if not ok[j]:
            continue
        q = a + i0 + j
        out.append((r.Index, t_[q], 1 - p_[q], s_[q], q))
    e = pd.DataFrame(out, columns=["mi", "te", "pE", "sE", "row"])
    e = e.join(m, on="mi")
    e["h"] = (e["T"] - e["te"]) / DAY
    e["lock"] = (np.maximum(e["closedTs"], e["te"] + 600) - e["te"]) / DAY
    return e


def statE(d, price="pE", cl="cl"):
    x = d.copy()
    x["happened"] = 1 - x["happened"]
    return stat(x, price=price, cl=cl)


def buyS(m, d1, d2, lo, hi, minsh=5, prev=None, prev_lag=86400.0, lags=(60, 600, 3600), wait=0):
    """first offer of S with price in [lo, hi) between T - d1 and T - d2 days; prev = (a, b): the last S-equivalent price at least prev_lag s older in [a, b).  wait: the first such offer only arms; the entry is the first offer (any price < hi2) at least `wait` s later"""
    out = []
    for r in m.itertuples():
        a, b = off[r.i], off[r.i + 1]
        t = t_[a:b]
        i0, i1 = np.searchsorted(t, max(r.T - d1 * DAY, r.created or 0)), np.searchsorted(t, r.T - d2 * DAY)
        if i1 <= i0:
            continue
        sl = slice(a + i0, a + i1)
        ps = p_[sl]
        ok = (k_[sl] == 1) & (s_[sl] >= minsh) & (ps >= lo) & (ps < hi)
        pvv = None
        if prev is not None and ok.any():
            j = np.where(ok)[0]
            kk = np.searchsorted(t, t[i0 + j] - prev_lag, side="right") - 1
            pv = np.where(kk >= 0, p_[a + np.maximum(kk, 0)], np.nan)
            good = (pv >= prev[0]) & (pv < prev[1])
            ok2 = np.zeros_like(ok); ok2[j[good]] = True
            pvv = dict(zip(j[good], pv[good]))
            ok = ok2
        j = np.argmax(ok)
        if not ok[j]:
            continue
        q = a + i0 + j
        row = [r.Index, t_[q], p_[q], s_[q], q, pvv[j] if pvv else np.nan]
        ka = np.where((k_[a:b] == 1) & (s_[a:b] >= minsh))[0]
        for L in lags:                                              # the first offer of S at least L s later (any price)
            z = ka[np.searchsorted(t[ka], t_[q] + L)] if len(ka) and np.searchsorted(t[ka], t_[q] + L) < len(ka) else -1
            row += [p_[a + z] if z >= 0 else np.nan, (t[z] - t_[q]) if z >= 0 else np.nan]
        out.append(row)
    e = pd.DataFrame(out, columns=["mi", "te", "pS", "sS", "row", "pv"] + [x for L in lags for x in (f"p{L}", f"d{L}")])
    e = e.join(m, on="mi")
    e["h"] = (e["T"] - e["te"]) / DAY
    e["lock"] = (np.maximum(e["closedTs"], e["te"] + 600) - e["te"]) / DAY
    return e


def dip(m, d1, d2, lo, hi, pmin, prev_lag=86400.0, lag=60, minsh=5, drop=0.0, expire=6 * 3600, prev_med=False):
    """DIP rule: S was >= pmin at the last trade at least prev_lag older; now an offer of S stands in [lo, hi) (and at least `drop` under that old price): ARM.  Entry = first offer in [lo, hi) at least `lag` seconds after the
    arming trade and at most `expire` after it (somebody else took the first one).  One entry a market."""
    out = []
    for r in m.itertuples():
        a, b = off[r.i], off[r.i + 1]
        t = t_[a:b]; ps = p_[a:b]
        i0, i1 = np.searchsorted(t, max(r.T - d1 * DAY, r.created or 0)), np.searchsorted(t, r.T - d2 * DAY)
        if i1 <= i0:
            continue
        off_ok = (k_[a:b] == 1) & (s_[a:b] >= minsh) & (ps >= lo) & (ps < hi)
        off_ok[:i0] = False; off_ok[i1:] = False
        j = np.where(off_ok)[0]
        if not len(j):
            continue
        kk = np.searchsorted(t, t[j] - prev_lag, side="right") - 1
        pv = np.where(kk >= 0, ps[np.maximum(kk, 0)], np.nan)
        g = (pv >= pmin) & (pv - ps[j] >= drop)
        j, pv = j[g], pv[g]
        if not len(j):
            continue
        # arm at the first one, enter at the first qualifying offer lag..expire later; re-arm at later ones when the first arming expired
        done = False
        w = 0
        while w < len(j) and not done:
            ta = t[j[w]]
            if lag == 0:
                z = w
            else:
                z = np.searchsorted(t[j], ta + lag)
            if z < len(j) and t[j[z]] <= ta + max(expire, lag):
                q = j[z]
                out.append((r.Index, ta, t[q], ps[q], s_[a + q], a + q, pv[z], ps[j[w]]))
                done = True
            else:
                w = np.searchsorted(t[j], ta + max(expire, lag), side="right") if lag else w + 1
    e = pd.DataFrame(out, columns=["mi", "ta", "te", "pS", "sS", "row", "pv", "pa"])
    e = e.join(m, on="mi")
    e["h"] = (e["T"] - e["te"]) / DAY
    e["lock"] = (np.maximum(e["closedTs"], e["te"] + 600) - e["te"]) / DAY
    return e
