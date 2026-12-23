"""History check of the daily 12:00 ET rules (zone "above" z >= 3, zone "range" z >= 2.5) on Binance 1m klines 2023-2026: how often does a
level that is z sigma*sqrt(tau) away at the first qualifying minute of the last 2 h end on the wrong side? No market prices here."""
import sys, os, glob, zipfile, io, datetime, json
import numpy as np
from zoneinfo import ZoneInfo
from concurrent.futures import ProcessPoolExecutor
dl, out = sys.argv[1], (sys.argv + [""])[2]
NY = ZoneInfo("America/New_York"); UTC = datetime.timezone.utc
def load(sym):
    T, C = [], []
    for f in sorted(glob.glob(os.path.join(dl, f"{sym}-1m-*.zip"))):
        z = zipfile.ZipFile(f); raw = z.read(z.namelist()[0])
        if raw[:4] == b"open": raw = raw.split(b"\n", 1)[1]
        a = np.loadtxt(io.BytesIO(raw), delimiter=",", usecols=(0, 4), dtype=np.float64)
        t = a[:, 0]; t = np.where(t > 1e14, t / 1000, t)
        T.append((t / 1000).round().astype(np.int64)); C.append(a[:, 1])
    T = np.concatenate(T); C = np.concatenate(C)
    i = np.argsort(T, kind="stable"); T, C = T[i], C[i]
    t0 = T[0]; n = (T[-1] - t0) // 60 + 1
    c = np.full(n, np.nan); c[(T - t0) // 60] = C
    return t0, c
def run(sym):
    t0, c = load(sym); lc = np.log(c)
    r = np.diff(lc, prepend=np.nan)                      # r[i] = return of the candle opening at t0 + 60 i
    r2 = np.where(np.isfinite(r), r * r, 0.0); ok = np.isfinite(r).astype(float)
    cs, cn = np.cumsum(r2), np.cumsum(ok)
    def sig(i, w):                                       # rms of the last w one-minute returns up to candle i, per sqrt(s)
        return np.sqrt((cs[i] - cs[i - w]) / np.maximum(cn[i] - cn[i - w], 1) / 60.0)
    rows = []
    d = datetime.date(2023, 1, 3); last = datetime.date(2026, 12, 22)
    X = np.arange(-0.15, 0.15001, 0.002)
    while d <= last:
        E = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=NY).timestamp())
        ie = (E - 60 - t0) // 60                         # the candle that closes at E
        idx = ie - np.arange(120, 0, -1)                 # candles closing at E-7200 .. E-60
        if idx[0] - 400 > 0 and ie < len(lc) and np.isfinite(lc[idx]).all() and np.isfinite(lc[ie]):
            tau = np.arange(7200, 0, -60).astype(float)
            s = np.maximum(sig(idx, 360), 0.87 * sig(idx, 60))
            step = s * np.sqrt(tau)
            K = lc[idx[0]] + X
            dist = lc[idx][:, None] - K[None, :]         # minutes x strikes
            z = np.abs(dist) / step[:, None]
            for zm in (2.5, 3.0):
                hit = z >= zm
                first = np.where(hit.any(0), hit.argmax(0), -1)
                for j in np.nonzero(first >= 0)[0]:
                    i = first[j]; side = np.sign(dist[i, j]); end = lc[ie] - K[j]
                    rows.append((sym[:3], d.toordinal(), zm, round(float(z[i, j]), 3), int(tau[i]), 1 if np.sign(end) != side else 0, int(side), round(float(s[i]) * 1e4, 3)))
        d += datetime.timedelta(days=1)
    return rows
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex:
        R = [x for rr in ex.map(run, ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT"]) for x in rr]
    np.save(out, np.array(R, dtype=object), allow_pickle=True)
    print("строк", len(R))
