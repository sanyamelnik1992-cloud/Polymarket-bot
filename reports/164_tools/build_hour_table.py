"""config/hourly_tables.npz for the hourly "above K" bot (pmbot/bot/hours.py, reports/164): how far does the Binance price move until the full hour, in units of
sigma * sqrt(seconds left)? P(move <= x) by minutes left and by kind of hour (hours that start at 8, 9, 10 New York time move 1.5-2 times as far as the calm
hours before them promise), from every hour of 2023-01-03 .. 2026-03-17, BTC + ETH. The public trades the rule was checked on begin on 19 Mar 2026: they are NOT
in the table.

  python reports/161_tools/dl.py ...                       (the minute klines of data.binance.vision, once)
  python reports/164_tools/build_hour_table.py KLINES_DIR config/hourly_tables.npz

sigma is the one of reports/161: the larger of the 60 s returns of the last 6 h and 0.87 x those of the last hour."""
import calendar
import datetime
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from zoneinfo import ZoneInfo

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "161_tools"))
import hist  # noqa: E402

FIRST, LAST = (2023, 1, 3, 1, 0, 0), (2026, 3, 18, 0, 0, 0)       # ends of the first and the last hour (UTC)
SYMBOLS = ("BTCUSDT", "ETHUSDT")
NODES = (60, 45, 30, 22, 15, 11, 8, 6, 4, 3, 2)                   # minutes left; from 11 up the neighbouring minutes are pooled
US_HOURS = (8, 9, 10)
X = np.round(np.arange(-12.0, 12.0 + 1e-9, 0.02), 2)
NY = ZoneInfo("America/New_York")


def moves(sym):
    """hours x 60: ln(close of the hour / price m minutes before) / (sigma then * sqrt(60 m)), m = 60 .. 1."""
    t0, c = hist.load(sym)
    lc = np.log(c)
    r = np.diff(lc, prepend=np.nan)
    r2, ok = np.where(np.isfinite(r), r * r, 0.0), np.isfinite(r).astype(float)
    cs, cn = np.cumsum(r2), np.cumsum(ok)

    def rms(i, w):
        return np.sqrt((cs[i] - cs[i - w]) / np.maximum(cn[i] - cn[i - w], 1) / 60)
    ie = (np.arange(calendar.timegm(FIRST), calendar.timegm(LAST), 3600) - 60 - t0) // 60      # the candle that closes at the full hour
    out = []
    for m in range(60, 0, -1):
        s = np.maximum(rms(ie - m, 360), 0.87 * rms(ie - m, 60))
        out.append((lc[ie] - lc[ie - m]) / (s * np.sqrt(60.0 * m)))
    return np.stack(out, 1)


def main():
    hist.dl, out = sys.argv[1:3]
    ends = np.arange(calendar.timegm(FIRST), calendar.timegm(LAST), 3600)
    us = np.isin([datetime.datetime.fromtimestamp(int(e) - 3600, NY).hour for e in ends], US_HOURS)
    with ProcessPoolExecutor(2) as ex:
        ms = list(ex.map(moves, SYMBOLS))
    cdf = np.zeros((2, len(NODES), len(X)))
    for u in (0, 1):
        for i, n in enumerate(NODES):
            ks = [k for k in (n - 1, n, n + 1) if k <= 60] if n >= 11 else [n]
            v = np.concatenate([m[us == u, 60 - k] for m in ms for k in ks])
            v = np.sort(v[np.isfinite(v)])
            cdf[u, i] = np.searchsorted(v, X, side="right") / len(v)
    np.savez_compressed(out, x=X, nodes=np.array(NODES, float), cdf=cdf.astype(np.float32), hours=np.array([len(ends)]))
    print(f"{len(ends)} hours a coin, {os.path.getsize(out)} bytes")
    for u, nm in ((0, "other hours"), (1, "hours starting 8, 9, 10 New York time")):
        print(nm)
        for z in (0.5, 1.0, 2.0, 3.0):                                # the wrong side of a level z away, both directions averaged
            k, q = np.searchsorted(X, -z), np.searchsorted(X, z)
            print(f"  z {z}: " + "  ".join(f"{n}m {100 * (c[k] + 1 - c[q]) / 2:.2f}%" for n, c in zip(NODES, cdf[u])))


if __name__ == "__main__":
    main()
