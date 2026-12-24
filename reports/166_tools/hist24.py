"""Which sigma scales the move from a minute of the last 24 h to 12:00 New York time best? History 2023-01-03 .. 2026-05-31 (before both trade samples), 4 coins. Out of sample inside the
history: table from 2023-2024, log score on 2025 - May 2026, for levels at |z| 0.2 .. 4 of a fixed grid in ln(K/S) (so every sigma is scored on the same questions)."""
import datetime
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
sys.path.insert(0, sys.argv[2])
import hist
hist.dl = sys.argv[1]
SY = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT")
STEP = 10                                      # every 10 minutes


def one(sym):
    t0, c = hist.load(sym)
    lc = np.log(c)
    r = np.diff(lc, prepend=np.nan)
    r2, ok = np.where(np.isfinite(r), r * r, 0.0), np.isfinite(r).astype(float)
    cs, cn = np.cumsum(r2), np.cumsum(ok)

    def rms(i, w):
        return np.sqrt((cs[i] - cs[i - w]) / np.maximum(cn[i] - cn[i - w], 1) / 60)
    mv, sg, mn, dd = [], [], [], []
    d = datetime.date(2023, 1, 10)
    while d <= datetime.date(2026, 12, 22):
        E = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=hist.NY).timestamp())
        ie = (E - 60 - t0) // 60
        m = np.arange(1440, 0, -STEP)
        i = ie - m
        if np.isfinite(lc[i]).all() and np.isfinite(lc[ie]):
            mv.append(lc[ie] - lc[i])
            sg.append(np.column_stack([rms(i, 60), rms(i, 360), rms(i, 1440), rms(i, 10080)]))
            mn.append(m)
            dd.append(np.full(len(m), d.toordinal()))
        d += datetime.timedelta(days=1)
    return np.concatenate(mv), np.vstack(sg), np.concatenate(mn), np.concatenate(dd)


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex:
        R = dict(zip(SY, ex.map(one, SY)))
    pickle.dump(R, open(sys.argv[3], "wb"))
    mv = np.concatenate([R[s][0] for s in SY])
    sg = np.vstack([R[s][1] for s in SY])
    mn = np.concatenate([R[s][2] for s in SY])
    dd = np.concatenate([R[s][3] for s in SY])
    h, d6, d24, w1 = sg.T
    M = {"max(6h, .87 x 1h)": np.maximum(d6, .87 * h), "6h": d6, "24h": d24, "1w": w1, "gm(6h,24h)": np.sqrt(d6 * d24), "gm(6h,24h,1w)": (d6 * d24 * w1) ** (1 / 3), "gm(24h,1w)": np.sqrt(d24 * w1),
         "gm(1h,24h)": np.sqrt(h * d24), "gm(1h,6h,24h,1w)": (h * d6 * d24 * w1) ** .25}
    tr, te = dd < datetime.date(2025, 1, 1).toordinal(), (dd >= datetime.date(2025, 1, 1).toordinal()) & (dd < datetime.date(2026, 6, 1).toordinal())
    base = w1 * np.sqrt(mn * 60.0)
    HB = [(1, 60), (60, 120), (120, 240), (240, 480), (480, 960), (960, 1441)]
    print("log loss x 1000 by minutes left; levels at -2.5 .. 2.5 of the weekly sigma")
    for nm, s in M.items():
        x = mv / (s * np.sqrt(mn * 60.0))
        out = []
        for a, b in HB:
            A, B = tr & (mn >= a) & (mn < b), te & (mn >= a) & (mn < b)
            srt = np.sort(x[A])
            ll = 0.0
            Q = (-2.5, -1.5, -1, -.5, .5, 1, 1.5, 2.5)
            for q in Q:
                k = q * base[B] / (s[B] * np.sqrt(mn[B] * 60.0))
                p = np.clip(np.searchsorted(srt, k) / len(srt), 5e-4, 1 - 5e-4)
                y = mv[B] <= q * base[B]
                ll -= np.where(y, np.log(p), np.log(1 - p)).mean()
            out.append(1000 * ll / len(Q))
        print(f"  {nm:20s}", "  ".join(f"{v:6.1f}" for v in out), f"  mean {np.mean(out):6.2f}")
