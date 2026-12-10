"""BTC early: buy at 0.985-0.99 only after the same side already traded >= 0.991 earlier in the window (market confirmation)."""
import os
import sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cap import df, st, HDR, fee
for coin in (["btc"], ["eth", "sol", "xrp"]):
    d = df[df.asset.isin(coin)].copy()
    d["_o"] = -np.arange(len(d))
    d = d.sort_values(["slug", "tb", "_o"], kind="stable")
    for conf_lo, xwin in ((0.991, 300), (0.995, 300), (0.991, 600)):
        hi = d[(d.price >= conf_lo - 1e-9) & (d.x <= xwin)].groupby(["slug", "side"]).tb.min().rename("t_conf")
        for z in (3.25,):
            m = d.lead_ok & (d.z >= z) & (d.x >= 115) & (d.x <= 300) & (d.price >= 0.985 - 1e-9) & (d.price <= 0.99 + 1e-9)
            e = d[m].join(hi, on=["slug", "side"])
            e = e[e.t_conf.notna() & (e.tb > e.t_conf)]
            e = e.groupby("slug", sort=False).head(1).copy()
            e["pnl"] = e.won.astype(float) - e.price - fee(e.price)
            e["day"] = pd.to_datetime(e.tb, unit="s").dt.strftime("%Y-%m-%d")
            e["half"] = np.where(e.tb < 1788224400 + 48 * 86400, 1, 2)
            print(HDR if conf_lo == 0.991 and xwin == 300 else "", end="\n" if conf_lo == 0.991 and xwin == 300 else "")
            st(e, f"{'+'.join(coin)} 0.985-0.99 after a print >= {conf_lo} (x<= {xwin}) z{z}")
