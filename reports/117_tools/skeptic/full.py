import numpy as np, pandas as pd, math
import stats
from stats import data, F, Q
from decomp import qk, wsig, boot_ratio_diff
# full-fill estimator: v30 where the 30-s markout exists, else the model-free settle outcome (late-window fills)
for u in data:
    df=data[u][0]
    if len(df): df['vf']=np.where(df['v30'].notna(),df['v30'],df['oc'])
def vf(df):
    x=df[df['vf'].notna()]; sh=x['size'].sum(); m=(x['vf']*x['size']).sum()/sh
    g=((x['vf']-m)*x['size']).groupby(x['key']).sum(); se=math.sqrt((g**2).sum())/sh
    return 100*m,100*se,sh,x['key'].nunique()
print('###### FULL-FILL estimator (late-window fills use settle outcome) vs the verdict-tool value30')
for u in ('live','v2','v2h','v3h','v7','v7e','v7f'):
    a=vf(F(u)); b=stats.v30(F(u)); print(f'{u:4s} full {a[0]:6.2f} (se {a[1]:4.2f}, {a[3]} win, {a[2]:.0f} sh) | value30 {b[0]:6.2f} (se {b[1]:4.2f}) | delta {a[0]-b[0]:+.2f}')
v2=F('v2'); hot=v2[v2['sig']>=1.3]; calm=v2[v2['sig']<1.3]
print('plain v2 full: hot %.2f (se %.2f) calm %.2f (se %.2f) ; value30: hot %.2f calm %.2f'%(*vf(hot)[:2],*vf(calm)[:2],stats.v30(hot)[0],stats.v30(calm)[0]))
def per_win(u,keys,col='vf'):
    df=F(u); x=df[df[col].notna()&df['key'].isin(keys)]
    X=(x[col]*x['size']).groupby(x['key']).sum().reindex(keys).fillna(0.0).values; S=x['size'].groupby(x['key']).sum().reindex(keys).fillna(0.0).values; return X,S
def cmp(a,b,keys,label):
    keys=sorted(keys); Xa,Sa=per_win(a,keys); Xb,Sb=per_win(b,keys); r=boot_ratio_diff(Xa,Sa,Xb,Sb)
    print(f'{label:30s} n_win {len(keys):4d} | {a} {100*Xa.sum()/Sa.sum():6.2f} c/sh (${Xa.sum():7.2f}) | {b} {100*Xb.sum()/Sb.sum():6.2f} (${Xb.sum():7.2f}) | diff {r[0]:5.2f} se {r[1]:4.2f} CI[{r[2]:5.2f},{r[3]:5.2f}]')
print('\n###### haircuts on the FULL-FILL estimator (same windows)')
cmp('live','v2',qk['v2']&qk['live'],'live - plain v2 (calm)')
cmp('v2h','v2',qk['v2']&qk['v2h'],'v2h - plain v2 (hot)')
ck=sorted(qk['v7']&qk['v7e']&qk['v7f'])
print('\n###### v7 family on the 98 common windows, FULL-FILL $ per window (paired)')
P={}
for u in ('v7','v7e','v7f','v2h','v2'): P[u]=per_win(u,ck)
for u in P: print(f'{u:4s} $ {P[u][0].sum():7.2f} ({P[u][0].mean():+.3f}/win) shares {P[u][1].sum():5.0f}  c/sh {100*P[u][0].sum()/P[u][1].sum():5.2f}')
for u in ('v7e','v7f','v2h'):
    d=P[u][0]-P['v7'][0]; print(f'  {u} - v7: {d.mean():+.3f} $/win, paired t {d.mean()/(d.std(ddof=1)/math.sqrt(len(d))):+.2f}')
# one more: v2h hot value on full estimator by half (alternating windows) for holdout flavour
f=F('v2h'); ev=f[(f['win']//300)%2==0]; od=f[(f['win']//300)%2==1]
print('\nv2h full-fill, even windows %.2f (se %.2f, %d win) | odd windows %.2f (se %.2f, %d win)'%(*vf(ev)[:2],vf(ev)[3],*vf(od)[:2],vf(od)[3]))
f=F('v7'); ev=f[(f['win']//300)%2==0]; od=f[(f['win']//300)%2==1]
print('v7  full-fill, even windows %.2f (se %.2f, %d win) | odd windows %.2f (se %.2f, %d win)'%(*vf(ev)[:2],vf(ev)[3],*vf(od)[:2],vf(od)[3]))
