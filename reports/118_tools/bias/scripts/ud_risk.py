import sys, math
import numpy as np, pandas as pd
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
import analysis_ud2 as A   # re-uses entries(); prints its own header lines
from analysis import cluster_mean
print("=======RISK")
for (W, lo, hi) in [(10, 0.85, 0.95), (20, 0.85, 0.95)]:
    g = A.entries(W, lo, hi, 0.01).copy()
    g["pnl20"] = 20.0 * g["roi"]            # $ per entry at a $20 stake
    d = g.groupby("day").agg(n=("win", "size"), losses=("win", lambda x: int((1 - x).sum())), pnl=("pnl20", "sum")).sort_index()
    sc = A.NPOP / A.NS                       # sample is 1/sc of the population
    print("\nW=%d p[%.2f,%.2f): entries=%d on %d days (sample); loss-count per day (sample): %s" % (W, lo, hi, len(g), len(d), d["losses"].value_counts().sort_index().to_dict()))
    print("  worst sample day: %.1f$ (%d losses of %d entries on %s); best %.1f$; share of days with a loss %.1f%%" % (d["pnl"].min(), d.loc[d["pnl"].idxmin(), "losses"], d.loc[d["pnl"].idxmin(), "n"], d["pnl"].idxmin(), d["pnl"].max(), 100 * (d["losses"] > 0).mean()))
    pop = d["pnl"] * sc                       # crude population-scaled daily P&L at $20/entry
    cum = pop.cumsum(); dd = (cum.cummax() - cum).max()
    print("  population-scaled (x%.1f) at $20/entry: mean %.2f $/day, worst day %.1f$, max drawdown %.1f$, days>0 %.0f%%" % (sc, pop.mean(), pop.min(), dd, 100 * (pop > 0).mean()))
    g["month"] = g["day"].str[:7]
    print("  by month (n, roi):", {k: (int(v["n"]), round(v["roi"], 3)) for k, v in g.groupby("month").agg(n=("win", "size"), roi=("roi", "mean")).iterrows()})
    for typ, gg in g.groupby("typ"):
        mu, se = cluster_mean(gg["roi"].values, gg["day"].values); print("  type %s: n=%d win=%.3f roi=%+.3f t=%+.2f" % (typ, len(gg), gg["win"].mean(), mu, mu / se if se > 0 else float("nan")))
    for nm, gg in (("h1", g[g["T"] < g["T"].median()]), ("h2", g[g["T"] >= g["T"].median()])):
        mu, se = cluster_mean(gg["roi"].values, gg["day"].values); print("  %s: n=%d win=%.3f roi=%+.3f se=%.3f t=%+.2f" % (nm, len(gg), gg["win"].mean(), mu, se, mu / se if se > 0 else float("nan")))
    r = g[g["T"] >= pd.Timestamp("2026-08-01", tz="UTC").timestamp()]
    mu, se = cluster_mean(r["roi"].values, r["day"].values); print("  since 1 Aug 2026: n=%d win=%.3f roi=%+.3f t=%+.2f" % (len(r), r["win"].mean(), mu, mu / se if se > 0 else float("nan")))
