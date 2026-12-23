"""Honest odds with two more facts the bot sees: the move of the last 10 minutes toward the level and the volatility of the last 10 minutes.
Logistic fit of "the 12:00 ET close is beyond a level z away" on 2023-01 .. 2025-12, checked on 2026-01 .. 10 (never seen), then the tape of Nov - Dec."""
import sys, os, datetime
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hist
KL, K1S, PKL, OUT = sys.argv[1:5]; hist.dl = KL
SY = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT"]; Z = np.array([0.25, 0.75, 1.25, 1.75, 2.25, 2.75, 3.25, 4.0, 5.0])
def raw(sym):
    t0, c = hist.load(sym); lc = np.log(c); r = np.diff(lc, prepend=np.nan); r2 = np.where(np.isfinite(r), r * r, 0.0); ok = np.isfinite(r).astype(float); cs, cn = np.cumsum(r2), np.cumsum(ok)
    sig = lambda i, w: np.sqrt((cs[i] - cs[i - w]) / np.maximum(cn[i] - cn[i - w], 1) / 60)
    o, S = [], {}; d = datetime.date(2023, 1, 3)
    while d <= datetime.date(2026, 12, 22):
        E = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=hist.NY).timestamp()); ie = (E - 60 - t0) // 60; idx = ie - np.arange(120, 0, -1)
        if idx[0] - 400 > 0 and np.isfinite(lc[idx]).all() and np.isfinite(lc[ie]):
            s = np.maximum(sig(idx, 360), 0.87 * sig(idx, 60)); tau = np.arange(7200, 0, -60.0)
            if d <= datetime.date(2026, 10, 31):
                o.append(np.column_stack([np.full(120, d.toordinal()), (lc[ie] - lc[idx]) / (s * np.sqrt(tau)), sig(idx, 10) / s, (lc[idx] - lc[idx - 10]) / (s * np.sqrt(600.0)), tau]))
            else:
                i0 = (E - 7260 - 60 - t0) // 60; k = np.arange(i0, i0 + 125); s = np.maximum(sig(k, 360), 0.87 * sig(k, 60)); S[E] = (s, sig(k, 10) / s, (lc[k] - lc[k - 10]) / (s * np.sqrt(600.0)))
        d += datetime.timedelta(days=1)
    return np.vstack(o), S
def feats(z, tau, rat, tow):                                   # tow = the last 10 minutes' move toward the level, in sigmas
    lt = np.log(np.clip(tau, 60, 7200) / 1800.0); lr = np.log(np.clip(rat, 0.25, 4)); m = np.clip(tow, -4, 4); mp, mn = np.maximum(m, 0), np.maximum(-m, 0); z = np.clip(z, -6, 8)
    return np.column_stack([np.ones_like(z), z, z * z, np.maximum(z - 2.5, 0) ** 2, lt, lt * lt, z * lt, lr, np.maximum(lr, 0), lr * z, mp, mn, mp * z, mp * lt, lr * lt])
def fit(X, y, w=None, it=12, l2=1.0):
    b = np.zeros(X.shape[1])
    for _ in range(it):
        p = 1 / (1 + np.exp(-np.clip(X @ b, -30, 30))); g = X.T @ (y - p) - l2 * b; H = (X * (p * (1 - p))[:, None]).T @ X + l2 * np.eye(len(b)); st = np.linalg.solve(H, g); b += st
        if np.abs(st).max() < 1e-6: break
    return b
def pred(b, z, tau, rat, tow):
    """P(the close is beyond a level z sigma away); a level already behind the price (z < 0) is the complement seen from the other side."""
    s = np.where(z >= 0, 1.0, -1.0); p = 1 / (1 + np.exp(-np.clip(feats(np.abs(z), tau, rat, s * tow) @ b, -30, 30)))
    return np.where(z >= 0, p, 1 - p)
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: P = list(ex.map(raw, SY))
    A = np.vstack([p[0] for p in P]); day, mv, rat, mom, tau = A.T
    tr = day <= datetime.date(2025, 12, 31).toordinal(); keep = (np.arange(len(A)) % 3 == 0)
    def stack(k):
        X, y = [], []
        for z in Z:
            for sg in (1, -1):                                  # level above (loses on a rise) / below
                X.append(feats(np.full(k.sum(), z), tau[k], rat[k], sg * mom[k])); y.append((sg * mv[k] > z).astype(float))
        return np.vstack(X), np.concatenate(y)
    X, y = stack(tr & keep); b = fit(X, y); print("обучение: строк", len(y))
    te = ~tr
    print("проверка на 2026-01..10 (модель их не видела): предсказано / вышло, %")
    for z in (2.0, 2.5, 3.0):
        for nm, k in (("всё", te), ("цена шла к уровню > 1 сигмы", None), ("всплеск > 1.5", te & (rat > 1.5)), ("тихо < 0.8, не к уровню", None), ("последние 10 мин", te & (tau <= 600))):
            pp, yy = [], []
            for sg in (1, -1):
                q = k if k is not None else (te & (sg * mom > 1) if "шла" in nm else te & (rat < .8) & (sg * mom < .5))
                pp.append(pred(b, np.full(q.sum(), z), tau[q], rat[q], sg * mom[q])); yy.append(sg * mv[q] > z)
            pp, yy = np.concatenate(pp), np.concatenate(yy); print(f"  z={z}: {nm}: {100*pp.mean():.2f} / {100*yy.mean():.2f}", end=";")
        print()
    X, y = stack(keep); b = fit(X, y); np.save(OUT + ".coef.npy", b)          # the final fit: all of 2023-01 .. 2026-10
    d = pd.read_pickle(PKL).sort_values("t").reset_index(drop=True); C = {"bit": 0, "eth": 1, "sol": 2, "xrp": 3}; LAG = 4
    k = ((d.t - LAG - (d.E - 7260)) // 60).to_numpy().astype(int); ra, mo = np.zeros(len(d)), np.zeros(len(d))
    for i, q in enumerate(zip(d.coin, d.E, k)):
        s = P[C[q[0]]][1][q[1]]; ra[i], mo[i] = s[1][q[2]], s[2][q[2]]
    up = np.where(np.isfinite(d.zh), pred(b, d.zh.to_numpy(), d.tau.to_numpy(float), ra, mo), 0.0)            # closes above hi
    dn = np.where(np.isfinite(d.zl), pred(b, -d.zl.to_numpy(), d.tau.to_numpy(float), ra, -mo), 0.0)          # closes below lo
    py = np.clip(1 - up - dn, 0, 1); d["fair0"], d["edge0"] = d.fair, d.edge
    d["fair"] = np.where(d.out == "Yes", py, 1 - py); d["edge"] = d.fair - d.p - 0.01 * d.p * (1 - d.p); d["rat"], d["mom"] = ra, mo
    d.to_pickle(OUT)
    x = d[(d.fair > .9) & (d.p <= .995)]; print("\nлента: честный шанс новой модели против исхода"); print(x.groupby(pd.cut(x.fair, [.9, .95, .97, .98, .99, .995, 1.0]), observed=True).apply(lambda g: pd.Series(dict(сделок=len(g), рынков=g.cid.nunique(), модель=g.fair.mean(), старая_таблица=g.fair0.mean(), вышло=g.won.mean(), цена=g.p.mean()))).round(4).to_string())
