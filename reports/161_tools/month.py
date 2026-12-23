"""An ordinary month of a rule at 10 shares: trades, losses, wins; by the four-year odds. One bet a level, $60 cap."""
import sys, os
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
def levels(q):
    lo, hi = q.lo, q.hi; o = []
    if q.kind == "above": return [(q.coin, lo, -1 if q.out == "Yes" else 1)]
    if q.out == "Yes":
        if np.isfinite(q.zl): o.append((q.coin, lo, -1))
        if np.isfinite(q.zh): o.append((q.coin, hi, 1))
        return o
    return [(q.coin, lo, 1)] if q.zl > 0 else [(q.coin, hi, -1)]
d = pd.read_pickle(sys.argv[1]).sort_values("t"); d = d[(d.p <= .995) & (d.p >= .85) & (d.tau > 60)]; allE = sorted(d.E.unique()); N = 10
z = np.where(d.kind == "above", np.where(d.out == "Yes", -d.zl, d.zl), np.where(d.out == "Yes", np.minimum(-d.zl, d.zh), np.maximum(d.zl, -d.zh)))
A4 = (z >= np.where(d.kind == "above", 3.0, 2.5)) & (d.p >= .95) & (d.p <= .99)
for nm, m in {"бумажное, 4 монеты": A4, "+ запас 0.3": A4 & (d.edge >= .003), "+ запас 0.5": A4 & (d.edge >= .005), "+ запас 0.7": A4 & (d.edge >= .007), ".985/.3": (d.fair >= .985) & (d.edge >= .003), ".97/.7": (d.fair >= .97) & (d.edge >= .007)}.items():
    x = d[m]; T = []
    for E in allE:
        used, spent, seen = set(), 0.0, set()
        for q in x[x.E == E].itertuples():
            L = levels(q)
            if q.cid in seen or spent + N * q.p > 60 or any(l in used for l in L): continue
            seen.add(q.cid); used.update(L); spent += N * q.p; T.append((E, q.kind, q.coin, q.p, q.fair, q.edge, q.won, q.tau, q.sz))
    t = pd.DataFrame(T, columns="E kind coin p fair edge won tau sz".split()); k = 30 / len(allE)
    print(f"{nm:20s}: в месяц сделок {len(t)*k:.0f}, проигрышей по истории {(1-t.fair).sum()*k:.2f} (1 из {len(t)/(1-t.fair).sum():.0f}; по 2026 году х1.15: 1 из {len(t)/(1-t.fair).sum()/1.15:.0f}), выигрыш {100*(1-t.p-0.01*t.p*(1-t.p)).mean()/100*N:.2f}$, проигрыш {-(t.p*N).mean():.2f}$, месяц {t.edge.sum()*N*k:+.1f}$ (2026: {((t.edge-0.15*(1-t.fair)).sum())*N*k:+.1f}$), вышло {((t.won-t.p-0.01*t.p*(1-t.p)).sum())*N*k:+.1f}$; дней без сделок {len(allE)-t.E.nunique()} из {len(allE)}; минут до конца медиана {t.tau.median()/60:.0f}; above/range {(t.kind=='above').sum()}/{(t.kind=='range').sum()}")
