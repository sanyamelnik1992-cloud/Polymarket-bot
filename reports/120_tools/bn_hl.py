"""Binance spot 1 s klines -> OUT.npz with close / high / low per second from T0 (forward-filled close, NaN-free).

    python bn_hl.py FROM TO OUT.npz SYMBOL...        FROM / TO = YYYY-MM-DD (UTC, TO exclusive)

Daily zips from data.binance.vision (public), the days without a zip from the klines API. Cached in ./bn."""
import calendar
import io
import json
import os
import subprocess
import sys
import time
import zipfile

import numpy as np

FROM, TO, OUT, SYMS = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]


def day(s):
    y, m, d = map(int, s.split("-"))
    return calendar.timegm((y, m, d, 0, 0, 0))


T0, T1 = day(FROM), day(TO)
N = T1 - T0
os.makedirs("bn", exist_ok=True)
res = {"t0": T0}
for sym in SYMS:
    c = np.full(N, np.nan)
    h = np.full(N, np.nan)
    lo = np.full(N, np.nan)
    for d0 in range(T0, T1, 86400):
        ds = time.strftime("%Y-%m-%d", time.gmtime(d0))
        z = f"bn/{sym}-1s-{ds}.zip"
        if not os.path.exists(z):
            u = f"https://data.binance.vision/data/spot/daily/klines/{sym}/1s/{sym}-1s-{ds}.zip"
            subprocess.run(["curl", "-sS", "-m", "300", "-f", "-o", z, u], capture_output=True)
        if os.path.exists(z) and os.path.getsize(z) > 1000:
            with zipfile.ZipFile(z) as zf:
                raw = zf.read(zf.namelist()[0]).decode()
            a = np.loadtxt(io.StringIO(raw), delimiter=",", usecols=(0, 2, 3, 4), ndmin=2)
            ts = a[:, 0]
            ts = ts / 1e6 if ts[0] > 1e14 else ts / 1e3
            i = ts.astype(np.int64) - T0
            ok = (i >= 0) & (i < N)
            h[i[ok]], lo[i[ok]], c[i[ok]] = a[ok, 1], a[ok, 2], a[ok, 3]
        else:
            t = d0 * 1000
            end = min((d0 + 86400) * 1000, int(time.time() * 1000) - 5000)
            while t < end:
                r = subprocess.run(["curl", "-sS", "-m", "30", f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1s&startTime={t}&limit=1000"],
                                   capture_output=True, text=True).stdout
                try:
                    k = json.loads(r)
                except ValueError:
                    time.sleep(1)
                    continue
                if not k:
                    break
                for row in k:
                    i = int(row[0]) // 1000 - T0
                    if 0 <= i < N:
                        h[i], lo[i], c[i] = float(row[2]), float(row[3]), float(row[4])
                t = int(k[-1][0]) + 1000
        print(sym, ds, int(np.isfinite(c[d0 - T0:d0 - T0 + 86400]).sum()), flush=True)
    # forward-fill the close; a second without trades has no high / low (NaN stays: max / min skip it)
    idx = np.where(np.isfinite(c), np.arange(N), 0)
    np.maximum.accumulate(idx, out=idx)
    c = c[idx]
    res[sym + "_c"], res[sym + "_h"], res[sym + "_l"] = c, h, lo
np.savez_compressed(OUT, **res)
print("saved", OUT)
