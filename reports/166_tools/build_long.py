"""config/daily_long_tables.npz: like config/daily_tables.npz (reports/162_tools/build_table.py) but for 2-8 h before 12:00 New York time, with the sigma that scales such moves best on the
history alone (reports/163 section 4, hist24.py): the geometric mean of the 60 s returns of the last 1 h, 6 h, 24 h and 7 days. Every day of 2023-01-10 .. LAST, 4 coins.

  python build_long.py KLINES_DIR REPORTS161 OUT.npz [LAST=2026-10-31]"""
import datetime
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, sys.argv[2])
import hist  # noqa: E402

hist.dl = sys.argv[1]
FIRST = datetime.date(2023, 1, 10)
LAST = datetime.date.fromisoformat(sys.argv[4]) if len(sys.argv) > 4 else datetime.date(2026, 10, 31)
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT")
LEFT = ((720, 480), (480, 360), (360, 240), (240, 180), (180, 120), (120, 90))      # minutes left, from the earliest
X = np.round(np.arange(-12.0, 12.0 + 1e-9, 0.02), 2)


def moves(sym):
    t0, c = hist.load(sym)
    lc = np.log(c)
    r = np.diff(lc, prepend=np.nan)
    r2, ok = np.where(np.isfinite(r), r * r, 0.0), np.isfinite(r).astype(float)
    cs, cn = np.cumsum(r2), np.cumsum(ok)
    out, d = [], FIRST
    m = np.arange(720, 90, -1)                                              # minutes left
    while d <= LAST:
        end = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=hist.NY).timestamp())
        ie = (end - 60 - t0) // 60
        i = ie - m
        if i[0] > 10080 and ie < len(lc) and np.isfinite(lc[i]).all() and np.isfinite(lc[ie]):
            g = np.ones(len(i))
            for w in (60, 360, 1440, 10080):
                g *= (cs[i] - cs[i - w]) / np.maximum(cn[i] - cn[i - w], 1) / 60
            out.append((lc[ie] - lc[i]) / (g ** 0.125 * np.sqrt(m * 60.0)))
        d += datetime.timedelta(days=1)
    return np.vstack(out)


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex:
        M = np.vstack(list(ex.map(moves, SYMBOLS)))
    cdf = []
    for a, b in LEFT:
        s = np.sort(M[:, 720 - a:720 - b].ravel())
        cdf.append(np.searchsorted(s, X, side="right") / len(s))
    np.savez_compressed(sys.argv[3], x=X, mids=np.array([120 - (a + b) / 2 for a, b in LEFT]), cdf=np.array(cdf), days=np.array([len(M)]),
                        first=np.array([str(FIRST)]), last=np.array([str(LAST)]), sigma=np.array(["geo"]))
    print(f"{len(M)} coin-days, {os.path.getsize(sys.argv[3])} bytes, mids {[120 - (a + b) / 2 for a, b in LEFT]}")
    for z in (2.0, 2.5, 3.0, 3.5, 4.0, 5.0):
        k, q = np.searchsorted(X, -z), np.searchsorted(X, z)
        print(f"z {z}: " + "  ".join(f"{100 * (c[k] + 1 - c[q]) / 2:.2f}%" for c in cdf))
