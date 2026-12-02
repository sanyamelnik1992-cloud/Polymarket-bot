"""reports/107: pick entries from the candidate table of `early_rows.py` and print what a variant of the rule would have done.

  python early_grid.py ROWS.parquet DAYS [kind] [asset,asset,...]

An entry = the earliest row of a window with z >= ZMIN, x (seconds to the end) in [XLO, XHI] and the price in [PLO, PHI]
(the purchase is on the leading outcome by construction). Result per share = won - price - fee (fee = 0.07 p (1 - p), a bit more than
the exchange's 0.05). Break-even loss rate at a price p = (1 - p - fee) / (1 - fee); at 0.99 about 0.95 %.
`depth` = the shares bought at the same or a better price within 5 s of the entry's trade (what a 10-share order could have met).
"""
import sys

import numpy as np
import pandas as pd


def fee(p):
    return 0.07 * p * (1 - p)


def pick(df, zmin, xlo, xhi, plo, phi, assets=None):
    m = (df.z >= zmin) & (df.x >= xlo) & (df.x <= xhi) & (df.price >= plo - 1e-9) & (df.price <= phi + 1e-9)
    if assets:
        m &= df.asset.isin(assets)
    d = df[m].sort_values("tb").groupby("slug", sort=False).head(1).copy()
    d["pnl"] = d.won.astype(float) - d.price - fee(d.price)
    return d


def line(name, d, days, shares=10):
    n = len(d)
    if not n:
        return f"{name:46s}  no entries"
    lost = int((~d.won).sum())
    be = ((1 - d.price - fee(d.price)) / (1 - fee(d.price))).mean()
    return (f"{name:46s} {n:5d} ({n / days:5.1f}/d) lost {lost:3d} ({100 * lost / n:5.2f}% vs b/e {100 * be:4.2f}%) "
            f"px {d.price.mean():.4f} {100 * d.pnl.mean():+6.2f} c/sh  ${shares * d.pnl.sum() / days:+7.2f}/d at {shares} sh")


def by_day(d):
    d = d.copy()
    d["day"] = pd.to_datetime(d.tb, unit="s").dt.strftime("%m-%d")
    g = d.groupby("day").agg(n=("pnl", "size"), lost=("won", lambda s: int((~s).sum())), pnl=("pnl", "sum"))
    return " ".join(f"{k}:{r.n}/{r.lost}/{10 * r.pnl:+.1f}" for k, r in g.iterrows())


if __name__ == "__main__":
    df = pd.read_parquet(sys.argv[1])
    days = float(sys.argv[2])
    if len(sys.argv) > 3:
        df = df[df.kind == sys.argv[3]]
    assets = sys.argv[4].split(",") if len(sys.argv) > 4 else None
    for z in (3.0, 3.5, 4.0, 5.0):
        d = pick(df, z, 0, 10 ** 6, 0.985, 0.99, assets)
        print(line(f"z>={z} 0.985-0.99 any time", d, days))
