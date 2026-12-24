"""Does the volatility the ladder itself implies (earlier trades of the other strikes of the same hour) improve the table?
k = the factor on our sigma that fits the prices paid in the last 30 min in this ladder best, pulled towards 1 (penalty LAM * ln(k)^2). usage: ladder.py DATA SCRIPTS"""
import sys
import numpy as np
import pandas as pd
R, SC = sys.argv[1:3]
sys.path.insert(0, SC)
from price import p_above, table  # noqa: E402
KS = np.exp(np.linspace(np.log(0.45), np.log(2.2), 23))
nodes, T = table()


def ll(p, w):
    p = np.clip(p, .005, .995)
    return -(w * np.log(p) + (1 - w) * np.log(1 - p)).mean()


def res(q, days, px=None):
    if len(q) < 30:
        return "n < 30"
    g = q.groupby("day").pnl.sum().reindex(days, fill_value=0.0)
    return f"n {len(q)/len(days):5.1f}/day {100*q.pnl.mean():+6.2f} c t {g.mean()/(g.std()/len(g)**.5):+.1f} ${10*g.mean():+6.2f}/day at 10 sh"


for nm, f in (("old", "pr_old.pkl"), ("new", "pr_new.pkl")):
    d = pd.read_pickle(f"{R}/{f}")
    d = d[(d.tau > 60) & (d.tau < 3500)].sort_values(["E", "coin", "t"], kind="stable").reset_index(drop=True)
    days = sorted(d.day.unique())
    zy = np.where(d.yes, -d.z8, d.z8)                                 # ln(K/S)/sd: P(Yes) = P(move > zy)
    y = np.where(d.yes, d.px, 1 - d.px)
    tau = d.tau.to_numpy() + 8.0
    us = d.us.to_numpy()
    P = np.column_stack([p_above(zy / k, tau, us, nodes, T) for k in KS])
    mid = (y > .04) & (y < .96)
    se = np.where(mid[:, None], (y[:, None] - P) ** 2, 0.0)
    lad = pd.factorize(pd.Series(list(zip(d.E, d.coin))))[0]
    cs = np.vstack([np.zeros(len(KS)), np.cumsum(se, 0)])
    cn = np.concatenate([[0], np.cumsum(mid)])
    t = d.t.to_numpy()
    start = np.r_[0, np.flatnonzero(np.diff(lad)) + 1]
    s0 = start[np.searchsorted(start, np.arange(len(d)), side="right") - 1]
    # rows of the same ladder with t in [t_i - 1800, t_i - 10]
    key = lad.astype(np.int64) * 10_000_000_000 + t
    lo = np.maximum(np.searchsorted(key, key - 1800, side="left"), s0)
    hi = np.maximum(np.searchsorted(key, key - 10, side="right"), lo)
    S, n = cs[hi] - cs[lo], cn[hi] - cn[lo]
    d["n"] = n
    print(f"=== {nm}: earlier trades in the ladder: median {np.median(n):.0f}, none {100*(n == 0).mean():.0f} %")
    b = (d.px > .05) & (d.px < .95)
    print(f"  log loss 0.05-0.95: price {ll(d.px[b], d.won[b]):.4f}  table {ll(d.f8[b], d.won[b]):.4f}", end="")
    for LAM in (0.05, 0.2, 1.0):
        k = KS[np.argmin(S + LAM * np.log(KS)[None, :] ** 2, 1)]
        for w in (0.5, 1.0):
            pa = p_above(zy / k ** w, tau, us, nodes, T)
            d[f"L{LAM}_{w}"] = np.where(d.yes, pa, 1 - pa)
            print(f"  L{LAM} w{w} {ll(d[f'L{LAM}_{w}'][b], d.won[b]):.4f}", end="")
        if LAM == 0.2:
            d["k"] = k
    print(f"\n  k (penalty 0.2): 10/50/90 % {np.percentile(d.k[b & (n >= 3)], (10, 50, 90)).round(2)}")
    buy = d[(d.side == "B") & (d.px >= .2) & (d.px < .8) & (d.tau > 120)]
    print("  table                         ", res(buy[buy.f8 - buy.px - buy.fee >= .03].drop_duplicates(["cid", "yes"]), days))
    for c in ("L0.05_0.5", "L0.2_0.5", "L0.2_1.0", "L1.0_1.0"):
        q = buy[buy[c] - buy.px - buy.fee >= .03].drop_duplicates(["cid", "yes"])
        print(f"  ladder sigma {c:10s}       ", res(q, days))
    both = buy[(buy.f8 - buy.px - buy.fee >= .03) & (buy["L0.2_1.0"] - buy.px - buy.fee >= .03)].drop_duplicates(["cid", "yes"])
    only = buy[(buy.f8 - buy.px - buy.fee >= .03) & (buy["L0.2_1.0"] - buy.px - buy.fee < .0)].drop_duplicates(["cid", "yes"])
    print("  both say cheap                ", res(both, days))
    print("  table cheap, ladder sigma not ", res(only, days))
    few = buy[(buy.f8 - buy.px - buy.fee >= .03) & (buy.n < 3)].drop_duplicates(["cid", "yes"])
    print("  table cheap, < 3 earlier trades", res(few, days))
