"""reports/107: the table of the report - every family of the "decided outcome" rule on the public tape of 9-16 Nov and 17 Nov - 1 Dec.

  python summary.py ROWS_NOV.parquet ROWS_15M.parquet ROWS_1H.parquet [ROWS_4H.parquet ROWS_1D.parquet] [ROWS_5M.parquet]

Prints, per family: entries (a day), lost, the loss rate with a 95 % Wilson interval, the break-even loss rate at the prices paid, the
result per share and per day at 10 shares. Only the entries are counted that the same rule would take on the tape: the first purchase of
the leading outcome in the zone (see early_rows.py). The tape shows what others bought: it is an upper bound for the windows and a
rough one for the loss rate (the buyers may know more than a signal alone), so every row is a hypothesis for a paper unit, not a result.
"""
import math
import sys

import pandas as pd

from early_grid import fee, pick

FOUR = ["btc", "eth", "sol", "xrp"]
ALTS = ["bnb", "hype", "doge"]


def wilson(k, n, z=1.96):
    if not n:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - h) / d), (c + h) / d


def row(name, d, days, shares=10):
    n = len(d)
    if not n:
        return f"{name:52s}  no entries"
    lost = int((~d.won).sum())
    lo, hi = wilson(lost, n)
    be = ((1 - d.price - fee(d.price)) / (1 - fee(d.price))).mean()
    return (f"{name:52s} {n:5d} ({n / days:5.1f}/d) lost {lost:2d} = {100 * lost / n:4.2f}% [{100 * lo:4.2f}-{100 * hi:4.2f}] "
            f"b/e {100 * be:4.2f}%  {100 * d.pnl.mean():+5.2f} c/sh  ${shares * d.pnl.sum() / days:+6.2f}/d at {shares} sh")


def load(path):
    return pd.read_parquet(path) if path and path != "-" else None


if __name__ == "__main__":
    nov, d15, d1h = load(sys.argv[1]), load(sys.argv[2]), load(sys.argv[3])
    d4h = load(sys.argv[4]) if len(sys.argv) > 4 else None
    d1d = load(sys.argv[5]) if len(sys.argv) > 5 else None
    d5m = load(sys.argv[6]) if len(sys.argv) > 6 else None
    for label, k15, k1h, days in (("9-16 Nov (8 days)", nov[nov.kind == "15m"], nov[nov.kind == "1h"], 8.0),
                                  ("17 Nov - 1 Dec (15 days)", d15, d1h, 15.0)):
        print(f"\n=== {label}")
        print(row("15m live-like  z>=3.25 x120-300 .985-.99", pick(k15, 3.25, 120, 300, 0.985, 0.99, FOUR), days))
        print(row("15m z>=4     x120-300 .985-.99", pick(k15, 4.0, 120, 300, 0.985, 0.99, FOUR), days))
        print(row("15m z>=4     x120-600 .985-.99", pick(k15, 4.0, 120, 600, 0.985, 0.99, FOUR), days))
        print(row("15m z>=4     x62-600  .90-.99", pick(k15, 4.0, 62, 600, 0.90, 0.99, FOUR), days))
        print(row("15m z>=4.5   x62-600  .90-.99", pick(k15, 4.5, 62, 600, 0.90, 0.99, FOUR), days))
        print(row("1h  z>=3.5   x62-900  .985-.99 (4 coins)", pick(k1h, 3.5, 62, 900, 0.985, 0.99, FOUR), days))
        print(row("1h  z>=3.5   x62-900  .90-.99  (4 coins)", pick(k1h, 3.5, 62, 900, 0.90, 0.99, FOUR), days))
        print(row("1h  z>=4     x62-900  .90-.99  (4 coins)", pick(k1h, 4.0, 62, 900, 0.90, 0.99, FOUR), days))
    both15 = pd.concat([nov[nov.kind == "15m"], d15])
    both1h = pd.concat([nov[nov.kind == "1h"], d1h])
    print("\n=== 23 days together (9 Nov - 1 Dec)")
    print(row("15m live-like  z>=3.25 x120-300 .985-.99", pick(both15, 3.25, 120, 300, 0.985, 0.99, FOUR), 23.0))
    print(row("15m z>=4     x120-300 .985-.99", pick(both15, 4.0, 120, 300, 0.985, 0.99, FOUR), 23.0))
    print(row("15m z>=4     x120-600 .985-.99", pick(both15, 4.0, 120, 600, 0.985, 0.99, FOUR), 23.0))
    print(row("15m z>=4     x62-600  .90-.99", pick(both15, 4.0, 62, 600, 0.90, 0.99, FOUR), 23.0))
    print(row("15m z>=4     x62-600  .90-.99 alts", pick(d15, 4.0, 62, 600, 0.90, 0.99, ALTS), 15.0))
    print(row("1h  z>=3.5   x62-900  .90-.99  (4 coins)", pick(both1h, 3.5, 62, 900, 0.90, 0.99, FOUR), 23.0))
    print(row("1h  z>=3.5   x62-900  .90-.99  (7 coins, 17 Nov+)", pick(d1h, 3.5, 62, 900, 0.90, 0.99), 15.0))
    if d4h is not None:
        print(row("4h  z>=3.5   .90-.99  (7 coins, 17 Nov+)", pick(d4h, 3.5, 62, 10 ** 6, 0.90, 0.99), 15.0))
    if d1d is not None:
        print(row("1d  z>=3.5   .90-.99  (7 coins, 17 Nov+)", pick(d1d, 3.5, 62, 10 ** 6, 0.90, 0.99), 15.0))
    if d5m is not None:
        n5 = nov[nov.kind == "5m"]
        for z in (4.0, 4.5, 5.0):
            print(row(f"5m  z>={z} x62-240 .985-.99 9-16 Nov", pick(n5, z, 62, 240, 0.985, 0.99, FOUR), 8.0))
            print(row(f"5m  z>={z} x62-240 .985-.99 17 Nov+", pick(d5m, z, 62, 240, 0.985, 0.99, FOUR), 15.0))
