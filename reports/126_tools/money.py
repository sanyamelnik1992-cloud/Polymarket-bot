import os
import sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cap import df, pick
NOV = 1793491200  # 2026-11-01 00:00 UTC
def lane(assets, lo, hi, target, z=3.25):
    e = pick(df[df.asset.isin(assets)], z, lo, hi)
    e["sh"] = np.minimum(e.depth.fillna(0), target)
    e["usd"] = e.sh * e.pnl
    out = {}
    for name, g, days in (("96d", e, 96.0), ("Nov1-Dec5", e[e.tb >= NOV], 35.0)):
        out[name] = (len(g) / days, g.sh.mean(), 100 * (g.usd.sum() / g.sh.sum()), g.usd.sum() / days, int((~g.won).sum()))
    return out
rows = [
    ("trio old 0.985-0.99, 50", ["eth", "sol", "xrp"], 0.985, 0.99, 50),
    ("trio new 0.98-0.99, 50", ["eth", "sol", "xrp"], 0.98, 0.99, 50),
    ("BTC old 0.985-0.99, 30", ["btc"], 0.985, 0.99, 30),
    ("BTC new 0.991-0.995, 30", ["btc"], 0.991, 0.995, 30),
]
print("| lane | period | entries/day | shares/entry | c/share (size-weighted) | $/day first entry | lost |\n|---|---|---|---|---|---|---|")
for name, a, lo, hi, t in rows:
    for per, (n, sh, c, usd, k) in lane(a, lo, hi, t).items():
        print(f"| {name} | {per} | {n:.1f} | {sh:.1f} | {c:+.2f} | {usd:+.2f} | {k} |")
