"""Daily 12:00 ET markets: first public purchase per market side whose price is EDGE under the chance by history (after the fee), by price band; old = 1 Jun - 4 Nov, new = 5 Nov - 22 Dec."""
import sys
import numpy as np
import pandas as pd
S = {"old": pd.read_pickle(sys.argv[1]), "new": pd.read_pickle(sys.argv[2])}
BANDS = ((.02, .10), (.10, .20), (.20, .35), (.35, .50), (.50, .65), (.65, .80), (.80, .90), (.90, .95), (.95, .98), (.98, .9901))


def stat(q, days):
    if len(q) < 8:
        return f"n {len(q):4d}" + " " * 45
    g = q.groupby("E").pnl.sum().reindex(days, fill_value=0.0)
    return f"n {len(q):4d} lost {100*(1-q.won.mean()):5.1f}% {100*q.pnl.mean():+6.2f} c t {g.mean()/(g.std()/len(g)**.5):+5.1f} promised {100*q.edge.mean():+5.1f}"


for k, d in S.items():
    d["pnl"] = d.won - d.p - .01 * d.p * (1 - d.p)
    print(k, len(d), "purchases", d.E.nunique(), "days")
for lo, hi in BANDS:
    for e in ((.01, .03, .05, .08) if hi <= .95 else (.0, .005, .01, .02)):
        r = []
        for k, d in S.items():
            days = sorted(d.E.unique())
            q = d[(d.p >= lo) & (d.p < hi) & (d.edge >= e) & (d.tau > 60)].sort_values("t").drop_duplicates(["cid", "out"])
            r.append(stat(q, days))
        print(f"{lo:.2f}-{hi:.2f} edge >= {100*e:3.1f} c | old {r[0]} | new {r[1]}")
