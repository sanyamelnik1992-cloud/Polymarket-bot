"""config/daily_tables.npz for the daily 12:00 ET bot (pmbot/bot/daily.py, reports/162): how far does the Binance price really move until the end, in units of
sigma * sqrt(seconds left)? P(move <= x) by minutes left, from every day of 2023-01-03 .. 2026-10-31, 4 coins, the last 2 h before 12:00 New York time. The sample
the rule was checked on (5 Nov - 22 Dec 2026, reports/161) is NOT in the table.

  python reports/161_tools/dl.py ...                       (the minute klines of data.binance.vision, once)
  python reports/162_tools/build_table.py KLINES_DIR config/daily_tables.npz

sigma is the one of reports/161: the larger of the 60 s returns of the last 6 h and 0.87 x those of the last hour (0.87 = the usual ratio of the 1 s returns)."""
import datetime
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "161_tools"))
import hist  # noqa: E402

FIRST, LAST = datetime.date(2023, 1, 3), datetime.date(2026, 10, 31)
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT")
BUCKETS = ((0, 30), (30, 60), (60, 90), (90, 110), (110, 119))      # minutes after (end - 2 h)
X = np.round(np.arange(-12.0, 12.0 + 1e-9, 0.02), 2)


def moves(sym):
    """days x 120 minutes: ln(close at 12:00 ET / price now) / (sigma now * sqrt(seconds left))."""
    t0, c = hist.load(sym)
    lc = np.log(c)
    r = np.diff(lc, prepend=np.nan)
    r2, ok = np.where(np.isfinite(r), r * r, 0.0), np.isfinite(r).astype(float)
    cs, cn = np.cumsum(r2), np.cumsum(ok)

    def rms(i, w):
        return np.sqrt((cs[i] - cs[i - w]) / np.maximum(cn[i] - cn[i - w], 1) / 60)
    out, d = [], FIRST
    while d <= LAST:
        end = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=hist.NY).timestamp())
        ie = (end - 60 - t0) // 60                                  # the candle that closes at the end
        idx = ie - np.arange(120, 0, -1)
        if idx[0] - 400 > 0 and np.isfinite(lc[idx]).all() and np.isfinite(lc[ie]):
            s = np.maximum(rms(idx, 360), 0.87 * rms(idx, 60))
            out.append((lc[ie] - lc[idx]) / (s * np.sqrt(np.arange(7200, 0, -60.0))))
        d += datetime.timedelta(days=1)
    return np.vstack(out)


def main():
    hist.dl, out = sys.argv[1:3]
    with ProcessPoolExecutor(4) as ex:
        m = np.vstack(list(ex.map(moves, SYMBOLS)))
    cdf = []
    for a, b in BUCKETS:
        s = np.sort(m[:, a:b].ravel())
        cdf.append(np.searchsorted(s, X, side="right") / len(s))
    np.savez_compressed(out, x=X, mids=np.array([(a + b) / 2 for a, b in BUCKETS]), cdf=np.array(cdf), days=np.array([len(m)]),
                        first=np.array([str(FIRST)]), last=np.array([str(LAST)]))
    print(f"{len(m)} coin-days, {os.path.getsize(out)} bytes")
    for z in (2.0, 2.5, 3.0, 3.5, 4.0):                            # the wrong side of a level z away, both directions averaged
        k, q = np.searchsorted(X, -z), np.searchsorted(X, z)
        print(f"z {z}: " + "  ".join(f"{100 * (c[k] + 1 - c[q]) / 2:.2f}%" for c in cdf))


if __name__ == "__main__":
    main()
