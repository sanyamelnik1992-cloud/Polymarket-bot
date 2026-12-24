"""Last 24 h of the daily markets: where do public purchases below the chance by history earn? By hours left, price band and margin; t by day. Slope: outcome - price = b * (chance - price)
over all purchases (one a market-side per 10 minutes), day-clustered: b 0 = the market is right, 1 = the table is."""
import sys
import numpy as np
import pandas as pd
S = {"old": pd.read_pickle(sys.argv[1]), "new": pd.read_pickle(sys.argv[2])}
HB = ((0, 1), (1, 2), (2, 4), (4, 8), (8, 12), (12, 16), (16, 24))


def tday(q, days):
    g = q.groupby("E").pnl.sum().reindex(days, fill_value=0.0)
    return g.mean() / (g.std() / len(g) ** .5) if g.std() > 0 else np.nan


print("slope b (t by day)")
for a, b in HB:
    r = []
    for k, d in S.items():
        q = d[(d.tau >= a * 3600) & (d.tau < b * 3600) & (d.p >= .05) & (d.p <= .95)].copy()
        q["sl"] = q.t // 600
        q = q.drop_duplicates(["cid", "out", "sl"])
        x, y = (q.fair - q.p).to_numpy(), (q.won - q.p).to_numpy()
        B = (x * y).sum() / (x * x).sum()
        u = pd.Series(x * (y - B * x)).groupby(q.E.to_numpy()).sum()
        se = np.sqrt((u ** 2).sum()) / (x * x).sum()
        r.append(f"{k}: n {len(q):7d} b {B:+.2f} (t {B/se:+.1f}) sd(chance-price) {100*x.std():.1f} c")
    print(f"  {a:2d}-{b:2d} h  " + " | ".join(r))
for lo, hi, E in ((.05, .20, .03), (.20, .80, .03), (.20, .80, .05), (.80, .95, .03), (.80, .95, .05)):
    print(f"price {lo:.2f}-{hi:.2f}, margin >= {100*E:.0f} c after the fee, the first purchase per market side in the period")
    for a, b in HB:
        r = []
        for k, d in S.items():
            days = sorted(d.E.unique())
            q = d[(d.tau >= max(60, a * 3600)) & (d.tau < b * 3600) & (d.p >= lo) & (d.p < hi) & (d.edge >= E)].sort_values("t").drop_duplicates(["cid", "out"])
            r.append(f"{k}: {len(q)/len(days):5.1f}/day {100*q.pnl.mean():+6.2f} c t {tday(q, days):+5.1f} (promised {100*q.edge.mean():+5.1f}, median size {q.sz.median():.0f})" if len(q) > 20 else f"{k}: n {len(q)}")
        print(f"  {a:2d}-{b:2d} h  " + " | ".join(r))
print("top zone 0.95-0.99, chance >= 0.995, margin >= 0.5 c")
for a, b in HB:
    r = []
    for k, d in S.items():
        days = sorted(d.E.unique())
        q = d[(d.tau >= max(60, a * 3600)) & (d.tau < b * 3600) & (d.p >= .95) & (d.p < .9901) & (d.edge >= .005) & (d.fair >= .995)].sort_values("t").drop_duplicates(["cid", "out"])
        r.append(f"{k}: {len(q)/len(days):5.1f}/day lost {int((q.won < .5).sum())} of {len(q)} (table {100*(1-q.fair.mean()):.2f}%) {100*q.pnl.mean():+6.2f} c t {tday(q, days):+5.1f}" if len(q) > 20 else f"{k}: n {len(q)}")
    print(f"  {a:2d}-{b:2d} h  " + " | ".join(r))
