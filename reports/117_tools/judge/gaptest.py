import sys; sys.path.insert(0,'/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import *
import numpy as np
rng=np.random.default_rng(7)
df=load(); base=df[df['v30'].notna()].copy(); base['hon']=base['unit'].isin(HON)
for c in ['v30','mo30','pnl_out_ps','mm30','edge','depth','price']: base[c+'c']=base[c]*100
base['qgap']=(base['qp']-(base['bb']+base['ba'])/2)*100; base['aq']=base['qgap'].abs()
base['qgp']=base['qgap'].clip(lower=0,upper=12)
hon=base[base['hon']]; live=base[base['unit']=='maker-live']
v2=base[base['unit']=='maker-v2']; v2c=v2[~v2['hot']]; v2h_=v2[v2['hot']]
S={'HON':hon,'V2calm':v2c,'V2hot':v2h_,'LIVE':live}
def kept_minus_removed(d,keep,col):
    return cl_diff(d,keep,col)
print('== kept (G1: qgap>=4 / G2: |qgap|>=4) MINUS removed, window-clustered; model-free columns: mid-markout mm30c and outcome per share')
for n,d in S.items():
    for gname,keep in [('G1',d['qgap']>=4),('G2',d['aq']>=4)]:
        out=[]
        for col in ['mm30c','pnl_out_psc','v30c']:
            dd,se,t=cl_diff(d,keep,col); out.append(f'{col[:-1]} {dd:6.2f} (t {t:4.1f})')
        print(f'  {n:7s} {gname} kept {100*d.loc[keep,"size"].sum()/d["size"].sum():4.1f}% sh | '+' | '.join(out))
print('\n== placebo: permute qgap among fills within unit x day (500x); share of permutations with |kept-removed| >= observed (mid-markout, outcome) for G1(4)')
for n,d in S.items():
    d=d.copy(); obs={}
    for col in ['mm30c','pnl_out_psc']:
        obs[col]=cl_diff(d,d['qgap']>=4,col)[0]
    cnt={k:0 for k in obs}; R=300
    grp=d.groupby(['unit','day']).indices
    q=d['qgap'].to_numpy().copy()
    for r in range(R):
        qq=q.copy()
        for k,ix in grp.items(): qq[ix]=rng.permutation(q[ix])
        d['qperm']=qq
        for col in obs:
            v=cl_diff(d,d['qperm']>=4,col)[0]
            if abs(v)>=abs(obs[col]): cnt[col]+=1
    print(f'  {n:7s} observed mm30 {obs["mm30c"]:5.2f} (perm p={cnt["mm30c"]/R:.3f}) | outcome {obs["pnl_out_psc"]:6.2f} (perm p={cnt["pnl_out_psc"]/R:.3f})')
print('\n== controls: WLS (cluster by window) of mid-markout / outcome on qgp=max(qgap,0) + depth + price + price^2 + sigma + rel')
for n,d in S.items():
    d=d.copy(); d['p2']=d['pricec']**2/100; d['sg']=d['sigma'].fillna(d['sigma'].median())
    for col in ['mm30c','pnl_out_psc']:
        try:
            b,N,G=wls_cl(d,col,['qgp','depthc','pricec','p2','sg','rel'])
            print(f'  {n:7s} {col[:-1]:10s} n={N:5d} win={G:4d}  qgp slope {b["qgp"][0]:5.2f} (t {b["qgp"][2]:4.1f})  depth {b["depthc"][0]:5.2f} (t {b["depthc"][2]:4.1f})  sigma {b["sg"][0]:5.2f} (t {b["sg"][2]:4.1f})')
        except Exception as e: print(n,col,'err',e)
print('\n== regime split inside HON (hot only by construction) and V2: gap effect by sigma>=2.3 vs <2.3 (mid-markout slope on qgp)')
for n,d in [('HON',hon),('V2all',v2)]:
    for lab,m in [('sigma<1.3',d['sigma']<1.3),('1.3-2.3',(d['sigma']>=1.3)&(d['sigma']<2.3)),('>=2.3',d['sigma']>=2.3)]:
        x=d[m]
        if len(x)<80: continue
        b,N,G=wls_cl(x,'mm30c',['qgp']); b2,_,_=wls_cl(x,'pnl_out_psc',['qgp'])
        print(f'  {n:6s} {lab:9s} n={N:5d} win={G:4d} mid-mk slope {b["qgp"][0]:5.2f} (t {b["qgp"][2]:4.1f}) | outcome slope {b2["qgp"][0]:5.2f} (t {b2["qgp"][2]:4.1f})')
