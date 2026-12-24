"""Binance 1 s closes of whole days -> bn/SYM-DAY.npy (86400 floats, index = second of the UTC day the kline OPENS at).

  python -I bn1s.py FROM TO        (days YYYY-MM-DD, TO exclusive; data.binance.vision)"""
import concurrent.futures as cf
import datetime
import io
import os
import sys
import urllib.request
import zipfile

import numpy as np
os.makedirs("bn", exist_ok=True)
a, b = (datetime.date.fromisoformat(x) for x in sys.argv[1:3])


def one(j):
    s, d = j
    p = f"bn/{s}-{d}.npy"
    if os.path.exists(p):
        return "ok"
    err = ""
    for _ in range(4):
        try:
            z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(f"https://data.binance.vision/data/spot/daily/klines/{s}/1s/{s}-1s-{d}.zip", timeout=90).read()))
            raw = z.read(z.namelist()[0])
            if raw[:4] == b"open":
                raw = raw.split(b"\n", 1)[1]
            x = np.genfromtxt(io.BytesIO(raw), delimiter=",", usecols=(0, 4))
            t = x[:, 0]
            t = (np.where(t > 1e14, t / 1e6, t / 1e3)).astype(np.int64) % 86400
            o = np.full(86400, np.nan)
            o[t] = x[:, 1]
            np.save(p, o)
            return "ok"
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__} {e}"
    return f"{s} {d} {err}"


days = [a + datetime.timedelta(days=i) for i in range((b - a).days)]
with cf.ProcessPoolExecutor(3) as ex:
    r = list(ex.map(one, [(s, d) for d in days for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT")]))
print("files", sum(x == "ok" for x in r), "failed", [x for x in r if x != "ok"][:6])
