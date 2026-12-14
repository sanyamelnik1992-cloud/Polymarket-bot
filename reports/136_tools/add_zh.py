"""reports/136: add z_h to the early_rows rows = |lead| / (sigma_h * sqrt(tau)), sigma_h from 60 s Binance returns over the
last hour (overlapping, per sqrt(s)): no tick noise (SOL at ~$57 has a 1.75 bp price step that inflates the 1 s sigma).
    python -I add_zh.py ROWS.parquet BN.npz OUT.parquet"""
import sys
import numpy as np, pandas as pd
rows, bn, out = sys.argv[1:4]
R = pd.read_parquet(rows)
B = np.load(bn)
T0 = int(B["t0"])
SYM = {"btc": "BTCUSDT", "eth": "ETHUSDT", "sol": "SOLUSDT", "xrp": "XRPUSDT"}
R["sig_h"] = np.nan
for a, s in SYM.items():
    p = B[s].astype(float)
    lp = np.log(p)
    r60 = np.full(len(p), np.nan)
    r60[60:] = (lp[60:] - lp[:-60]) * 1e4
    r2 = np.nan_to_num(r60 ** 2)
    cs = np.concatenate([[0.0], np.cumsum(r2)])
    m = (R.asset == a).values
    t = R.loc[m, "tb"].values.astype(np.int64) - 4 - T0          # chain time - 4, like the rows' z
    lo = t - 3540
    ok = lo >= 60
    var = np.full(len(t), np.nan)
    var[ok] = (cs[t[ok] + 1] - cs[lo[ok]]) / (t[ok] + 1 - lo[ok]) / 60.0
    R.loc[m, "sig_h"] = np.sqrt(var)
tau = (R.end - 62 - (R.tb - 4)) + 59 / 3
R["z_h"] = R.lead_bp.abs() / (R.sig_h * np.sqrt(tau.clip(lower=1)))
R.to_parquet(out)
print(R.groupby("asset")[["sigma_bp", "sig_h"]].median().round(3).to_string())
print("rows", len(R), "->", out)
