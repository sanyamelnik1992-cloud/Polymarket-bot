import sys, os, urllib.request, concurrent.futures as cf, datetime, zipfile, io
import numpy as np
from zoneinfo import ZoneInfo
out = sys.argv[1]; NY = ZoneInfo("America/New_York")
def one(j):
    s, d = j; p = os.path.join(out, f"{s}-{d}.npy")
    if os.path.exists(p): return "ok"
    u = f"https://data.binance.vision/data/spot/daily/klines/{s}/1s/{s}-1s-{d}.zip"; err = ""
    for k in range(3):
        try:
            b = urllib.request.urlopen(u, timeout=60).read(); z = zipfile.ZipFile(io.BytesIO(b)); raw = z.read(z.namelist()[0])
            if raw[:4] == b"open": raw = raw.split(b"\n", 1)[1]
            E = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=NY).timestamp())
            a = np.genfromtxt(io.BytesIO(b"\n".join(raw.split(b"\n")[E % 86400 - 11000: E % 86400 + 5])), delimiter=",", usecols=(0, 4))
            t = a[:, 0]; t = np.where(t > 1e14, t / 1e6, t / 1e3); np.save(p, np.column_stack([t, a[:, 1]])); return "ok"
        except Exception as e: err = f"{type(e).__name__} {e}"
    return f"{s} {d} {err}"
days = [datetime.date(2026, 11, 5) + datetime.timedelta(days=i) for i in range(48)]
with cf.ProcessPoolExecutor(8) as ex: r = list(ex.map(one, [(s, d) for d in days for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT")]))
print("файлов", sum(x == "ok" for x in r), "ошибки", [x for x in r if x != "ok"][:4])
