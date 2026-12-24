"""Own re-computation of the 'dip of nothing-happens' rule, without the helper's engine.
python3 chk.py    fills: (a) somebody else's purchase >= 60 s later (as the helper), (b) an estimated ask (last trade; a hit bid + SPREAD) 60 s after the first sight, whoever trades"""
import numpy as np, pandas as pd, pickle, sys
D = "/tmp/claude-0/s/591621585521/scratchpad/night/agents/deadline/"; DAY = 86400.
def load(tag):
    Z = np.load(D + f"pack{tag}.npz"); M = pd.read_pickle(D + f"pack{tag}_meta.pkl"); return Z["t"].astype(float), Z["p"].astype(float), Z["s"].astype(float), Z["k"], Z["off"], M
def sim(tag, sel, mode, spread=.03, lag=60, lo=.65, hi=.85, pmin=.90, target=.93, minsh=5, te_min=None, d1=75, d2=3):
    t, p, s, k, off, M = load(tag); out = []
    for i, r in enumerate(M.itertuples()):
        if not sel(r): continue
        a, b = off[i], off[i + 1]; T, P, S, K = t[a:b], p[a:b], s[a:b], k[a:b]
        if len(T) < 2: continue
        t0, t1 = max(r.T - d1 * DAY, r.created or 0), r.T - d2 * DAY
        if te_min: t0 = max(t0, te_min)
        est = np.where(K == 1, P, P + spread) if mode == "est" else np.where(K == 1, P, np.nan)
        ok = (T >= t0) & (T <= t1) & (S >= minsh) & (est >= lo - 1e-6) & (est < hi - 1e-6)
        j = np.nonzero(ok)[0]
        if not len(j): continue
        old = np.searchsorted(T, T[j] - DAY, side="right") - 1; pv = np.where(old >= 0, P[np.maximum(old, 0)], 0.); j = j[pv >= pmin]
        if not len(j): continue
        ent = None
        if mode == "est":
            # poll one minute after every qualifying sight: the estimated ask then
            for q in j:
                z = np.searchsorted(T, T[q] + lag, side="right") - 1; e = P[z] if K[z] == 1 else P[z] + spread
                if lo - 1e-6 <= e < hi - 1e-6 and T[q] + lag <= t1: ent = (T[q] + lag, e, z); break
        else:
            if mode == "cons":
                for q in j:
                    z = np.searchsorted(T, T[q] + lag, side="right") - 1; e = max(P[q], P[z] if K[z] == 1 else P[z] + spread)
                    if lo - 1e-6 <= e < hi - 1e-6 and T[q] + lag <= t1: ent = (T[q] + lag, e, z); break
                j = j[:0]
            for q in j:
                w = j[(T[j] >= T[q] + lag) & (T[j] <= T[q] + 6 * 3600)]
                if len(w): ent = (T[w[0]], P[w[0]], w[0]); break
        if ent is None: continue
        te, pe, z = ent; fee = r.feer * pe * (1 - pe); hap = r.happened
        x = np.nonzero((T > te + 5) & (K == 1) & (P > target + .0005) & (S >= minsh))[0]
        if len(x): got, tout = target, T[x[0]]
        elif hap is None or hap != hap: got, tout = np.nan, np.nan
        else: got, tout = 1. - hap, max(r.closedTs, te + 600)
        out.append((r.id, te, pe, got, 1. - hap if hap == hap and hap is not None else np.nan, fee, (tout - te) / DAY, r.cl, r.theme, r.klass, r.topic, r.how, r.vol, r.q))
    return pd.DataFrame(out, columns="id te pe got won fee days cl theme klass topic how vol q".split())
def show(nm, x):
    x = x[x.got == x.got]
    if not len(x): print(nm, 0); return
    e = x.got - x.pe - x.fee; ret = e / (x.pe + x.fee); g = (e - e.mean()).groupby(x.cl.to_numpy()).sum(); se = np.sqrt((g ** 2).sum()) / len(x); h = x[x.won == x.won]; eh = h.won - h.pe - h.fee
    print(f"{nm:46s} n {len(x):4d} | lost {int((e < -.3).sum()):3d} ({100*(e<-.3).mean():4.1f}%) at {x.pe.mean():.3f} | {100*e.mean():+5.2f} c, t {e.mean()/se:+.1f}, {100*ret.mean():+5.2f}% a trade, {x.days.mean():.0f} days | held to the end {100*eh.mean():+5.2f} c")
ev = lambda r: r.klass in ("event", "sport")
if __name__ == "__main__":
    OCT = pd.Timestamp("2026-10-01", tz="UTC").timestamp(); JAN = pd.Timestamp("2026-12-23", tz="UTC").timestamp() + 29 * 3600
    sets = [("A 2024-10..2026-04", "75", lambda r: ev(r) and r.per == "A", None), ("B 2026-05..09", "75", lambda r: ev(r) and r.per == "B", None), ("C 2026-10-01..12-23", "75", lambda r: ev(r) and r.per == "C", OCT), ("C2 deadline later", "f", ev, OCT), ("Z before 2024-10", "z", ev, None)]
    import concurrent.futures as cf
    for nm, tag, sel, tm in sets:
        show(nm + "  others buy", sim(tag, sel, "buy", te_min=tm))
        for sp in (.03, .05): show(nm + f"  a minute after the first buyer, spread {sp:.2f}", sim(tag, sel, "cons", spread=sp, te_min=tm))
