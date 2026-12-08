import os
import sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cap import df, pick, st, HDR, cp
d = df[df.asset == "btc"]
for z in (3.25, 4.0):
    print(f"\n## BTC fine buckets, z >= {z}\n"); print(HDR)
    for plo, phi in ((0.98, 0.984), (0.985, 0.987), (0.988, 0.989), (0.99, 0.99), (0.991, 0.993), (0.994, 0.995), (0.991, 0.995), (0.996, 0.997), (0.998, 0.998)):
        st(pick(d, z, plo, phi), f"btc {plo}-{phi}")
e = pick(d, 3.25, 0.991, 0.995)
e["month"] = pd.to_datetime(e.tb, unit="s").dt.strftime("%m")
print("\nBTC 0.991-0.995 z3.25 by month:")
for m, g in e.groupby("month"):
    k = int((~g.won).sum()); print(f"  {m}: n {len(g)} lost {k} c/sh {100*g.pnl.mean():+.2f}")
print("losses:", [(pd.to_datetime(r.tb, unit='s').strftime('%m-%d %H:%M'), r.side, r.price, int(r.x), round(r.z,2)) for r in e[~e.won].itertuples()])
# x (seconds before end) split for the new band
for xlo, xhi in ((115, 180), (181, 240), (241, 300)):
    g = e[(e.x >= xlo) & (e.x <= xhi)]
    k = int((~g.won).sum()); print(f"  x {xlo}-{xhi}: n {len(g)} lost {k} c/sh {100*g.pnl.mean():+.2f}")
# overlap: of the windows in the new band, how many also had a qualifying 0.985-0.99 trade (the current rule enters them)?
cur = pick(d, 3.25, 0.985, 0.99)
both = set(e.slug) & set(cur.slug)
print(f"\nnew-band windows {len(e)}, also in current band {len(both)}; new-only {len(set(e.slug)-set(cur.slug))}")
eo = e[~e.slug.isin(cur.slug)]; eb = e[e.slug.isin(cur.slug)]
for name, g in (("new-band only", eo), ("both bands (new-band entry)", eb)):
    k = int((~g.won).sum()); print(f"  {name}: n {len(g)} lost {k} ({100*k/max(len(g),1):.2f} %) c/sh {100*g.pnl.mean():+.3f}")
co = cur[~cur.slug.isin(e.slug)]; cb = cur[cur.slug.isin(e.slug)]
for name, g in (("current-band only", co), ("both bands (current entry)", cb)):
    k = int((~g.won).sum()); print(f"  {name}: n {len(g)} lost {k} ({100*k/max(len(g),1):.2f} %) c/sh {100*g.pnl.mean():+.3f}")
