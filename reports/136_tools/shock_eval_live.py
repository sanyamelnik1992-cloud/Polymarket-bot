import math, json, sys
import numpy as np, pandas as pd
B = np.load("bn_dl/bn1s.npz"); T0 = int(B["t0"])
SYM = {"btc": "BTCUSDT", "eth": "ETHUSDT", "sol": "SOLUSDT", "xrp": "XRPUSDT"}
df = pd.read_pickle("early_first.pkl")
df = df[df.coin.isin(SYM)].copy()

def px(P, x):
    i = int(math.floor(x)) - 1 - T0
    if i < 0 or i >= len(P): return float("nan")
    return P[i]

def shock(coin, t, look=10.0):
    P = B[SYM[coin]]; worst = 0.0
    for k in range(0, int(look * 2) + 1):
        x0 = t - 0.5 * k
        a0, a3 = px(P, x0), px(P, x0 - 3.0)
        if a0 == a0 and a3 == a3 and a0 > 0 and a3 > 0:
            worst = max(worst, abs(math.log(a0 / a3)) * 1e4)
    return worst

df["S10"] = [shock(c, t - 0.25) for c, t in zip(df.coin, df.t)]
df["S10s"] = df.S10 / (df.sigma * math.sqrt(3))
df.to_pickle("early_first_shock.pkl")
print("rows", len(df), "NaN", int(df.S10.isna().sum()))
live = df[df.unit == "lock-15-early-live"]
print("\nLIVE losses with the shock features:")
print(live[live.lost][["key", "S10", "S10s", "r3", "sigma", "mv3", "pnl"]].round(2).to_string())
print("\nS10s quantiles (live):", live.S10s.quantile([.5, .75, .9, .95, .99]).round(2).to_dict())
tmid = df.t.median()
def blk(d, th, col):
    b = d[d[col] >= th]; k = d[d[col] < th]
    return b, k
for col, ths in (("S10s", (2.5, 3.0, 3.5, 4.0, 5.0)), ("S10", (3.0, 4.0, 5.0, 6.0))):
    print(f"\n=== {col}")
    for th in ths:
        for name, d in (("live", live), ("paper-twin", df[df.unit == "lock-15-early"]), ("alt", df[df.unit == "lock-15-early-alt"]),
                        ("stop", df[df.unit == "lock-15-early-stop"]), ("ALL4", df)):
            b, k = blk(d, th, col)
            bw = b[~b.lost].pnl.sum(); bl = b[b.lost].pnl.sum(); kw = k[~k.lost].pnl.sum(); kl = k[k.lost].pnl.sum()
            print(f"{col}>={th:<4} {name:10s} n={len(d):4d} | BLOCKED n={len(b):4d} ({100*len(b)/max(1,len(d)):4.1f}%) lost={int(b.lost.sum())} wins_forgone={bw:+7.2f} loss_avoided={bl:+8.2f} | kept lost={int(k.lost.sum())} wins={kw:+7.2f} loss={kl:+8.2f} net_after={k.pnl.sum():+8.2f} (was {d.pnl.sum():+8.2f})")
