"""Signal-only replay of the early rule on Binance 1 s closes + Gamma winners (no prices): first second of the zone with Binance z >= ZTH,
Binance guards as in decide_early; features incl. the shock S10s. Output: entries.parquet-like pickle."""
import json, math, sys, os
import numpy as np, pandas as pd
ZTH = float(os.environ.get("ZTH", "3.5"))
SYM = {"btc": "BTCUSDT", "eth": "ETHUSDT", "sol": "SOLUSDT", "xrp": "XRPUSDT"}

def load():
    parts = []
    if os.path.exists("bn_all.npz"):
        z = np.load("bn_all.npz"); return int(z["t0"]), {k: z[k] for k in z.files if k != "t0"}
    A = {s: np.load(f"bnq/{s}/out.npz") for s in SYM.values() if os.path.exists(f"bnq/{s}/out.npz")}
    B = np.load("bn_dl/bn1s.npz")
    if len(A) == 4:
        t0 = int(A["BTCUSDT"]["t0"]); tB = int(B["t0"]); nA = tB - t0
        out = {}
        for s in SYM.values():
            a = A[s][s][:nA]; b = B[s]
            out[s] = np.concatenate([a, b])
        np.savez_compressed("bn_all.npz", t0=t0, **out)
        return t0, out
    return int(B["t0"]), {s: B[s] for s in SYM.values()}

T0, PX = load()
print("T0", T0, "len", len(next(iter(PX.values()))))
W = [w for w in json.load(open("tape_A/windows.json")) if w["asset"] in SYM and w["win"] in ("Up", "Down")]
# per coin arrays
R = {}; S10 = {}; SIG = {}
for a, s in SYM.items():
    P = PX[s].astype(float)
    ok = ~np.isnan(P)
    lp = np.log(np.where(ok, P, np.nan))
    r = np.diff(lp, prepend=lp[0]) * 1e4
    r = np.nan_to_num(r)
    cs = np.concatenate([[0.0], np.cumsum(r * r)])
    n = len(P)
    sig = np.full(n, np.nan)
    sig[3600:] = np.sqrt((cs[3601:n + 1] - cs[1:n - 3600 + 1]) / 3600.0)
    r3 = np.abs(lp - np.concatenate([[np.nan] * 3, lp[:-3]])) * 1e4
    r3 = np.nan_to_num(r3)
    from numpy.lib.stride_tricks import sliding_window_view
    pad = np.concatenate([np.zeros(10), r3])
    s10 = sliding_window_view(pad, 11).max(axis=1)
    R[a] = lp; S10[a] = s10; SIG[a] = sig
rows = []
for w in W:
    a = w["asset"]; start, end = w["start"], w["end"]
    lp = R[a]; sig = SIG[a]; s10 = S10[a]
    i0 = start - 62 - T0
    if i0 < 3700 or end - T0 + 5 >= len(lp) or np.isnan(lp[i0: i0 + 60]).any():
        continue
    K = np.exp(lp[i0: i0 + 60]).mean() if False else np.log(np.exp(lp[i0: i0 + 60]).mean())
    ts = np.arange(end - 300, end - 119) - T0
    lead = (lp[ts] - K) * 1e4
    sg = sig[ts]
    tau = (end - 62 - (ts + T0)) + 59.0 / 3.0
    z = np.abs(lead) / (sg * np.sqrt(tau) + 1e-9)
    side = np.where(lead >= 0, 1.0, -1.0)
    mv1 = (lp[ts] - lp[ts - 1]) * 1e4
    mv3 = (lp[ts] - lp[ts - 3]) * 1e4
    adverse = (-side * mv1 > 1.0) | (-side * mv3 > 2.0) | (np.abs(mv1) > 5.0)
    ok = (z >= ZTH) & ~adverse & np.isfinite(z)
    if not ok.any():
        continue
    j = int(np.argmax(ok))
    t = ts[j]
    lead_win = "Up" if side[j] > 0 else "Down"
    rows.append(dict(slug=w["slug"], coin=a, start=start, end=end, t=int(t + T0), x=int(end - (t + T0)), side=lead_win, z=float(z[j]), lead=float(lead[j]),
                     sigma=float(sg[j]), mv1=float(mv1[j]), mv3=float(mv3[j]), S10=float(s10[t]), S10s=float(s10[t] / (sg[j] * math.sqrt(3))),
                     won=(lead_win == w["win"])))
df = pd.DataFrame(rows)
# market-wide shock count at the entry time: other coins' S10s
def s10s_at(a, t):
    i = t - T0
    return S10[a][i] / (SIG[a][i] * math.sqrt(3)) if SIG[a][i] == SIG[a][i] else float("nan")
df["mw"] = [sum(1 for b in SYM if b != c and s10s_at(b, t) >= 5.0) for c, t in zip(df.coin, df.t)]
df["lost"] = ~df.won
df.to_pickle(f"signal_entries_z{ZTH}.pkl")
print("entries", len(df), "lost", int(df.lost.sum()), "rate %.3f%%" % (100 * df.lost.mean()), "days", round((df.t.max() - df.t.min()) / 86400, 1))
