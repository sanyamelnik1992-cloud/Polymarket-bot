"""Favourites 0.70-0.95 of the last 2 h, 8 c (5 c) below the chance by history, and the top zone, with a Binance price 4 / 34 / 64 s before the trade's stamp; and only what a SECOND buyer got."""
import sys
import numpy as np
import pandas as pd
S = sys.argv[1]
F = {4: (f"{S}/night/daily_old/fair_l4.pkl", f"{S}/day_fair2.pkl"), 34: (f"{S}/night/daily_old/fair_l34.pkl", f"{S}/day_fair_l30.pkl"), 64: (f"{S}/night/daily_old/fair_l64.pkl", f"{S}/day_fair_l60.pkl")}


def st(q, days):
    g = q.groupby("E").pnl.sum().reindex(days, fill_value=0.0)
    return f"n {len(q):3d} lost {int((q.won < .5).sum()):3d} {100*q.pnl.mean():+6.2f} c t {g.mean()/(g.std()/len(g)**.5):+4.1f}" if len(q) > 4 else f"n {len(q)}"


for lo, hi, e, f0 in ((.70, .95, .08, 0), (.70, .95, .05, 0), (.20, .70, .08, 0), (.95, .9901, .005, .995)):
    print(f"{lo:.2f}-{hi:.2f} margin >= {100*e:.1f} c, chance >= {f0}")
    for L, fs in F.items():
        r = []
        for k, f in zip(("old", "new"), fs):
            d = pd.read_pickle(f)
            d["pnl"] = d.won - d.p - .01 * d.p * (1 - d.p)
            days = sorted(d.E.unique())
            q = d[(d.p >= lo) & (d.p < hi) & (d.edge >= e) & (d.fair >= f0) & (d.tau > 60)].sort_values("t")
            one = q.drop_duplicates(["cid", "out"])
            t1 = one.set_index(["cid", "out"]).t
            q2 = q.copy()
            q2["t1"] = [t1[c, o] for c, o in zip(q2.cid, q2.out)]
            q2 = q2[q2.t >= q2.t1 + 2].drop_duplicates(["cid", "out"])
            r.append(f"{k}: {st(one, days)}, size {one.sz.median():.0f} | still there >= 2 s later: {st(q2, days)}, median {(q2.t - q2.t1).median():.0f} s")
        print(f"   Binance {L} s before: " + " || ".join(r))
