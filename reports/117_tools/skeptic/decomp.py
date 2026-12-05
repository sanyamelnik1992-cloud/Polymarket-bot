import pickle, numpy as np, pandas as pd, math, bisect
from stats import *
rng=np.random.default_rng(1)
# sigma series from v2 (most complete)
sig=data['v2'][2]; ts=[x[0] for x in sig]
def sigma_at(t):
    i=bisect.bisect_right(ts,t)-1
    return sig[i][1] if i>=0 and t-ts[i]<120 else np.nan
def per_window(u, keys):
    df=F(u); x=df[df['v30'].notna()&df['key'].isin(keys)]
    X=(x['v30']*x['size']).groupby(x['key']).sum().reindex(list(keys)).fillna(0.0)
    S=x['size'].groupby(x['key']).sum().reindex(list(keys)).fillna(0.0)
    y=df[df['key'].isin(keys)]
    O=(y['oc']*y['size']).groupby(y['key']).sum().reindex(list(keys)).fillna(0.0)
    So=y['size'].groupby(y['key']).sum().reindex(list(keys)).fillna(0.0)
    return X.values,S.values,O.values,So.values
def boot_ratio_diff(Xa,Sa,Xb,Sb,B=4000):
    n=len(Xa); out=np.empty(B)
    for i in range(B):
        j=rng.integers(0,n,n)
        out[i]=Xa[j].sum()/max(Sa[j].sum(),1e-9)-Xb[j].sum()/max(Sb[j].sum(),1e-9)
    return 100*np.array([Xa.sum()/Sa.sum()-Xb.sum()/Sb.sum(),out.std(),*np.percentile(out,[2.5,97.5])])
def compare(a,b,keys,label):
    keys=sorted(keys)
    Xa,Sa,Oa,Soa=per_window(a,keys); Xb,Sb,Ob,Sob=per_window(b,keys)
    r=boot_ratio_diff(Xa,Sa,Xb,Sb)
    print(f'{label:34s} n_win {len(keys):4d} | {a} v30 {100*Xa.sum()/max(Sa.sum(),1e-9):6.2f} c/sh ({Sa.sum():6.0f} sh, ${Xa.sum():7.2f}) | {b} v30 {100*Xb.sum()/max(Sb.sum(),1e-9):6.2f} ({Sb.sum():6.0f} sh, ${Xb.sum():7.2f}) | diff {r[0]:6.2f} se {r[1]:4.2f} CI[{r[2]:5.2f},{r[3]:5.2f}]'
          f' | outcome $ {Oa.sum():7.2f} vs {Ob.sum():7.2f}')
    return r
qk={u:set(Q(u)) for u in data}
print('quoted windows per unit',{u:len(v) for u,v in qk.items()})
# window sigma regime (trailing sigma at window start)
def wsig(k): return sigma_at(int(k.split('-')[1]))
# 1. v2 vs live on common windows (calm period)
common=qk['v2']&qk['live']
print('common v2-live windows',len(common))
compare('live','v2',common,'live vs plain v2, all common')
cs=[k for k in common if wsig(k)<1.3]; hs=[k for k in common if wsig(k)>=1.3]
compare('live','v2',cs,'  calm (sigma_start<1.3)')
if hs: compare('live','v2',hs,'  hot (>=1.3)')
# restricted to windows where either unit had fills? (selection) -> check windows where v2 has fills
# 2. v2 vs v2h on common windows (hot period)
for u in ('v2h','v3h'):
    c2=qk['v2']&qk[u]
    print(u,'common windows with v2',len(c2))
    compare(u,'v2',c2,f'{u} vs plain v2 (same windows)')
    ch=[k for k in c2 if wsig(k)>=1.3]; cc=[k for k in c2 if wsig(k)<1.3]
    compare(u,'v2',ch,'  hot (>=1.3)')
    if cc: compare(u,'v2',cc,'  calm (<1.3)')
# 3. v2 by sigma bin, whole history and by period
df=F('v2').copy(); df=df[df['v30'].notna()]
bins=[0,0.5,0.8,1.0,1.3,1.8,2.5,10]
df['sb']=pd.cut(df['sig'],bins)
print('\nPlain v2 by sigma-at-fill bin (all days 26 Nov - 4 Dec):')
for b,g in df.groupby('sb',observed=True): print(fmt(g,str(b)))
early=df[df['t']<1796327640]; late=df[df['t']>=1796327640]
print('\nPlain v2 26 Nov - 3 Dec 19:54 (the calm period):'); 
for b,g in early.groupby('sb',observed=True): print(fmt(g,str(b)))
print(fmt(early,'ALL early'))
print('\nPlain v2 3 Dec 19:54 - 4 Dec 21:09 (the hot period):')
for b,g in late.groupby('sb',observed=True): print(fmt(g,str(b)))
print(fmt(late,'ALL late'))
