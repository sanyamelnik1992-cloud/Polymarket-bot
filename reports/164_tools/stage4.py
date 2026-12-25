"""How often two stop days follow each other on the first live stage (5 shares, one order a market, $12 in the market): what it costs and what it saves.  usage: stage3.py DATA"""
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


print("days", len(days))
for nm, x in (("first", q), ("slower", q[~q.who.isin(top)])):
    x1 = x.drop_duplicates(["cid"])
    for stop in (10, 12, 15, 20):
        o = run(x1, 5, 12, stop)
        g = o.groupby("day").pnl.sum().reindex(days, fill_value=0.0)
        hit = o.sort_values("E").groupby("day").pnl.apply(lambda v: v.cumsum().min()).reindex(days, fill_value=0.0) <= -stop
        two = [a for a, b in zip(days[1:], range(1, len(days))) if hit.iloc[b] and hit.iloc[b - 1]]
        print(f"{nm:6s} stop ${stop}: stop days {int(hit.sum())} of {len(days)}, second stop day in a row {len(two)} times, {g.mean():+.2f} $/day")
