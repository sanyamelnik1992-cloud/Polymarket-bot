"""Like sim_days.py, with the design for real money: one entry a market, never the same level twice (above K "Yes" = range below K "No" = one bet), at most CAP $ open."""
import sys, os
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sim_days as sd, hist
def levels(q):                                              # (coin, level, +1 = loses when the price rises through it / -1 = falls)
    lo, hi = q.lo, q.hi; o = []
    if q.kind == "above": return [(q.coin, lo, -1 if q.out == "Yes" else 1)]
    if q.out == "Yes":
        if np.isfinite(q.zl): o.append((q.coin, lo, -1))
        if np.isfinite(q.zh): o.append((q.coin, hi, 1))
        return o
    return [(q.coin, lo, 1)] if q.zl > 0 else [(q.coin, hi, -1)]
if __name__ == "__main__":
    KL, PKL = sys.argv[1:3]; hist.dl = KL
    with ProcessPoolExecutor(4) as ex: mv = list(ex.map(sd.moves, sd.SY))
    days = sorted(set.intersection(*[set(m) for m in mv])); H = np.stack([[m[x] for m in mv] for x in days])
    d = pd.read_pickle(PKL).sort_values("t"); d = d[(d.p <= .995) & (d.p >= .85) & (d.tau > 60)]; allE = sorted(d.E.unique()); rng = np.random.default_rng(7); N = 10
    print(f"{'правило':34s} {'потолок':>7s} | в день: рынков, $ в рынке | история $/день (сд) | лента $/день, худший | дней хуже -10/-20/-30$ | месяц: 5%-худший, в минусе")
    for fm, em in ((.985, .003), (.98, .005), (.97, .007), (.97, .01), (.96, .01), (.95, .01), (.95, .015), (.93, .015)):
        x = d[(d.fair >= fm) & (d.edge >= em)]
        for cap in (60, 100):
            tab = np.zeros((len(allE), len(days))); real, cost, n = [], [], 0
            for i, E in enumerate(allE):
                used, spent, seen, r = set(), 0.0, set(), 0.0
                for q in x[x.E == E].itertuples():
                    if q.cid in seen or spent + N * q.p > cap: continue
                    L = levels(q)
                    if any(l in used for l in L): continue
                    seen.add(q.cid); used.update(L); spent += N * q.p; n += 1; r += N * q.pnl
                    m = H[:, sd.C.index(q.coin), min(119, max(0, int(120 - q.tau / 60)))]; yes = (m > q.zl) & (m < q.zh); w = yes if q.out == "Yes" else ~yes
                    tab[i] += N * (w - q.p - 0.01 * q.p * (1 - q.p))
                real.append(r); cost.append(spent)
            f = tab.ravel(); mo = np.array([rng.choice(f, 30).sum() for _ in range(20000)])
            print(f"шанс>={fm} запас>={100*em:.1f}ц{'':12s} ${cap:<6d} | {n/len(allE):4.1f}  ${np.mean(cost):3.0f} | {f.mean():+.2f} ({f.std():.1f}) | {np.mean(real):+.2f}, {min(real):+.0f} | {100*(f<-10).mean():.1f}% {100*(f<-20).mean():.2f}% {100*(f<-30).mean():.2f}% | {np.percentile(mo,5):+.0f}$, {100*(mo<0).mean():.0f}%")
