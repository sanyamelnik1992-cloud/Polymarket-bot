"""The last 8 h of the daily markets with the table built before the samples (long_may.npz): first purchase per market side, one bet a price level (over both families), ask 0.95-0.99,
margin >= 0.5 c after the fee, by hours left and by floor of the chance. usage: ev_long.py TABLE DIR"""
import sys
import numpy as np
import pandas as pd
T = np.load(sys.argv[1])
X, MID, C = T["x"], T["mids"], T["cdf"]


def cdf(z, tau):
    q = 120 - tau / 60
    j = np.clip(np.searchsorted(MID, q) - 1, 0, len(MID) - 2)
    w = np.clip((q - MID[j]) / (MID[j + 1] - MID[j]), 0, 1)
    V = np.array([np.interp(z, X, c, left=0.0, right=1.0) for c in C])
    n = np.arange(len(z))
    return V[j, n] * (1 - w) + V[j + 1, n] * w


def load(k):
    d = pd.concat([pd.read_pickle(f"{sys.argv[2]}/p24_{f}_{k}.pkl") for f in ("above", "range")], ignore_index=True)
    d = d[(d.tau >= 7200) & (d.tau < 28800) & (d.p >= .95) & (d.p < .9901)].copy()
    zl, zh = d.zl.to_numpy(float), d.zh.to_numpy(float)
    F = np.clip(cdf(np.clip(zh, -50, 50), d.tau.to_numpy(float)) - np.where(np.isinf(zl), 0.0, cdf(np.clip(zl, -50, 50), d.tau.to_numpy(float))), 0, 1)
    d["fair"] = np.where(d.out == "Yes", F, 1 - F)
    d["edge"] = d.fair - d.p - .01 * d.p * (1 - d.p)
    S = d.S.to_numpy(); lo, hi = d.lo.to_numpy(float), d.hi.to_numpy(float)
    yes = d.out.to_numpy() == "Yes"
    # the level a bet dies at: for a side already on the good side of one edge, the nearest edge that hurts it
    near = np.where(yes, np.where(np.isfinite(hi) & (np.log(hi / S) < np.log(S / np.maximum(lo, 1e-9))), hi, lo), np.where(S < lo, lo, hi))
    d["lvl"] = near
    d["up"] = near > S
    return d.sort_values("t")


D = {k: load(k) for k in ("old", "new")}
days = {"old": 157, "new": 48}
for k in D: days[k] = pd.read_pickle(f"{sys.argv[2]}/p24_above_{k}.pkl").E.nunique()
print("days", days, "purchases", {k: len(v) for k, v in D.items()})


def show(name, f):
    r = []
    for k, d in D.items():
        q = f(d).drop_duplicates(["E", "coin", "lvl", "up"])
        n = len(q)
        if n < 5:
            r.append(f"{k}: n {n}"); continue
        g = q.groupby("E").pnl.sum()
        t = g.sum() / (len(g) ** .5 * g.std()) if g.std() > 0 else np.nan
        r.append(f"{k}: {n/days[k]:4.1f}/day lost {int((q.won < .5).sum()):2d} of {n:4d} (table {100*(1-q.fair.mean()):.2f}%) {100*q.pnl.mean():+5.2f} c t {t:+5.1f} size {q.sz.median():.0f}")
    print(f"  {name:34s}" + " | ".join(r))


for fl in (.99, .993, .995, .997, .998):
    show(f"chance >= {fl}, margin 0.5 c", lambda d: d[(d.fair >= fl) & (d.edge >= .005)])
for e in (.003, .008, .012):
    show(f"chance >= 0.995, margin {100*e:.1f} c", lambda d: d[(d.fair >= .995) & (d.edge >= e)])
for a, b in ((2, 3), (3, 4), (4, 6), (6, 8)):
    show(f"{a}-{b} h, 0.995, 0.5 c", lambda d: d[(d.tau >= a * 3600) & (d.tau < b * 3600) & (d.fair >= .995) & (d.edge >= .005)])
for c in ("bit", "eth", "sol", "xrp"):
    show(f"{c}, 0.995, 0.5 c", lambda d: d[(d.coin == c) & (d.fair >= .995) & (d.edge >= .005)])
for f in ("above", "range"):
    show(f"{f}, 0.995, 0.5 c", lambda d: d[(d.kind == f) & (d.fair >= .995) & (d.edge >= .005)])
for k, d in D.items():
    q = d[(d.fair >= .995) & (d.edge >= .005)].drop_duplicates(["E", "coin", "lvl", "up"])
    m = pd.to_datetime(q.E, unit="s").dt.strftime("%m")
    print("  by month", k, "  ".join(f"{a}: {len(g)} / {int((g.won<.5).sum())} / {100*g.pnl.mean():+.2f}c" for a, g in q.groupby(m)))
    print("  lost:", [(pd.to_datetime(r.E, unit='s').strftime('%d.%m'), r.kind, r.coin, r.out, r.lvl, round(r.p, 3), round(r.fair, 4), f"{r.tau/3600:.1f}h") for r in q[q.won < .5].itertuples()])
