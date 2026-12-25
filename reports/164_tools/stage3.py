"""A day stop on the first live stage (5 shares, one order a market, $12 in the market): what it costs and what it saves.  usage: stage3.py DATA"""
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


def run(x, n, open_usd, stop):
    out, held, used, day, pnl = [], [], set(), None, 0.0
    done = []                                    # (E, pnl) of closed positions of today, counted when their hour is over
    for r in x.itertuples():
        for e, c, p in [h for h in held if h[0] <= r.t]:
            done.append((e, p))
        held = [h for h in held if h[0] > r.t]
        dd = r.day
        if dd != day:
            day, done = dd, [z for z in done if pd.Timestamp(z[0], unit="s").strftime("%Y-%m-%d") == dd]
        k = (r.coin, r.K, r.E)
        if k in used or (stop and sum(p for _, p in done) <= -stop):
            continue
        cost = n * (r.px + r.fee)
        if sum(h[1] for h in held) + cost > open_usd + 1e-9:
            continue
        used.add(k)
        held.append((r.E, cost, n * r.pnl))
        out.append((r.E, r.day, n * r.pnl, cost))
    return pd.DataFrame(out, columns="E day pnl cost".split())


def ruin(o, B, horizon):
    by = {k: g.pnl.to_numpy() for k, g in o.sort_values("E").groupby("day")}
    st, hits = range(0, len(days) - horizon + 1, 3), 0
    for i in st:
        tot = 0.0
        for dd in days[i:i + horizon]:
            for p in by.get(dd, ()):
                tot += p
                if tot <= -B:
                    break
            else:
                continue
            hits += 1
            break
    return 100 * hits / len(st)


for nm, x in (("first", q), ("slower", q[~q.who.isin(top)])):
    x1 = x.drop_duplicates(["cid"])
    for stop in (0, 8, 10, 12, 15, 20, 25):
        o = run(x1, 5, 12, stop)
        g = o.groupby("day").pnl.sum().reindex(days, fill_value=0.0)
        c = g.cumsum()
        dd = (c - np.maximum.accumulate(np.maximum(c, 0))).min()
        print(f"{nm:6s} day stop ${stop:<2d}: {len(o)/len(days):5.1f}/day {100*o.pnl.sum()/5/len(o):+5.2f} c {g.mean():+5.2f} $/day sd {g.std():4.1f} t {g.mean()/(g.std()/len(g)**.5):+.1f} worst day {g.min():+.0f} fall {dd:+.0f} "
              f"| -$40 from the start in 14/30/60 days: {ruin(o, 40, 14):.0f}/{ruin(o, 40, 30):.0f}/{ruin(o, 40, 60):.0f} % | -$30: {ruin(o, 30, 14):.0f}/{ruin(o, 30, 30):.0f}/{ruin(o, 30, 60):.0f} %")
