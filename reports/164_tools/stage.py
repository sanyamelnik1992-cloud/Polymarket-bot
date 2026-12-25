"""The first live stage of the hourly ladder rule on the public tape: 5 shares, ONE order a market, asks 0.21-0.79, >= 3 c after the fee, > 2 min before the end, one side a strike,
at most OPEN $ in the ladders of one hour. Who gets the trade: "first" = every first qualifying trade (upper bound), "slower" = only trades of takers outside the five biggest.
Then the test budget: from every start day, stop for good when the running total is B below its best day close.  usage: stage.py DATA"""
import sys
import numpy as np
import pandas as pd
R = sys.argv[1]
d = pd.concat([pd.read_pickle(f"{R}/pr_old.pkl"), pd.read_pickle(f"{R}/pr_new.pkl")])
d["day"] = d.day.astype(str)
d = d[(d.day >= "2026-06-01") & (d.side == "B") & (d.tau > 120) & (d.tau < 3600)].sort_values("t", kind="stable")
days = sorted(d.day.unique())
q = d[(d.px >= .21 - 1e-9) & (d.px <= .79 + 1e-9) & (d.f8 - d.px - d.fee >= .03 - 1e-12) & (d.sz >= 5 - 1e-9)]
top = q.groupby("who").sz.sum().nlargest(5).index
rng = np.random.default_rng(7)


def run(x, n, open_usd, per_market=1):
    """[(t, E, day, pnl)] of the taken trades in time order; a position holds its money to the end of its hour E."""
    out, held, used = [], [], {}
    for r in x.itertuples():
        held = [(e, c) for e, c in held if e > r.t]
        k = (r.coin, r.K, r.E)
        if used.get(k):
            continue
        cost = n * (r.px + r.fee)
        if sum(c for _, c in held) + cost > open_usd + 1e-9:
            continue
        used[k] = 1
        held.append((r.E, cost))
        out.append((r.t, r.E, r.day, n * r.pnl, cost, r.coin))
    return pd.DataFrame(out, columns="t E day pnl cost coin".split())


def stop_prob(o, B, horizon):
    """share of start days from which the rule is stopped within `horizon` days, the mean result at the stop / the horizon, purchases"""
    by = {k: g for k, g in o.sort_values("E").groupby("day")}
    res = []
    for i in range(0, len(days) - horizon + 1, 3):
        tot = peak = 0.0
        n, hit = 0, False
        for dd in days[i:i + horizon]:
            g = by.get(dd)
            if g is not None:
                for p in g.pnl:
                    tot += p
                    n += 1
                    if tot <= peak - B:
                        hit = True
                        break
            if hit:
                break
            peak = max(peak, tot)
        res.append((hit, tot, n))
    a = np.array(res, float)
    return 100 * a[:, 0].mean(), a[:, 1].mean(), a[:, 2].mean(), np.percentile(a[:, 1], 10)


print(f"{len(days)} days, {len(q)} qualifying trades, five biggest {100*q[q.who.isin(top)].sz.sum()/q.sz.sum():.0f} % of the shares")
for nm, x in (("first", q), ("slower", q[~q.who.isin(top)])):
    x1 = x.drop_duplicates(["cid"])                     # one order a market: its first qualifying trade
    for op in (8, 12, 16, 20, 40):
        o = run(x1, 5, op)
        g = o.groupby("day").pnl.sum().reindex(days, fill_value=0.0)
        h = o.groupby(["E", "coin"]).pnl.sum()
        e = o.groupby("E").pnl.sum()
        c = g.cumsum()
        dd = (c - np.maximum.accumulate(np.maximum(c, 0))).min()
        print(f"{nm:6s} ${op:<2d} open: {len(o)/len(days):5.1f} buys/day ${o.cost.sum()/len(days):5.1f}/day {100*o.pnl.sum()/5/len(o):+5.2f} c/sh {g.mean():+5.2f} $/day t {g.mean()/(g.std()/len(g)**.5):+.1f}"
              f" worst day {g.min():+.1f} worst hour {e.min():+.1f} deepest fall {dd:+.1f} minus days {100*(g<0).mean():.0f} %")
        for B in (15, 20, 30, 40):
            print("        budget $%d: " % B, "; ".join("%d days: stopped %.0f %%, mean %+.1f, bad tenth %+.1f, buys %.0f" % ((H,) + (lambda z: (z[0], z[1], z[3], z[2]))(stop_prob(o, B, H))) for H in (14, 30, 60)))
