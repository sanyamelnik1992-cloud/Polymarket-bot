import numpy as np, pandas as pd, math, datetime
from stats import *
print('###### missing-mo30 fills: is value30 biased by dropping them? (they have edge but no 30-s markout)')
for u in ('live','v2','v2h','v3h','v7','v7e','v7f'):
    df=F(u); m=df['mo30'].isna(); a=df[m]; b=df[~m]
    if len(a)==0: continue
    o_a=oc(a); o_b=oc(b)
    print(f'{u:4s} no-mo30 fills {m.sum():4d}/{len(df)} ({a["size"].sum()/df["size"].sum():4.2f} of shares) rel median {a.rel.median():5.0f}s (with mo30: {b.rel.median():5.0f}s) | rel>270: {(a.rel>270).mean():.2f} | edge {100*(a.edge*a["size"]).sum()/a["size"].sum():5.2f} vs {100*(b.edge*b["size"]).sum()/b["size"].sum():5.2f} | outcome c/sh {o_a[0]:6.2f} (se {o_a[1]:5.2f}) vs with-mo30 {o_b[0]:5.2f}')
print('\n###### uptime: quoted windows per unit per elapsed hour (to convert $/window to $/day honestly)')
for u in ('v2','v2h','v7','v7e','v7f'):
    q=sorted(Q(u).keys(), key=lambda k:int(k.split('-')[1])); s=[int(k.split('-')[1]) for k in q]
    s0=max(s[0], 1796327640 if u in('v2','v2h','v3h','v7') else s[0]); s1=s[-1]; n=sum(1 for x in s if x>=s0)
    print(f'{u:4s} windows quoted since {datetime.datetime.utcfromtimestamp(s0):%d %b %H:%M}: {n} over {(s1-s0)/3600:5.1f} h = {n/((s1-s0)/3600)*24:5.0f}/day-equivalent (max 288)')
print('\n###### pooled hot-regime honest estimate across the two best-powered units (v2h, v7) on 3-4 Dec (same hours; NOT independent)')
for u in ('v2h','v7'):
    x=F(u); print(fmt(x,u))
x=pd.concat([F('v2h'),F('v7')]); print(fmt(x,'v2h+v7 pooled (corr windows)'))
print('\n###### stale vs non-stale OUTCOME gap per unit with window-cluster se (model-free check of the stale claim)')
for u in ('live','v2h','v7','v2'):
    x=F(u); s=x[x['edge']<0]; n=x[x['edge']>=0]
    a=oc(s); b=oc(n); d=a[0]-b[0]; se=math.hypot(a[1],b[1])
    print(f'{u:4s} stale outcome {a[0]:6.2f} (se {a[1]:5.2f}, {a[2]:5.0f} sh) | non-stale {b[0]:6.2f} (se {b[1]:5.2f}, {b[2]:5.0f} sh) | gap {d:6.2f} (se {se:5.2f}, t {d/se:4.1f})')
