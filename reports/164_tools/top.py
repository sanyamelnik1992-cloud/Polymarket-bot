"""Hourly ladders, asks 0.93-0.99: a floor F on the chance by history and a margin e after the fee. First taker buy per market side; $ at 10 shares with at most OPEN $ at once in one hour's ladders."""
import sys
import numpy as np
import pandas as pd
R, OPEN = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 40.0
S = {k: pd.read_pickle(f"{R}/{f}") for k, f in (("old", "pr_old.pkl"), ("new", "pr_new.pkl"))}
for k in S:
    d = S[k]
    S[k] = d[(d.side == "B") & (d.px >= .90) & (d.px <= .9901) & (d.tau < 3500)].sort_values("t", kind="stable")


def money(q):
    day, n, lost = {}, 0, 0
    for (dd, E), g in q.groupby(["day", "E"]):
        used, spent, p = set(), 0.0, 0.0
        for x in g.itertuples():
            sg = (x.coin, x.K)
            if sg in used or spent + 10 * x.px > OPEN + .3:
                continue
            used.add(sg)
            spent += 10 * x.px
            p += 10 * x.pnl
            n += 1
            lost += x.won < .5
        day[dd] = day.get(dd, 0.0) + p
    return pd.Series(day), n, lost


for lo, hi in ((.95, .9901), (.90, .95)):
    for F in (0.0, .985, .99, .995, .997, .999):
        for e in (.0, .005, .01):
            for tmin in (60,):
                r = []
                for k, d in S.items():
                    q = d[(d.px >= lo) & (d.px < hi) & (d.f8 >= F) & (d.f8 - d.px - d.fee >= e) & (d.tau > tmin)].drop_duplicates(["cid", "yes"])
                    days = sorted(d.day.unique())
                    if len(q) < 10:
                        r.append(f"n {len(q)}")
                        continue
                    g = q.groupby("day").pnl.sum().reindex(days, fill_value=0.0)
                    m, n, l = money(q)
                    m = m.reindex(days, fill_value=0.0)
                    r.append(f"n {len(q)/len(days):4.1f}/day lost {100*(1-q.won.mean()):4.2f}% (table {100*(1-q.f8.mean()):4.2f}%) {100*q.pnl.mean():+5.2f} c t {g.mean()/(g.std()/len(g)**.5):+5.1f} | {n/len(days):4.1f}/day {l} lost {m.mean():+5.2f}$/day worst {m.min():+6.1f}")
                print(f"{lo:.2f}-{hi:.2f} chance >= {F:.3f} margin >= {100*e:3.1f} c | old {r[0]} || new {r[1]}")
