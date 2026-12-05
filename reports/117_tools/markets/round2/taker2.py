"""Round 2 MARKETS part 2: periodic-sampled (fv only) forward mids; closing curve; bucket table; one-entry-per-window taker rule net of spread + fee + delay."""
import pickle, json, bisect, collections
import numpy as np, pandas as pd
D='/private/tmp/claude-501/s/439239089489/scratchpad/d5'
OUT=json.load(open(f'{D}/outcomes.json'))
F=pd.read_pickle('fv_feat.pkl')
R=pickle.load(open('r2.pkl','rb')); FV0=R['FV']
FEE=0.05
fee=lambda p: 100*FEE*p*(1-p)
# fv-only merged series (periodic sampling, independent of book moves)
ms=collections.defaultdict(list)
for k,t,m in zip(FV0.key,FV0.t,FV0.mid): ms[k].append((t,m))
MS={k:(np.array([x[0] for x in sorted(v)]),np.array([x[1] for x in sorted(v)])) for k,v in ms.items()}
def near(ts,t,tol):
    i=bisect.bisect_left(ts,t); best=None
    for j in (i-1,i):
        if 0<=j<len(ts) and abs(ts[j]-t)<=tol and (best is None or abs(ts[j]-t)<abs(ts[best]-t)): best=j
    return best
def fwd(key,t,h,tol):
    a=MS.get(key)
    if a is None: return np.nan
    j=near(a[0],t+h,tol)
    return np.nan if j is None else a[1][j]
for h,tol in ((0.5,0.3),(1,0.45),(2,0.9),(5,1.5),(10,2.5),(30,3.0),(60,4.0)):
    f=np.array([fwd(k,t,h,tol) for k,t in zip(F.key,F.t)])
    F[f'dU{h}']=100*(f-F.mid); F[f'd{h}']=np.where(F.tok=='U',F[f'dU{h}'],-F[f'dU{h}'])
F['ocU']=100*(F.winU-F.mid); F['oc']=100*(F.win-F.m)
F.to_pickle('fv_feat2.pkl')
def clus_slope(df,x,y):
    d=df.dropna(subset=[x,y])
    if len(d)<60 or d[x].std()==0: return (np.nan,np.nan,len(d))
    xm=d[x].mean(); ym=d[y].mean(); xc=d[x]-xm; b=(xc*(d[y]-ym)).sum()/(xc**2).sum(); e=d[y]-ym-b*xc
    g=(xc*e).groupby(d.key).sum(); return (b,np.sqrt((g**2).sum())/(xc**2).sum(),len(d))
def clus_mean(d,y):
    d=d.dropna(subset=[y]); n=len(d)
    if n<20: return (np.nan,np.nan,n)
    m=d[y].mean(); g=(d[y]-m).groupby(d.key).sum(); return (m,np.sqrt((g**2).sum())/n,n)
print('=== A. CLOSING CURVE: slope of mid change (Up token) on signed gap, periodic fv samples only (no quote-triggered bias)')
print('set                      | 0.5s    1s      2s      5s      10s     30s     60s    | outcome-mid')
sets={'v2 all [100,200)':F[(F.unit=='v2')&(F.rel>=100)&(F.rel<200)],
      'v2 calm':F[(F.unit=='v2')&(F.rel>=100)&(F.rel<200)&(F.reg=='calm')],
      'v2 hot':F[(F.unit=='v2')&(F.rel>=100)&(F.rel<200)&(F.reg=='hot')],
      'v7 [30,200) hot (3-4 Dec)':F[(F.unit=='v7')&(F.rel>=30)&(F.rel<200)],
      'v7+v7e+v7f+v2h+v3h dense':F[F.unit.isin(['v7','v7e','v7f','v2h','v3h'])&(F.rel>=30)&(F.rel<200)&(F.t>1796385600)]}
for nm,g in sets.items():
    o=[]
    for y in ['dU0.5','dU1','dU2','dU5','dU10','dU30','dU60','ocU']:
        b,se,n=clus_slope(g,'gapU',y); o.append(f'{b:5.2f}({se:4.2f})' if n>=60 else '   n/a      ')
    print(f'{nm:25s}| '+' '.join(o)+f' | n {len(g)}')
