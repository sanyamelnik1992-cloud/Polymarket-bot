"""Did the cheap ask survive its first buyer? After the first taker buy >= 3 c under the table (0.20-0.80): the next taker buys of the same side at the same price or lower by
ANOTHER wallet, and what such a second-comer earned."""
import sys
import numpy as np
import pandas as pd
R = sys.argv[1]
for nm, f in (("old", "pr_old.pkl"), ("new", "pr_new.pkl")):
    d = pd.read_pickle(f"{R}/{f}")
    d = d[(d.side == "B") & (d.tau > 60) & (d.tau < 3500)].sort_values("t", kind="stable")
    days = sorted(d.day.unique())
    first = d[(d.px >= .2) & (d.px < .8) & (d.f8 - d.px - d.fee >= .03) & (d.tau > 120)].drop_duplicates(["cid", "yes"])
    g = {k: v for k, v in d.groupby(["cid", "yes"])}
    out = []
    for r in first.itertuples():
        q = g[r.cid, r.yes]
        q = q[(q.t >= r.t) & (q.t <= r.t + 300) & (q.who != r.who) & (q.px <= r.px + 1e-9)]
        tw = q.t.to_numpy() - r.t
        # the first later buy at least 1 s after, by another wallet, that the table still likes (Binance 8 s before it)
        q2 = q[(q.t >= r.t + 1) & (q.f8 - q.px - q.fee >= .03)]
        out.append((r.day, len(tw[(tw >= 1) & (tw <= 5)]) > 0, len(tw[(tw >= 1) & (tw <= 15)]) > 0, len(tw[(tw >= 1) & (tw <= 60)]) > 0, len(tw[tw >= 1]) > 0, r.sz,
                    q2.pnl.iloc[0] if len(q2) else np.nan, q2.t.iloc[0] - r.t if len(q2) else np.nan, r.pnl))
    o = pd.DataFrame(out, columns="day a5 a15 a60 a300 sz pnl2 dt pnl1".split())
    print(f"{nm}: first buys {len(o)/len(days):.1f}/day, median size {o.sz.median():.0f} | another wallet bought at the same price or lower within 5 s {100*o.a5.mean():.0f} %, 15 s {100*o.a15.mean():.0f} %, 60 s {100*o.a60.mean():.0f} %, 5 min {100*o.a300.mean():.0f} %")
    q = o.dropna(subset=["pnl2"])
    gd = q.groupby("day").pnl2.sum().reindex(days, fill_value=0.0)
    print(f"   the second buyer (still >= 3 c by the table, median {q.dt.median():.0f} s later): n {len(q)/len(days):.1f}/day {100*q.pnl2.mean():+.2f} c t {gd.mean()/(gd.std()/len(gd)**.5):+.1f} ; first buyers of the same markets {100*q.pnl1.mean():+.2f} c; markets without a second {100*o[o.pnl2.isna()].pnl1.mean():+.2f} c")
    for a, b in ((1, 5), (5, 30), (30, 300)):
        z = q[(q.dt >= a) & (q.dt < b)]
        print(f"      second after {a}-{b} s: n {len(z)} {100*z.pnl2.mean():+.2f} c")
    # who buys: how concentrated are the first buyers
    v = first.who.value_counts()
    print("   first buyers: wallets", len(v), "top 1/3/10 share", [round(100*v.iloc[:n].sum()/v.sum()) for n in (1, 3, 10)], "%; their result by group:",
          [f"top{n} {100*first[first.who.isin(v.index[:n])].pnl.mean():+.1f} c" for n in (3, 10, 30)], f"others {100*first[~first.who.isin(v.index[:30])].pnl.mean():+.1f} c")
