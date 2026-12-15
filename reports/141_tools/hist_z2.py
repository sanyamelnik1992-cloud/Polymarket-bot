"""reports/141: the early rule on Binance by coin and z (first purchase of a window on the leading side 115-300 s before the end,
chain time, z at chain time - 4 like reports/107 with LAG 4), price 0.98-0.99, held to the end.
    python -I hist_z2.py ROWS.parquet [ROWS.parquet ...]"""
import sys
import numpy as np, pandas as pd
from scipy.stats import beta
import os
R = pd.concat([pd.read_parquet(f) for f in sys.argv[1:]])
ZC = os.environ.get("ZCOL", "z")
if ZC != "z":
    R["z"] = R[ZC]
print("z column:", ZC)
R = R[(R.kind == "15m") & (R.x >= 115) & (R.x <= 300)].drop_duplicates(["slug", "tb", "side", "price", "size"])
R["_o"] = -np.arange(len(R))
R = R.sort_values(["slug", "tb", "_o"], kind="stable")
fee = lambda p: 0.07 * p * (1 - p)
days = (R.start.max() - R.start.min()) / 86400 + 1 / 96
def cp(k, n):
    lo = 0.0 if k == 0 else beta.ppf(0.025, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(0.975, k + 1, n - k)
    return lo, hi
def pick(d, zmin, lo=0.98, hi=0.99):
    e = d[(d.z >= zmin) & (d.price >= lo - 1e-9) & (d.price <= hi + 1e-9)]
    return e.groupby("slug", sort=False).head(1)
def line(e, name):
    n = len(e)
    if not n:
        print(f"  {name:28} n    0"); return
    k = int((~e.won).sum()); a, b = cp(k, n); p = e.price.mean(); be = 1 - p - fee(p)
    pnl = e.won.astype(float) - e.price - fee(e.price)
    print(f"  {name:28} n {n:5d} ({n / days:4.1f}/day) lost {k:3d} = {100 * k / n:4.2f}% [{100 * a:4.2f}-{100 * b:4.2f}]  "
          f"b/e {100 * be:4.2f}%  c/share {100 * pnl.mean():+5.2f}  z med {e.z.median():.2f}")
print(f"{len(R.slug.unique())} windows, {days:.1f} days, {pd.to_datetime(R.start.min(), unit='s')} .. {pd.to_datetime(R.start.max(), unit='s')}")
for coin in ("btc", "eth", "sol", "xrp", "eth+sol+xrp"):
    d = R[R.asset.isin(coin.split("+"))]
    print(coin)
    for zmin in (1.75, 2.0, 2.25, 2.5, 3.0, 3.25):
        line(pick(d, zmin), f"z >= {zmin}")
    e = pick(d, 1.5)
    for a, b in ((1.5, 2.0), (2.0, 2.5), (2.5, 3.25), (3.25, 99)):
        line(e[(e.z >= a) & (e.z < b)], f"first z in [{a}, {b})")
