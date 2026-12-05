import pickle, numpy as np, pandas as pd, math
from stats import *
from decomp import per_window, qk, wsig, sigma_at
rng=np.random.default_rng(3)
print('\n###### (i) cluster robustness of the t statistics: window vs hour vs 6-h vs day clusters (ratio estimator, c/sh)')
def se_cl(df,clus):
    x=df[df['v30'].notna()]; sh=x['size'].sum(); m=(x['v30']*x['size']).sum()/sh
    g=((x['v30']-m)*x['size']).groupby(clus(x)).sum(); return 100*m,100*math.sqrt((g**2).sum())/sh,x['key'].nunique(),g.size
hr=lambda x:(x['t']//3600).astype(int); h6=lambda x:(x['t']//21600).astype(int); dd=lambda x:(x['t']//86400).astype(int); wk=lambda x:x['key']
for u in ('v2','v2h','v3h','v7','v7e','v7f','live'):
    r=[se_cl(F(u),c) for c in (wk,hr,h6,dd)]
    print(f'{u:5s} v30 {r[0][0]:5.2f} | se window {r[0][1]:4.2f} (n={r[0][3]}) | hour {r[1][1]:4.2f} (n={r[1][3]}) | 6h {r[2][1]:4.2f} (n={r[2][3]}) | day {r[3][1]:4.2f} (n={r[3][3]}) | design effect hour/window {r[1][1]/r[0][1]:.2f}')
late=F('v2'); late=late[late['t']>=1796327640]
r=[se_cl(late,c) for c in (wk,hr,h6)]; print('v2 late(3-4Dec) v30 %.2f se window %.2f hour %.2f 6h %.2f (n=%d,%d,%d)'%(r[0][0],r[0][1],r[1][1],r[2][1],r[0][3],r[1][3],r[2][3]))
print('\n###### (ii) STALE-fill claim: is it mechanical? decomposition by edge group, pooled 4 honest units + live (c/sh); outcome PnL is model-free')
rows=[]
for u in ('live','v2h','v3h','v7','v7e','v7f'): rows.append(F(u))
A=pd.concat(rows); A=A[A['v30'].notna()]
A['eg']=pd.cut(A['edge'],[-1,-0.02,0,0.01,0.02,0.04,1],labels=['<-2c','-2..0','0..1','1..2','2..4','>4c'])
print(' group   shares  edge   mo30   v30   outcome(c/sh)  se_out | share of total shares')
tot=A['size'].sum()
for g,x in A.groupby('eg',observed=True):
    sh=x['size'].sum(); o=oc(x)
    print(f' {str(g):6s} {sh:7.0f} {100*(x.edge*x["size"]).sum()/sh:6.2f} {100*(x.mo30*x["size"]).sum()/sh:6.2f} {100*(x.v30*x["size"]).sum()/sh:6.2f}   {o[0]:7.2f}   {o[1]:5.2f} | {sh/tot:5.2f}')
st=A[A['edge']<0]; ns=A[A['edge']>=0]
print(' stale (edge<0): mean edge %.2f, mo30 %.2f (c/sh) ; outcome %.2f | non-stale: edge %.2f mo30 %.2f outcome %.2f'%(
  100*(st.edge*st['size']).sum()/st['size'].sum(),100*(st.mo30*st['size']).sum()/st['size'].sum(),oc(st)[0],
  100*(ns.edge*ns['size']).sum()/ns['size'].sum(),100*(ns.mo30*ns['size']).sum()/ns['size'].sum(),oc(ns)[0]))
print('   -> the part of the stale/non-stale value30 gap that is the edge term itself (mechanical) vs the post-fill drift mo30 and the model-free outcome gap')
# by unit: stale vs non-stale mo30 and outcome
for u in ('live','v2h','v7','v2'):
    x=F(u); x=x[x['v30'].notna()]; s=x[x['edge']<0]; n=x[x['edge']>=0]
    print(f'  {u:4s} stale sh {s["size"].sum():6.0f} mo30 {100*(s.mo30*s["size"]).sum()/s["size"].sum():6.2f} outcome-edge-free {oc(s)[0]:6.2f} | non-stale sh {n["size"].sum():6.0f} mo30 {100*(n.mo30*n["size"]).sum()/n["size"].sum():6.2f} outcome {oc(n)[0]:6.2f}')
print('\n###### (iii) both sides vs one side per window (plain v2 = 1171 windows; v2h; v7) : post-treatment conditioning check')
for u in ('v2','v2h','v7'):
    x=F(u); x=x[x['v30'].notna()]
    g=x.groupby('key').agg(nU=('side',lambda s:(s=='U').sum()),nD=('side',lambda s:(s=='D').sum()),X=('v30',lambda s:0))
    x=x.assign(c=x['v30']*x['size'], o=x['oc']*x['size'])
    w=x.groupby('key').agg(c=('c','sum'),o=('o','sum'),sh=('size','sum'),nU=('side',lambda s:(s=='U').any()),nD=('side',lambda s:(s=='D').any()))
    w['both']=w.nU&w.nD
    for b,gg in w.groupby('both'):
        print(f'  {u:4s} both={b!s:5s} windows {len(gg):4d} shares {gg.sh.sum():6.0f} v30$ {gg.c.sum():7.2f} ({100*gg.c.sum()/gg.sh.sum():5.2f} c/sh) outcome$ {gg.o.sum():7.2f} ({100*gg.o.sum()/gg.sh.sum():5.2f} c/sh)')
print('\n###### (iv) fair-vs-mid beta, outcome - mid = a + b (fair - mid): window = 1 obs at rel~150s, all v2 windows (outcome from Gamma, no selection)')
fv=data['v2'][4]; rec=[]
for k,l in fv.items():
    st=int(k.split('-')[1]); o=OUT.get(k)
    if o is None: continue
    for target in (60,100,150,200,250):
        best=None
        for (t,mid,p) in l:
            rel=t-st
            if 0<=rel<=target and (best is None or rel>best[0]): best=(rel,mid,p)
        if best and target-best[0]<20: rec.append(dict(key=k,tgt=target,mid=best[1],p=best[2],o=o,day=pd.to_datetime(st,unit='s').strftime('%m-%d'),st=st))
R=pd.DataFrame(rec); R['gap']=R.p-R.mid; R['y']=R.o-R.mid
def ols(x,y):
    X=np.column_stack([np.ones(len(x)),x]); b=np.linalg.lstsq(X,y,rcond=None)[0]; r=y-X@b
    V=np.linalg.inv(X.T@X)@((X*r[:,None]).T@(X*r[:,None]))@np.linalg.inv(X.T@X); return b[1],math.sqrt(V[1,1]),len(x)
for tgt in (60,100,150,200,250):
    x=R[R.tgt==tgt]; b,s,n=ols(x.gap.values,x.y.values)
    ev=x[(x.st//300)%2==0]; od=x[(x.st//300)%2==1]
    be,se_,_=ols(ev.gap.values,ev.y.values); bo,so,_=ols(od.gap.values,od.y.values)
    print(f' rel~{tgt:3d}s n={n:4d} beta {b:5.2f} (se {s:4.2f}, t {b/s:4.1f}) | even windows {be:5.2f} ({se_:.2f}) | odd windows {bo:5.2f} ({so:.2f})')
x=R[R.tgt==150]
print(' by day at rel~150:',{d:(round(ols(g.gap.values,g.y.values)[0],2),round(ols(g.gap.values,g.y.values)[1],2),len(g)) for d,g in x.groupby('day') if len(g)>50})
x2=x.assign(hot=[wsig(k)>=1.3 for k in x.key])
for h,g in x2.groupby('hot'): b,s,n=ols(g.gap.values,g.y.values); print(f'   hot={h}: beta {b:.2f} (se {s:.2f}) n={n}')
# economics: is gap>=8c exploitable? by gap sign: mean(outcome-mid) 
for lo,hi in ((-1,-0.08),(-0.08,-0.03),(-0.03,0.03),(0.03,0.08),(0.08,1)):
    g=x[(x.gap>=lo)&(x.gap<hi)]; print(f'   gap in [{lo:5.2f},{hi:5.2f}) n={len(g):4d} mean(outcome-mid) {100*g.y.mean():6.2f} c  (se {100*g.y.std()/math.sqrt(len(g)):.2f})  mean gap {100*g.gap.mean():5.2f}')
