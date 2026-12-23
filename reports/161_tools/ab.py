"""The paper rule as it is, the same with the honest-chance filter, and the new rule: one bet a level, money cap, 10 shares. Tape + four years of history."""
import sys, os, json, datetime
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sim_days as sd, hist
from final import levels
if __name__ == "__main__":
    KL, PKL, RA = sys.argv[1:4]; hist.dl = KL
    with ProcessPoolExecutor(4) as ex: mv = list(ex.map(sd.moves, sd.SY))
    days = sorted(set.intersection(*[set(m) for m in mv])); H = np.stack([[m[x] for m in mv] for x in days]); rng = np.random.default_rng(7); N = 10
    d = pd.read_pickle(PKL).sort_values("t"); d = d[(d.p <= .995) & (d.p >= .85) & (d.tau > 60)]; allE = sorted(d.E.unique())
    z = np.where(d.kind == "above", np.where(d.out == "Yes", -d.zl, d.zl), np.where(d.out == "Yes", np.minimum(-d.zl, d.zh), np.maximum(d.zl, -d.zh)))
    A = (z >= np.where(d.kind == "above", 3.0, 2.5)) & ((d.kind == "range") | d.coin.isin(["bit", "eth"])) & (d.p >= .95) & (d.p <= .99); A4 = (z >= np.where(d.kind == "above", 3.0, 2.5)) & (d.p >= .95) & (d.p <= .99)
    R = {"бумажное правило": A, "то же, 4 монеты": A4, "бумажное + запас>=0.3ц": A & (d.edge >= .003), "4 монеты + запас>=0.3ц": A4 & (d.edge >= .003), "4 монеты + запас>=0.5ц": A4 & (d.edge >= .005), "4 монеты + запас>=0.7ц": A4 & (d.edge >= .007),
         "новое .985/.3": (d.fair >= .985) & (d.edge >= .003), "новое .97/.7": (d.fair >= .97) & (d.edge >= .007), "новое .97/.7, цена>=.95": (d.fair >= .97) & (d.edge >= .007) & (d.p >= .95)}
    for nm, m in R.items():
        x = d[m]
        for cap in (60,):
            tab = np.zeros((len(allE), len(days))); real, cost, n, ls, ex_ = [], [], 0, 0, 0.0
            for i, E in enumerate(allE):
                used, spent, seen, r = set(), 0.0, set(), 0.0
                for q in x[x.E == E].itertuples():
                    if q.cid in seen or spent + N * q.p > cap: continue
                    L = levels(q)
                    if any(l in used for l in L): continue
                    seen.add(q.cid); used.update(L); spent += N * q.p; n += 1; r += N * q.pnl; ls += not q.won; ex_ += q.edge
                    mm = H[:, sd.C.index(q.coin), min(119, max(0, int(120 - q.tau / 60)))]; yes = (mm > q.zl) & (mm < q.zh); w = yes if q.out == "Yes" else ~yes
                    tab[i] += N * (w - q.p - 0.01 * q.p * (1 - q.p))
                real.append(r); cost.append(spent)
            f = tab.ravel(); mo = np.array([rng.choice(f, 30).sum() for _ in range(20000)]); real = np.array(real)
            print(f"{nm:26s}: {n/len(allE):4.1f}/день ${np.mean(cost):3.0f} | история {f.mean():+.2f}$/день, минус-дней {100*(f<0).mean():.1f}%, хуже -10$: {100*(f<-10).mean():.2f}%, -20$: {100*(f<-20).mean():.2f}%, худший {f.min():+.0f}$ | месяц ср {mo.mean():+.0f}$, 5% {np.percentile(mo,5):+.0f}$, в минусе {100*(mo<0).mean():.0f}% | лента: рынков {n}, проиграно {ls}, {real.mean():+.2f}$/день, t {real.mean()/(real.std()/len(real)**.5):.1f}")
    J = json.load(open(RA)); P = pd.DataFrame([dict(u=r["unit"][6:], key=r["key"], pnl=float(r["pnl"]), sh=float(r["up"]) + float(r["down"]), cost=float(r["cost"])) for r in J if r["unit"] in ("pmbot-range", "pmbot-above")])
    P["day"] = pd.to_datetime(P.key.str.rsplit("-", n=1).str[1].astype(int) + 86400, unit="s").dt.date
    for u, g in P.groupby("u"):
        q = g.groupby("day").agg(n=("key", "size"), sh=("sh", "sum"), cost=("cost", "sum"), pnl=("pnl", "sum"))
        print(u, f"бумага: рынков {len(g)}, дней {len(q)}, акций на рынок медиана {g.sh.median():.0f} (четверти {g.sh.quantile(.25):.0f}/{g.sh.quantile(.75):.0f}), куплено на ${q.cost.mean():.0f} в день, прибыль {q.pnl.mean():+.1f}$/день = {100*g.pnl.sum()/g.cost.sum():.2f}% от денег")
