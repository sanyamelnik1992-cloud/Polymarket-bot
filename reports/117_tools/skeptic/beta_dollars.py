import pickle, numpy as np, pandas as pd, math, json
from stats import *
from decomp import per_window, qk, wsig, sigma_at
OUT=json.load(open('/private/tmp/claude-501/s/439239089489/scratchpad/d5/outcomes.json'))
rng=np.random.default_rng(5)
print('###### (iv) fair-vs-mid beta (outcome - mid on fair - mid), one obs per window, all v2 windows with Gamma outcome')
fv=data['v2'][4]; rec=[]
for k,l in fv.items():
    st=int(k.split('-')[1]); o=OUT.get(k)
    if o is None: continue
    for target in (60,100,150,200,250):
        best=None
        for (t,mid,p) in l:
            rel=t-st
            if abs(rel-target)<=15 and (best is None or abs(rel-target)<abs(best[0]-target)): best=(rel,mid,p)
        if best: rec.append(dict(key=k,tgt=target,mid=best[1],p=best[2],o=o,day=pd.to_datetime(st,unit='s').strftime('%m-%d'),st=st))
R=pd.DataFrame(rec); print('fv records per target:',R.groupby('tgt').size().to_dict() if len(R) else 'EMPTY', '| fv windows',len(fv),'| example',list(fv.items())[0][1][:3]); R['gap']=R.p-R.mid; R['y']=R.o-R.mid
def ols(x,y):
    X=np.column_stack([np.ones(len(x)),x]); b=np.linalg.lstsq(X,y,rcond=None)[0]; r=y-X@b
    A=np.linalg.pinv(X.T@X); V=A@((X*r[:,None]).T@(X*r[:,None]))@A; return b[1],math.sqrt(max(V[1,1],1e-18)),len(x)
for tgt in (60,100,150,200,250):
    x=R[R.tgt==tgt]; b,s,n=ols(x.gap.values,x.y.values)
    ev=x[(x.st//300)%2==0]; od=x[(x.st//300)%2==1]
    be,se_,_=ols(ev.gap.values,ev.y.values); bo,so,_=ols(od.gap.values,od.y.values)
    print(f' rel~{tgt:3d}s n={n:4d} beta {b:5.2f} (se {s:4.2f}, t {b/s:4.1f}) | even {be:5.2f} ({se_:.2f}) | odd {bo:5.2f} ({so:.2f})')
x=R[R.tgt==150].copy()
print(' by day @150s:',{d:(round(ols(g.gap.values,g.y.values)[0],2),round(ols(g.gap.values,g.y.values)[1],2),len(g)) for d,g in x.groupby('day') if len(g)>50})
x['hot']=[wsig(k)>=1.3 for k in x.key]
for h,g in x.groupby('hot'): b,s,n=ols(g.gap.values,g.y.values); print(f'   hot={h}: beta {b:.2f} (se {s:.2f}) n={n}')
for lo,hi in ((-1,-0.08),(-0.08,-0.03),(-0.03,0.03),(0.03,0.08),(0.08,1)):
    g=x[(x.gap>=lo)&(x.gap<hi)]; print(f'   gap [{lo:5.2f},{hi:5.2f}) n={len(g):4d} mean(outcome-mid) {100*g.y.mean():6.2f} c (se {100*g.y.std()/math.sqrt(max(len(g),1)):.2f}) mean gap {100*g.gap.mean():5.2f}')
print('\n###### regime persistence of the causal gate (sigma at window start >= 1.3), plain v2 quoted windows')
ks=sorted(qk['v2']); st=np.array([int(k.split('-')[1]) for k in ks]); sg=np.array([sigma_at(s) for s in st]); ok=~np.isnan(sg); st,sg=st[ok],sg[ok]
H=(sg>=1.3).astype(int); print('P(hot) %.2f over %d windows'%(H.mean(),len(H)))
# map to consecutive 300-s slots
slot={s//300:h for s,h in zip(st,H)}
for k in (1,3,6,12,36,72,144):
    pairs=[(slot[a],slot[a+k]) for a in slot if a+k in slot]; a=np.array(pairs)
    pH=a[a[:,0]==1,1].mean(); pC=a[a[:,0]==0,1].mean() if (a[:,0]==0).any() else float('nan')
    print(f'  lag {k:3d} windows ({k*5/60:5.1f} h): P(hot | hot now) {pH:.2f}  P(hot | calm now) {pC:.2f}  n={len(a)}')
# episodes
s_=sorted(slot); runs=[]; cur=None
for a in s_:
    h=slot[a]
    if cur and cur[0]==h and a-cur[2]<=2: cur[1]+=1; cur[2]=a
    else:
        if cur: runs.append(tuple(cur))
        cur=[h,1,a]
runs.append(tuple(cur)); hr=[r[1] for r in runs if r[0]==1]
print('  hot episodes (runs of consecutive hot windows): n=%d, median %d windows, max %d; windows in episodes >=24 windows (2h): %d of %d hot'%(len(hr),np.median(hr),max(hr),sum(x for x in hr if x>=24),sum(hr)))
print('\n###### DOLLARS: per-window bootstrap of daily PnL for the honest hot units (5 shares/rung as run)')
for u,desc in (('v2h','v2h-like (6.3 sh/quoted win)'),('v7','v7 ladder (12.3 sh/quoted win)')):
    ks=sorted(qk[u]); X,S,O,So=per_window(u,ks)
    n=len(ks); ex=X.sum()/S.sum()
    print(f'{u}: quoted {n}, shares/win {S.mean():.2f}, v30 {100*ex:.2f} c/sh; outcome $/win {O.mean():+.3f} sd {O.std(ddof=1):.2f}; v30 $/win {X.mean():+.3f} sd {X.std(ddof=1):.2f}')
    for eff in (0.5,1.0,2.0):
        for mult in (1,4,10):
            # daily = 288 windows resampled; PnL = outcome-noise around expected: use centred outcome $ + shares*eff
            Oc=(O-O.mean()); sh=S
            days=[]
            for _ in range(4000):
                j=rng.integers(0,n,288); days.append((sh[j]*eff/100).sum()*mult + Oc[j].sum()*mult)
            d=np.array(days)
            print(f'   edge {eff:3.1f} c/sh x{mult:2d} ({5*mult:3d} sh/rung): mean ${d.mean():7.1f}/day  sd ${d.std():6.1f}  P(day<0) {np.mean(d<0):.2f}  5%-worst day ${np.percentile(d,5):7.1f}  1%-worst ${np.percentile(d,1):7.1f}  P(day<-$40) {np.mean(d<-40):.3f}')
