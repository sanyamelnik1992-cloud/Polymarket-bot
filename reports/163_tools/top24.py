"""The top zone over the whole last day, both families: first purchase per market side in each period; chance >= f, margin >= 0.5 c after the fee."""
import sys, numpy as np, pandas as pd
O=sys.argv[1]
D={k: pd.concat([pd.read_pickle(f"{O}/p24_above_{k}.pkl"), pd.read_pickle(f"{O}/p24_range_{k}.pkl")], ignore_index=True) for k in ("old","new")}
P=[(0,1),(1,2),(2,4),(4,8),(8,12),(12,24)]
def line(q, days):
    if len(q)<5: return f"n {len(q)}"
    g=q.groupby("E").pnl.sum().reindex(days, fill_value=0.0)
    return f"{len(q)/len(days):4.1f}/day n {len(q):4d} lost {int((q.won<.5).sum()):3d} ({100*(q.won<.5).mean():4.2f}%, table {100*(1-q.fair.mean()):4.2f}%) {100*q.pnl.mean():+5.2f} c t {g.mean()/(g.std()/len(g)**.5):+5.1f}"
for f in (.99,.995,.997):
    print(f"asks 0.95-0.99, chance >= {f}")
    for a,b in P+[(2,8)]:
        r=[]
        for k,d in D.items():
            days=sorted(d.E.unique())
            q=d[(d.p>=.95)&(d.p<.9901)&(d.fair>=f)&(d.edge>=.005)&(d.tau>max(a*3600,60))&(d.tau<=b*3600)].sort_values("t").drop_duplicates(["cid","out"])
            r.append(f"{k}: {line(q,days)}")
        print(f"  {a:2d}-{b:2d} h  "+" | ".join(r))
# one entry per market over 0..H hours: what a longer window adds with one bet a market
print("one entry per market side from H hours before the end")
for H in (2,4,8,12,24):
    r=[]
    for k,d in D.items():
        days=sorted(d.E.unique())
        q=d[(d.p>=.95)&(d.p<.9901)&(d.fair>=.995)&(d.edge>=.005)&(d.tau>60)&(d.tau<=H*3600)].sort_values("t").drop_duplicates(["cid","out"])
        r.append(f"{k}: {line(q,days)}")
    print(f"  {H:2d} h  "+" | ".join(r))
# capacity in the last 2 hours: shares offered in the zone
print("capacity, last 2 h, chance >= 0.995: all qualifying purchases of a market side")
for k,d in D.items():
    days=sorted(d.E.unique())
    q=d[(d.p>=.95)&(d.p<.9901)&(d.fair>=.995)&(d.edge>=.005)&(d.tau>60)&(d.tau<=7200)].copy()
    g=q.groupby(["E","cid","out"]).agg(sz=("sz","sum"),n=("sz","size"),won=("won","first"))
    print(k,"market sides a day",round(len(g)/len(days),1),"shares per side: median",round(g.sz.median()),"mean",round(g.sz.mean()),"a day",round(g.sz.sum()/len(days)),
          "| profit if everything were ours $/day",round((q.sz*q.pnl).sum()/len(days),2))
    for cap in (10,30,100,300,1000):
        q["cum"]=q.sort_values("t").groupby(["cid","out"]).sz.cumsum()
        prev=q.cum-q.sz
        take=np.clip(cap-prev,0,q.sz)
        print("   cap",cap,"shares a side: $/day",round((take*q.pnl).sum()/len(days),2),"lost sides",int((g.won<.5).sum()),"money in the market a day $",round((take*q.p).sum()/len(days)))
