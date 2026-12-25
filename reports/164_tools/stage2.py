"""Variants of the first live stage (stage.py): how many positions one coin-hour may hold, and a loss budget counted from the START of the test (not from its best day).
usage: stage2.py DATA"""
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


def run(x, n, open_usd, per_hour=99, per_dir=99):
    out, held, used, cnt = [], [], set(), {}
    for r in x.itertuples():
        held = [(e, c) for e, c in held if e > r.t]
        k, h, dr = (r.coin, r.K, r.E), (r.coin, r.E), (r.coin, r.E, r.yes)
        if k in used or cnt.get(h, 0) >= per_hour or cnt.get(dr, 0) >= per_dir:
            continue
        cost = n * (r.px + r.fee)
        if sum(c for _, c in held) + cost > open_usd + 1e-9:
            continue
        used.add(k)
        cnt[h] = cnt.get(h, 0) + 1
        cnt[dr] = cnt.get(dr, 0) + 1
        held.append((r.E, cost))
        out.append((r.E, r.day, n * r.pnl, cost))
    return pd.DataFrame(out, columns="E day pnl cost".split())


def ruin(o, B, horizon, trail=False):
    by = {k: g.pnl.to_numpy() for k, g in o.sort_values("E").groupby("day")}
    hits, tots = 0, []
    st = range(0, len(days) - horizon + 1, 3)
    for i in st:
        tot = peak = 0.0
        hit = False
        for dd in days[i:i + horizon]:
            for p in by.get(dd, ()):
                tot += p
                if tot <= (peak if trail else 0.0) - B:
                    hit = True
                    break
            if hit:
                break
            peak = max(peak, tot)
        hits += hit
        tots.append(tot)
    return 100 * hits / len(st), np.mean(tots)


for nm, x in (("first", q), ("slower", q[~q.who.isin(top)])):
    x1 = x.drop_duplicates(["cid"])
    print(f"--- {nm}")
    for lab, kw in (("no cap", {}), ("1 a coin-hour", dict(per_hour=1)), ("1 a direction", dict(per_dir=1)), ("2 a coin-hour", dict(per_hour=2)), ("2 a direction", dict(per_dir=2))):
        for op in (12, 20):
            o = run(x1, 5, op, **kw)
            g = o.groupby("day").pnl.sum().reindex(days, fill_value=0.0)
            half = len(days) // 2
            e = o.groupby("E").pnl.sum()
            c = g.cumsum()
            dd = (c - np.maximum.accumulate(np.maximum(c, 0))).min()
            z = " | ".join(f"-${B}: " + "/".join(f"{ruin(o, B, H)[0]:.0f}" for H in (14, 30, 60)) for B in (20, 30, 40, 60))
            tr = "/".join(f"{ruin(o, 40, H, True)[0]:.0f}" for H in (14, 30, 60))
            print(f"{lab:14s} ${op}: {len(o)/len(days):5.1f}/day {100*o.pnl.sum()/5/len(o):+5.2f} c {g.mean():+5.2f} $/day (halves {g[:half].mean():+.2f} {g[half:].mean():+.2f}) sd {g.std():4.1f} t {g.mean()/(g.std()/len(g)**.5):+.1f} "
                  f"worst day {g.min():+.0f} hour {e.min():+.0f} fall {dd:+.0f} | stopped % in 14/30/60 days from the start: {z} | trailing -$40: {tr}")
