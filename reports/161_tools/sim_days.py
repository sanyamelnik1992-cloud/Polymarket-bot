"""Real entry sets of the 48 tape days (coin, side, distance to the edges, minutes left, price) replayed on every day of 2023-01 .. 2026-10 with that day's
real joint move of the four coins: money a day at SHARES a market, bad days, months. History decides who loses, the tape only what was on sale."""
import sys, os, datetime
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hist
KL, PKL = sys.argv[1:3]; hist.dl = KL
C = ["bit", "eth", "sol", "xrp"]; SY = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT"]
def moves(sym):
    t0, c = hist.load(sym); lc = np.log(c); r = np.diff(lc, prepend=np.nan); r2 = np.where(np.isfinite(r), r * r, 0.0); ok = np.isfinite(r).astype(float); cs, cn = np.cumsum(r2), np.cumsum(ok)
    o = {}; d = datetime.date(2023, 1, 3)
    while d <= datetime.date(2026, 10, 31):
        E = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=hist.NY).timestamp()); ie = (E - 60 - t0) // 60; idx = ie - np.arange(120, 0, -1)
        if idx[0] - 400 > 0 and np.isfinite(lc[idx]).all() and np.isfinite(lc[ie]):
            s = np.maximum(np.sqrt((cs[idx] - cs[idx - 360]) / np.maximum(cn[idx] - cn[idx - 360], 1) / 60), 0.87 * np.sqrt((cs[idx] - cs[idx - 60]) / np.maximum(cn[idx] - cn[idx - 60], 1) / 60))
            o[d.toordinal()] = (lc[ie] - lc[idx]) / (s * np.sqrt(np.arange(7200, 0, -60.0)))
        d += datetime.timedelta(days=1)
    return o
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: mv = list(ex.map(moves, SY))
    days = sorted(set.intersection(*[set(m) for m in mv])); H = np.stack([[m[x] for m in mv] for x in days])      # days x coins x minutes
    print("дней истории", len(days))
    d = pd.read_pickle(PKL).sort_values("t"); d["z"] = np.where(d.kind == "above", np.where(d.out == "Yes", -d.zl, d.zl), np.where(d.out == "Yes", np.minimum(-d.zl, d.zh), np.maximum(d.zl, -d.zh)))
    d = d[(d.p <= .995) & (d.tau > 60)]
    zmin = np.where(d.kind == "above", 3.0, 2.5); okc = (d.kind == "range") | d.coin.isin(["bit", "eth"])
    R = {"как бумага сейчас (z, .95-.99)": d[(d.z >= zmin) & okc & (d.p >= .95) & (d.p <= .99)],
         "по истории: шанс >= .985, запас >= 0.3 ц": d[(d.fair >= .985) & (d.edge >= .003)],
         "по истории: шанс >= .98, запас >= 0.5 ц": d[(d.fair >= .98) & (d.edge >= .005)],
         "по истории: шанс >= .97, запас >= 1 ц": d[(d.fair >= .97) & (d.edge >= .01)],
         "по истории: шанс >= .95, запас >= 1 ц": d[(d.fair >= .95) & (d.edge >= .01)]}
    N = 10; allE = sorted(d.E.unique()); rng = np.random.default_rng(7)
    for name, x in R.items():
        e = x.drop_duplicates("cid"); tab = np.zeros((len(allE), len(days))); lost = np.zeros_like(tab); cost = np.zeros(len(allE)); real = []
        for i, E in enumerate(allE):
            g = e[e.E == E]; cost[i] = N * g.p.sum(); real.append(N * g.pnl.sum())
            for q in g.itertuples():
                m = H[:, C.index(q.coin), min(119, max(0, int(120 - q.tau / 60)))]; yes = (m > q.zl) & (m < q.zh); w = yes if q.out == "Yes" else ~yes
                tab[i] += N * (w - q.p - 0.01 * q.p * (1 - q.p)); lost[i] += ~w
        f = tab.ravel(); mo = np.array([rng.choice(f, 30).sum() for _ in range(20000)])
        print(f"\n{name}: рынков {len(e)} за {len(allE)} дней ({len(e)/len(allE):.1f} в день), в рынке за день ${cost.mean():.0f} (макс ${cost.max():.0f})")
        print(f"  на {N} акций: по истории {f.mean():+.2f}$ в день (разброс {f.std():.1f}), лента этих 48 дней {np.mean(real):+.2f}$ в день, худший день ленты {min(real):+.1f}$")
        print(f"  проигрывает {100*lost.sum()/(len(days)*len(e)):.2f}% рынков; дней с минусом {100*(f<0).mean():.1f}%; день хуже -$10: {100*(f<-10).mean():.1f}%, -$20: {100*(f<-20).mean():.2f}%, -$40: {100*(f<-40).mean():.2f}%; худший {f.min():.0f}$")
        print(f"  месяц: в среднем {mo.mean():+.0f}$, 5-й процентиль {np.percentile(mo,5):+.0f}$, месяц в минусе {100*(mo<0).mean():.0f}%")