print('\n=== B. BUCKET table, v2 plain (2,301 windows, 26 Nov-4 Dec, rel 100-200): underpriced token, by |gap| (cents)')
print('bucket   n samples/win | mean gap  half-sp  fee | d2    d10   d30  (mid gain of token, c) | outcome-mid (se) | net EV hold-to-settle = oc - hs - fee')
g0=F[(F.unit=='v2')&(F.rel>=100)&(F.rel<200)]
for lo,hi in [(0,2),(2,4),(4,6),(6,8),(8,12),(12,20),(20,99)]:
    g=g0[(g0.gap>=lo)&(g0.gap<hi)]
    if len(g)<30: continue
    oc=clus_mean(g,'oc'); 
    g=g.assign(net=g.oc-g.hsf-g.fee); nt=clus_mean(g,'net')
    print(f'[{lo:2d},{hi:2d}) {len(g):6d}/{g.key.nunique():4d} | {g.gap.mean():5.1f}  {g.hsf.mean():5.2f}  {g.fee.mean():4.2f} | {g.d2.mean():5.2f} {g.d10.mean():5.2f} {g.d30.mean():5.2f} | {oc[0]:6.2f} ({oc[1]:4.2f}) | {nt[0]:6.2f} ({nt[1]:4.2f})')
print('\n=== C. ONE ENTRY PER WINDOW: first sample with |gap|>=x in rel [100,200), spread<=2c, buy the underpriced token at the ask, hold to settlement; net of half-spread + fee; delay-loss scenarios use the measured 2-s closing')
def entries(df,x,maxsp=2.0):
    d=df[(df.gap>=x)&(df.hsf<=maxsp/2)].sort_values(['unit','key','t']); return d.groupby(['unit','key']).head(1)
def show(lbl,e):
    if len(e)<15: print(f'  {lbl:34s} n {len(e):4d}'); return
    net=e.oc-e.hsf-e.fee; n=len(e); m=net.mean(); se=net.std()/np.sqrt(n)
    d2=e.d2.dropna().mean(); d1=e['d1'].dropna().mean()
    print(f'  {lbl:34s} n {n:4d} | gap {e.gap.mean():5.1f} oc {e.oc.mean():6.2f} hs {e.hsf.mean():4.2f} fee {e.fee.mean():4.2f} | NET {m:6.2f} (se {se:4.2f}, t {m/se:5.2f}) | d2 {d2:5.2f} d30 {e.d30.dropna().mean():5.2f} | net if 0.3 s costs 1/4 of d2: {m-0.25*d2:6.2f}  | winrate {100*e.win.mean():4.1f}% ask {e.ask.mean():.2f}')
for x in (3,4,5,6,8,10,12):
    show(f'v2 all x={x}',entries(g0,x))
print(' by regime (hot = sigma at window start >= 1.3 bp/sqrt s):')
for x in (4,6,8,10):
    for reg in ('calm','hot'):
        show(f'v2 {reg} x={x}',entries(g0[g0.reg==reg],x))
print(' by day (v2 all, x=6 and x=8):')
g0=g0.assign(day=pd.to_datetime(g0.t,unit='s').dt.strftime('%m-%d'))
for x in (6,8):
    for day,gg in g0.groupby('day'): show(f'v2 {day} x={x}',entries(gg,x))
print(' honest-era dense windows 3-4 Dec, v7 [30,200) (hot):')
gv=F[(F.unit=='v7')&(F.rel>=30)&(F.rel<200)]
for x in (4,6,8,10): show(f'v7 x={x}',entries(gv,x))
print(' live-era calm (maker-live fv, rel 100-200):')
gl=F[(F.unit=='live')&(F.rel>=100)&(F.rel<200)]
for x in (4,6,8): show(f'live x={x}',entries(gl,x))
print('\n=== D. PERSISTENCE: samples with gap>=4 (v2 [100,200)): previous sample 3-8 s earlier had the same-token gap >= 3 (persistent) or < 3 (fresh)')
d=g0[(g0.gap>=4)&(g0.prev_dt>=3)&(g0.prev_dt<=8)]
for nm,gg in (('persistent (prev gap>=3)',d[d.prev_gap_tok>=3]),('fresh (prev gap<3)',d[d.prev_gap_tok<3])):
    oc=clus_mean(gg,'oc'); d30=clus_mean(gg,'d30'); d2=clus_mean(gg,'d2')
    print(f'  {nm:26s} n {len(gg):5d}/{gg.key.nunique():4d} gap {gg.gap.mean():5.1f} | d2 {d2[0]:5.2f} ({d2[1]:4.2f}) d30 {d30[0]:5.2f} ({d30[1]:4.2f}) | outcome-mid {oc[0]:6.2f} ({oc[1]:4.2f})')
