"""reports/98: the paper makers' window results against Binance volatility measured BEFORE quoting starts (window second 100).

  python maker_vol.py SETTLES.csv BN1S.npz

SETTLES.csv = settles.csv of the server-reports branch; BN1S.npz = reports/95_tools/bn_fetch.py output for BTCUSDT covering the
days of the settles (t0 + one close a second). Prints, for v2 and v3, the window PnL by terciles of: s10 / s1h = std of 1 s log
returns over the 10 min / 1 h before second 100 (bp), ratio = s10 / s1h, mv60 = |move| in the 60 s before (bp), and two ex-post
columns for reference only: sin = std over seconds 100-230, rngin = high / low range over seconds 100-230 (bp)."""
import sys
import numpy as np
import pandas as pd

SET, BN = sys.argv[1], sys.argv[2]
z = np.load(BN)
t0, px = int(z["t0"]), z["BTCUSDT"]
lr = np.diff(np.log(px))
d = pd.read_csv(SET, parse_dates=["time_utc"])


def feat(start):
    q = start + 100 - t0
    r10, r60, rin = lr[q - 600:q], lr[q - 3600:q], lr[q:q + 130]
    if q < 3600 or len(rin) < 130 or np.isnan(r60).any() or np.isnan(rin).any():
        return None
    s10, s1h = r10.std() * 1e4, r60.std() * 1e4
    return dict(s10=s10, s1h=s1h, ratio=s10 / s1h, mv60=abs(np.log(px[q] / px[q - 60])) * 1e4, sin=rin.std() * 1e4,
                rngin=np.log(px[q:q + 130].max() / px[q:q + 130].min()) * 1e4)


rows = []
for unit in ("pmbot-maker-v2", "pmbot-maker-v3"):
    for _, r in d[d.unit == unit].iterrows():
        f = feat(int(r.key.split("-")[1]))
        if f:
            rows.append(dict(unit=unit[-2:], key=r.key, pnl=r.pnl, **f))
x = pd.DataFrame(rows)
for u in ("v2", "v3"):
    a = x[x.unit == u].copy()
    print(f"\n=== {u}: {len(a)} windows, pnl {a.pnl.sum():+.2f}")
    for col in ("s10", "s1h", "ratio", "mv60", "sin", "rngin"):
        a["q"] = pd.qcut(a[col], 3, labels=["low", "mid", "high"])
        g = a.groupby("q", observed=True).agg(n=("pnl", "size"), lo=(col, "min"), hi=(col, "max"), pnl=("pnl", "sum"),
                                              mean=("pnl", "mean"), sd=("pnl", "std"))
        g["t"] = g["mean"] / g["sd"] * np.sqrt(g["n"])
        print(f"  {col:6s}: " + " | ".join(f"{i} [{r.lo:.2f}-{r.hi:.2f}] n{int(r.n)} {r.pnl:+.1f} (t {r.t:+.1f})"
                                          for i, r in g.iterrows()))
