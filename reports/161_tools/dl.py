import sys, os, urllib.request, concurrent.futures as cf, datetime
out = sys.argv[1]
SY = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT"]
jobs = []
for s in SY:
    for y in (2023, 2024, 2025, 2026):
        for m in range(1, 13):
            if (y, m) <= (2026, 11):
                jobs.append((f"https://data.binance.vision/data/spot/monthly/klines/{s}/1m/{s}-1m-{y}-{m:02d}.zip", f"{s}-1m-{y}-{m:02d}.zip"))
    for d in range(1, 23):
        jobs.append((f"https://data.binance.vision/data/spot/daily/klines/{s}/1m/{s}-1m-2026-12-{d:02d}.zip", f"{s}-1m-2026-12-{d:02d}.zip"))
def get(j):
    u, n = j; p = os.path.join(out, n)
    if os.path.exists(p): return n, "ok"
    for k in range(3):
        try:
            b = urllib.request.urlopen(u, timeout=40).read()
            with open(p + ".tmp", "wb") as f: f.write(b)
            os.replace(p + ".tmp", p); return n, "ok"
        except Exception as e:
            err = f"{type(e).__name__} {e}"
    return n, err
with cf.ThreadPoolExecutor(24) as ex:
    r = list(ex.map(get, jobs))
bad = [x for x in r if x[1] != "ok"]
print("скачано", len(r) - len(bad), "из", len(r), "ошибки", bad[:5])
