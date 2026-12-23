import sys, numpy as np, pandas as pd
for f in sys.argv[1:]:
    d = pd.read_pickle(f).sort_values("t"); d = d[(d.p <= .995) & (d.tau > 60)]
    for fm, em in ((.985, .003), (.97, .01)):
        e = d[(d.fair >= fm) & (d.edge >= em)].drop_duplicates("cid"); day = e.groupby("E").pnl.sum(); h = np.sort(e.E.unique()); mid = h[len(h)//2]
        a, b = e[e.E < mid], e[e.E >= mid]
        print(f.split("/")[-1][:16], f"шанс>={fm} запас>={100*em:.1f}ц: рынков {len(e)}, проиграно {int((1-e.won).sum())}, ждём {100*e.edge.mean():+.2f} ц, вышло {100*e.pnl.mean():+.2f} ц (t {day.mean()/(day.std()/len(day)**.5):.1f}) | половины {100*a.pnl.mean():+.2f} / {100*b.pnl.mean():+.2f} ц |", ", ".join(f"{k[0][:2]}-{k[1]} {len(g)}/{int((1-g.won).sum())} {100*g.pnl.mean():+.1f}" for k, g in e.groupby(["kind", "coin"])))
