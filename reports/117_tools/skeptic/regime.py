import pickle, numpy as np, pandas as pd, math
from stats import *
from decomp import per_window, qk, sigma_at, wsig, boot_ratio_diff
import decomp
print('\n###### (a) WHERE the haircut lives: edge vs mo30 (c/sh, share-weighted), by unit and regime')
def comp(df,label):
    x=df[df['v30'].notna()]; sh=x['size'].sum()
    e=(x['edge']*x['size']).sum()/sh*100; m=(x['mo30']*x['size']).sum()/sh*100
    stale=x.loc[x['edge']<0,'size'].sum()/sh
    print(f'{label:30s} sh {sh:6.0f} edge {e:6.2f}  mo30 {m:6.2f}  v30 {e+m:6.2f} | stale(edge<0) share {stale:.2f} | mean rel {x["rel"].mean():5.0f}s lag_ms {x["lag"].median():.0f}')
l=F('live'); v2=F('v2')
comp(l,'live (calm)')
ks_live=set(l['key'])|set(qk['live'])
comp(v2[v2['key'].isin(qk['live'])],'plain v2 same windows as live')
comp(v2[(v2['sig']<1.3)],'plain v2 calm all')
comp(v2[(v2['sig']>=1.3)],'plain v2 hot all')
comp(v2[v2['key'].isin(qk['v2h'])],'plain v2 same win as v2h')
comp(F('v2h'),'v2h (hot)')
comp(F('v7'),'v7 (hot)')
print('\n###### (b) plain v2 vs honest v2h on SAME windows by trailing sigma at window start')
c2=sorted(qk['v2']&qk['v2h']); ws=np.array([wsig(k) for k in c2])
for lo,hi in ((0,1.8),(1.8,2.5),(2.5,99)):
    ks=[k for k,s in zip(c2,ws) if lo<=s<hi]
    if len(ks)>5: decomp.compare('v2h','v2',ks,f'sigma_start [{lo},{hi})')
print('\n###### (c) WINDOW-LEVEL plain v2, ALL quoted windows (zeros incl.), gate on trailing sigma at window START (causal)')
allk=sorted(qk['v2']); wsg=np.array([wsig(k) for k in allk]); ok=~np.isnan(wsg); allk=[k for k,o in zip(allk,ok) if o]; wsg=wsg[ok]
X,S,O,So=per_window('v2',allk)
day=pd.to_datetime([int(k.split('-')[1]) for k in allk],unit='s').strftime('%m-%d')
print('quoted windows',len(allk),'| with fills',int((So>0).sum()))
print(' gate   keptWin  frac  shares  $v30/win(kept)  c/sh   se_c  t   | $ total  | outcome$ total')
for thr in (0,0.5,0.8,1.0,1.3,1.6,2.0,2.5):
    m=wsg>=thr; Xk,Sk,Ok=X[m],S[m],O[m]
    mm=Xk.sum()/Sk.sum(); g=Xk-mm*Sk; se=100*math.sqrt((g**2).sum())/Sk.sum()
    print(f' >={thr:3.1f} {m.sum():6d} {m.mean():5.2f} {Sk.sum():7.0f}   {Xk.mean():7.3f}    {100*mm:5.2f} {se:5.2f} {100*mm/se:4.1f} | {Xk.sum():7.2f} | {Ok.sum():7.2f}')
print('\n  calm complement (<thr):')
for thr in (1.0,1.3,1.6):
    m=wsg<thr; Xk,Sk=X[m],S[m]; mm=Xk.sum()/Sk.sum(); g=Xk-mm*Sk; se=100*math.sqrt((g**2).sum())/Sk.sum()
    print(f' < {thr:3.1f} {m.sum():6d} {m.mean():5.2f} {Sk.sum():7.0f}   {Xk.mean():7.3f}    {100*mm:5.2f} {se:5.2f} {100*mm/se:4.1f} | {Xk.sum():7.2f}')
# by day x regime table (plain v2)
print('\n  plain v2 $ v30 per quoted window by day x regime (hot = sigma_start>=1.3)')
t=pd.DataFrame(dict(day=day,hot=wsg>=1.3,X=X,S=S,O=O))
print(t.groupby(['day','hot']).agg(n=('X','size'),shares=('S','sum'),X=('X','sum'),O=('O','sum')).assign(c_sh=lambda d:100*d.X/d.shares).round(2).to_string())
# within-day regression: window X per share on sigma_start with day fixed effects (cluster by window ~ robust)
import numpy.linalg as la
m=S>0
y=(X[m]/S[m]); w=S[m]; s=np.log(wsg[m]); d=pd.get_dummies(day[m]).values.astype(float)
def wls(y,Xm,w):
    W=np.sqrt(w); b=la.lstsq(Xm*W[:,None],y*W,rcond=None)[0]; r=(y-Xm@b)*W; 
    XtX=la.inv((Xm*W[:,None]).T@(Xm*W[:,None])); meat=(Xm*W[:,None]*r[:,None]).T@(Xm*W[:,None]*r[:,None]); V=XtX@meat@XtX; return b,np.sqrt(np.diag(V))
b,se=wls(y,np.column_stack([np.ones(m.sum()),s]),w); print('\nWLS v30/sh ~ a + b*log(sigma_start) (windows with fills, weights=shares): b = %.2f c per log-unit (se %.2f, t %.1f)'%(100*b[1],100*se[1],b[1]/se[1]))
b2,se2=wls(y,np.column_stack([d,s]),w); print('with day fixed effects (within-day only): b = %.2f c (se %.2f, t %.1f)'%(100*b2[-1],100*se2[-1],b2[-1]/se2[-1]))
# restrict to calm-ish days 26 Nov-2 Dec
cm=m&(pd.Series(day).isin(['11-26','11-27','11-28','11-29','11-30','12-01','12-02']).values)
mm_=cm[m]
b3,se3=wls(y[mm_],np.column_stack([np.ones(mm_.sum()),s[mm_]]),w[mm_]); print('26 Nov-2 Dec only (the calm week): b = %.2f c per log-sigma (se %.2f, t %.1f), n=%d'%(100*b3[1],100*se3[1],b3[1]/se3[1],mm_.sum()))
