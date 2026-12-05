# ROUND 2 task 2b: bootstrap (by window) of the gate scenarios in $ per unit-day, windows-with-fills, power for a forward test
import os, sys, math, pickle
os.chdir('/private/tmp/claude-501/s/439239089489/scratchpad/debate/execution'); sys.path.insert(0,'.')
import numpy as np, pandas as pd
from lib import EV, wstart
F=pickle.load(open('fills2.pkl','rb')); E=pickle.load(open('episodes.pkl','rb')); UN=['maker-v7','maker-v7e','maker-v7f']
rng=np.random.default_rng(11)
eps=[];fl=[]
for u in UN:
    q=EV[u]['mm_quote'][['t','key','side','rung','p','bb','ba']].copy(); q['rung']=q.rung.astype(int)
    ep=E[u].merge(q.rename(columns={'t':'tq'}),on=['tq','key','side','rung'],how='left'); ep['unit']=u; eps.append(ep)
    f=F[u]; f=f[f.depth.notna()&f.p_q.notna()&f.bb_q.notna()&f.ba_q.notna()&f.has_out].copy(); f['unit']=u; fl.append(f)
EP=pd.concat(eps,ignore_index=True); FL=pd.concat(fl,ignore_index=True)
FL['gap']=(FL.p_q-(FL.bb_q+FL.ba_q)/2)*100; FL['mmd']=FL['size']*FL.v30m/100; FL['outd']=FL['size']*FL.pnl_sh; FL['v30d']=FL['size']*FL.v30
keys=sorted(EP.key.unique()); idx={k:i for i,k in enumerate(keys)}; n=len(keys)
uw=EP.groupby('key').unit.nunique().reindex(keys).fillna(0).values            # unit-windows with quotes per window
def arr(mask,col):
    x=FL[mask]; g=x.groupby('key')[col].sum(); a=np.zeros(n)
    for k,v in g.items():
        if k in idx: a[idx[k]]=v
    return a
masks={'all':FL.gap.notna(),'G1(4)':FL.gap>=4,'G2(4)':FL.gap.abs()>=4,'G1(5)':FL.gap>=5,'G2(5)':FL.gap.abs()>=5,'G2(3)':FL.gap.abs()>=3}
A={nm:{c:arr(m,c) for c in ('mmd','outd','v30d')} for nm,m in masks.items()}
hrs=uw*300/3600
B=3000; draws=rng.integers(0,n,(B,n))
def per_day(v): return v*24
print('$ per unit-day (hot regime, paper, honest broker, 5-share rungs), bootstrap by window (3000): mean (95% CI)')
res={}
for nm in masks:
    for c,lab in (('mmd','mid-marked'),('outd','outcome'),('v30d','fair-marked')):
        s=A[nm][c]; r=np.array([s[d].sum()/hrs[d].sum() for d in draws])*24
        res[(nm,c)]=r
        print(f'  {nm:6s} {lab:11s} {per_day(s.sum()/hrs.sum()):7.1f} ({np.quantile(r,.025):7.1f},{np.quantile(r,.975):7.1f})')
print('difference to the ungated unit ($ per unit-day): mean (95% CI), P(diff>0)')
for nm in ('G1(4)','G2(4)','G1(5)','G2(5)','G2(3)'):
    for c,lab in (('mmd','mid-marked'),('outd','outcome'),('v30d','fair-marked')):
        d=res[(nm,c)]-res[('all',c)]; print(f'  {nm:6s} {lab:11s} {d.mean():7.1f} ({np.quantile(d,.025):7.1f},{np.quantile(d,.975):7.1f})  P>0 {np.mean(d>0):.3f}')
# windows with fills, kept shares
for nm in ('all','G1(4)','G2(4)'):
    x=FL[masks[nm]]; print(f'{nm}: windows with a fill {x.key.nunique()} of {n} ({100*x.key.nunique()/n:.0f}%), shares {x["size"].sum():.0f}, fills {len(x)}')
# power: per-window paired difference of the mid-marked $ (gate minus all) over windows; windows needed for t=2.5 (v7 hours)
for nm in ('G1(4)','G2(4)'):
    for c in ('mmd','outd'):
        d=(A[nm][c]-A['all'][c]); m=d.mean(); sd=d.std(ddof=1)
        print(f'power {nm} {c}: mean diff per window ${m:.3f}, sd ${sd:.2f}; windows for t=2.5: {math.ceil((2.5*sd/abs(m))**2) if m!=0 else None} (~{(2.5*sd/abs(m))**2/288:.1f} days at 288 windows/day, one unit)')
# fills per window under the gate (v7 windows only), for sample-size planning
v7=FL[FL.unit=='maker-v7']; nv7=EP[EP.unit=='maker-v7'].key.nunique()
for nm in ('G1(4)','G2(4)'):
    x=v7[masks[nm].loc[v7.index]]; print(f'v7 under {nm}: windows with fills {x.key.nunique()}/{nv7} = {100*x.key.nunique()/nv7:.0f}%, shares per observed window {x["size"].sum()/nv7:.2f}')
