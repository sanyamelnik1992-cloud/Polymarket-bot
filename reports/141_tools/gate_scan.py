"""reports/141: a Binance confirmation gate z_h >= T for the early 15m rule, scanned over T on two replay months.
Entries: the first public purchase of a window 115-300 s before the end in the coin's live price band with z_h >= T
(ETH / SOL / XRP 0.98-0.99, BTC 0.991-0.995), at most 3 open windows a slot, 50 shares (BTC 30), held to the end
(no sale), live day stop = the first realized loss > $3 ends the UTC day. Public tape only.
The limits of 15 Dec (reports/137, 138: two windows a slot, 5 shares on every coin): GATE_M=2 GATE_SHARES=5.
    python -I gate_scan.py ROWS_H.parquet [ROWS_H.parquet ...]"""
import collections
import os
import sys

import numpy as np
import pandas as pd

X0, X1, RATE = 115, 300, 0.07
M = int(os.environ.get("GATE_M", "3"))                    # open windows a slot (2 since reports/137)
BAND = {"eth": (0.98, 0.99), "sol": (0.98, 0.99), "xrp": (0.98, 0.99), "btc": (0.991, 0.995)}
SHARES = {"eth": 50, "sol": 50, "xrp": 50, "btc": 30}
if os.environ.get("GATE_SHARES"):                         # one size for every coin (5 since reports/138)
    SHARES = {a: int(os.environ["GATE_SHARES"]) for a in SHARES}
TS = (0.0, 2.0, 2.25, 2.5, 2.6, 2.7, 2.75, 2.8, 2.9, 3.0, 3.25)
SPLIT = 1794787200                       # 16 Nov 2026 00:00 UTC


def fee(p):
    return RATE * p * (1 - p)


def entries(R, T):
    parts = []
    for a, (lo, hi) in BAND.items():
        d = R[(R.asset == a) & (R.x >= X0) & (R.x <= X1) & (R.price >= lo - 1e-9) & (R.price <= hi + 1e-9) & (R.z_h >= T)]
        parts.append(d.sort_values("tb").groupby("slug").head(1))
    return pd.concat(parts).sort_values("tb")


def run(E, daystop=True):
    res, stopped, open_slot, ev = [], {}, collections.Counter(), collections.defaultdict(list)
    for _, e in E.iterrows():
        day = int(e.tb // 86400)
        if day in stopped and e.tb >= stopped[day]:
            continue
        if open_slot[e.start] >= M:
            continue
        open_slot[e.start] += 1
        sh = SHARES[e.asset]
        buy = e.price + fee(e.price)
        pnl = sh * ((1.0 if e.won else 0.0) - buy)
        res.append((e.asset, e.start, day, bool(e.won), pnl, sh))
        if daystop and pnl < -3:
            stopped[day] = min(stopped.get(day, e.end), e.end)
    return pd.DataFrame(res, columns=["asset", "start", "day", "won", "pnl", "sh"])


def line(tag, r, days):
    dp = r.groupby("day").pnl.sum().reindex(range(days[0], days[1] + 1), fill_value=0.0)
    lost = int((~r.won).sum())
    return (f"{tag:>6}  n {len(r):4d} ({len(r) / len(dp):4.1f}/d) lost {lost:2d} ({100 * lost / max(1, len(r)):4.2f}%)  "
            f"c/sh {100 * r.pnl.sum() / max(1, r.sh.sum()):+5.2f}  total ${r.pnl.sum():+8.2f}  worst day ${dp.min():+7.2f}  "
            f"days<0 {int((dp < 0).sum()):2d}")


def main(files):
    R = pd.concat([pd.read_parquet(f) for f in files])
    R = R[(R.kind == "15m") & R.asset.isin(list(BAND))].drop_duplicates(["slug", "tb", "side", "price", "size"])
    R["month"] = np.where(R.tb < SPLIT, "16 Oct-15 Nov", "16 Nov-13 Dec")
    for mo, g in R.groupby("month"):
        days = (int(g.tb.min() // 86400), int(g.tb.max() // 86400))
        for coins in (("eth", "sol", "xrp"), ("eth",), ("sol",), ("xrp",), ("btc",)):
            print(f"\n== {mo}  {'+'.join(coins)}  (held to the end, live day stop)")
            gg = g[g.asset.isin(coins)]
            for T in TS:
                print("  " + line(f"z>={T}", run(entries(gg, T)), days))


if __name__ == "__main__":
    main(sys.argv[1:])
