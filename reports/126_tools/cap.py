"""Early sniper 15m: what if a_max rises above 0.99? Public tape 1 Sep - 5 Dec, LAG 4 rows (research-2026-12-06/hist/out)."""
import os
import sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.join(os.environ.get("HIST", "research-2026-12-06/hist"), "tools"))
from analyze import cp, tclust

H = os.path.join(os.environ.get("HIST", "research-2026-12-06/hist"), "out") + "/"
df = pd.concat([pd.read_parquet(H + "rows_15m_lag4.parquet"), pd.read_parquet(H + "rows_15alt_lag4.parquet")])
for c in ("slug", "asset", "side", "kind"):
    df[c] = df[c].astype(str)
df = df[df.kind == "15m"]
DAYS = 96.0
fee = lambda p: 0.05 * p * (1 - p)

def pick(d, z, plo, phi, xlo=115, xhi=300):
    m = d.lead_ok & (d.z >= z) & (d.x >= xlo) & (d.x <= xhi) & (d.price >= plo - 1e-9) & (d.price <= phi + 1e-9)
    e = d[m].copy()
    e["_o"] = -np.arange(len(e))
    e = e.sort_values(["tb", "_o"], kind="stable").groupby("slug", sort=False).head(1).copy()
    e["pnl"] = e.won.astype(float) - e.price - fee(e.price)
    e["day"] = pd.to_datetime(e.tb, unit="s").dt.strftime("%Y-%m-%d")
    e["half"] = np.where(e.tb < 1788224400 + 48 * 86400, 1, 2)
    return e

def st(e, name):
    n = len(e)
    if not n:
        print(f"| {name} | 0 |"); return
    k = int((~e.won).sum()); lo, hi = cp(k, n); p = e.price.mean(); be = 1 - p - fee(p)
    t = tclust(e) if k else float("nan")
    h = [100 * e[e.half == i].pnl.mean() if (e.half == i).any() else float("nan") for i in (1, 2)]
    dep = e.depth.dropna()
    v = "PROVEN" if hi < be else ("NO" if k / n >= be else "unclear")
    print(f"| {name} | {n} | {n/DAYS:.1f} | {k} | {100*k/n:.2f} [{100*lo:.2f}-{100*hi:.2f}] | {100*be:.2f} | {p:.4f} | {100*e.pnl.mean():+.3f} | "
          f"{t:+.2f} | {h[0]:+.2f} / {h[1]:+.2f} | {dep.median():.0f} | {v} |")

HDR = "| variant | n | /day | lost | loss % [CP95] | b/e % | px | c/sh | t | halves c/sh | depth med | verdict |\n|---|---|---|---|---|---|---|---|---|---|---|---|"
groups = {"ETH+SOL+XRP": ["eth", "sol", "xrp"], "DOGE+HYPE": ["doge", "hype"], "BNB": ["bnb"], "BTC": ["btc"]}
for z in (3.25, 4.0):
    print(f"\n## z >= {z} (Binance, LAG 4), x 115-300 s\n"); print(HDR)
    for g, A in groups.items():
        d = df[df.asset.isin(A)]
        for plo, phi in ((0.985, 0.99), (0.991, 0.995), (0.996, 0.999), (0.985, 0.995), (0.98, 0.995)):
            st(pick(d, z, plo, phi), f"{g} {plo}-{phi}")
