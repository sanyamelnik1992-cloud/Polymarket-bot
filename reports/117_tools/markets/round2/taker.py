"""Round 2 MARKETS: the TAKER side of the gap signal, from ALL fv samples. gap = fair - mid of the Up token (c); the underpriced token is U if gap>0 else D.
Costs: half-spread from the book snapshots (bb/ba of mm_quote), taker fee 0.05*p*(1-p) per share (pmbot/fees.py, BTC 5m rate 0.05 since 20 Nov), delay sensitivity 0..0.5 c."""
import pickle, json, bisect, collections, sys
import numpy as np, pandas as pd
D='/private/tmp/claude-501/s/439239089489/scratchpad/d5'
OUT=json.load(open(f'{D}/outcomes.json'))
R=pickle.load(open('r2.pkl','rb')); FV=R['FV'].copy(); Q=R['Q']; SIG=R['sig']
FEE=0.05
def fee(p): return FEE*p*(1-p)
# ---- merged Up-mid series per window (fv of all units + mm_quote book snapshots)
ms=collections.defaultdict(list)
for k,t,m in zip(FV.key,FV.t,FV.mid): ms[k].append((t,m))
snap=collections.defaultdict(list)       # (key, side) -> (t, bb, ba)
for r in Q.itertuples(index=False):
    m=(r.bb+r.ba)/2; ms[r.key].append((r.t, m if r.side=='U' else 1-m)); snap[(r.key,r.side)].append((r.t,r.bb,r.ba))
MS={}
for k,v in ms.items():
    v.sort(); MS[k]=(np.array([x[0] for x in v]),np.array([x[1] for x in v]))
SN={}
for k,v in snap.items():
    v.sort(); SN[k]=(np.array([x[0] for x in v]),np.array([x[1] for x in v]),np.array([x[2] for x in v]))
def near(ts,t,tol):
    i=bisect.bisect_left(ts,t); best=None
    for j in (i-1,i):
        if 0<=j<len(ts) and abs(ts[j]-t)<=tol and (best is None or abs(ts[j]-t)<abs(ts[best]-t)): best=j
    return best
def fwd(key,t,h,tol):
    a=MS.get(key)
    if a is None: return np.nan
    j=near(a[0],t+h,tol); return np.nan if j is None else a[1][j]
# consistency check of U-side vs D-side book mids (are the two books mirrors?)
d=[]; 
for (k,s),(ts,bb,ba) in list(SN.items())[:4000]:
    if s!='D' or (k,'U') not in SN: continue
    tu,bu,au=SN[(k,'U')]
    for i in range(0,len(ts),5):
        j=near(tu,ts[i],1.0)
        if j is not None: d.append(((bu[j]+au[j])/2)-(1-(bb[i]+ba[i])/2))
print('U-book mid minus (1 - D-book mid): mean %.3f c, sd %.2f c, n %d'%(100*np.mean(d),100*np.std(d),len(d)))
# ---- regime at window start
def sig_at(u,start):
    for uu in (u,'v2','v7','live'):
        s=SIG.get(uu) or []
        if not s: continue
        ts=[x[0] for x in s]; i=bisect.bisect_right(ts,start)-1
        if i>=0 and start-ts[i]<900: return s[i][1]
    return np.nan
wstart=FV[['unit','key','start']].drop_duplicates()
sg={(r.unit,r.key):sig_at(r.unit,r.start) for r in wstart.itertuples(index=False)}
FV['sig']=[sg[(u,k)] for u,k in zip(FV.unit,FV.key)]
FV['reg']=np.where(FV.sig>=1.3,'hot',np.where(FV.sig<1.3,'calm','na'))
# ---- features per sample
FV=FV.sort_values(['unit','key','t']).reset_index(drop=True)
FV['gapU']=100*(FV.p-FV.mid)
FV['tok']=np.where(FV.gapU>=0,'U','D'); FV['gap']=FV.gapU.abs()
FV['m']=np.where(FV.tok=='U',FV.mid,1-FV.mid); FV['ptok']=np.where(FV.tok=='U',FV.p,1-FV.p)
up=FV.key.map(OUT)
FV['win']=np.where(FV.tok=='U',up,1-up)
FV['winU']=up
for h,tol in ((2,1.0),(5,2.0),(10,3.0),(30,4.0),(60,6.0)):
    f=np.array([fwd(k,t,h,tol) for k,t in zip(FV.key,FV.t)])
    FV[f'dU{h}']=100*(f-FV.mid)
    FV[f'd{h}']=np.where(FV.tok=='U',FV[f'dU{h}'],-FV[f'dU{h}'])
# half-spread of the chosen token (book snapshot within 2.5 s of the sample)
hs=np.full(len(FV),np.nan)
for i,(k,t,tk) in enumerate(zip(FV.key,FV.t,FV.tok)):
    a=SN.get((k,tk))
    if a is None: continue
    j=near(a[0],t,2.5)
    if j is not None: hs[i]=100*(a[2][j]-a[1][j])/2
FV['hs']=hs
print('samples',len(FV),' with book snapshot within 2.5 s: %.1f%%'%(100*np.mean(~np.isnan(hs))),' median half-spread %.2f c'%np.nanmedian(hs),' mean %.2f'%np.nanmean(hs))
FV['hsf']=FV.hs.fillna(0.5)
FV['ask']=FV.m+FV.hsf/100
FV['fee']=100*fee(FV.ask)
# previous sample of the same unit/window (persistence): gap of the same token ~5 s before
FV['prev_gapU']=FV.groupby(['unit','key']).gapU.shift(1); FV['prev_dt']=FV.t-FV.groupby(['unit','key']).t.shift(1)
FV['prev_gap_tok']=np.where(FV.tok=='U',FV.prev_gapU,-FV.prev_gapU)
FV.to_pickle('fv_feat.pkl')
def clus_slope(df,x,y):
    d=df.dropna(subset=[x,y]); 
    if len(d)<50 or d[x].std()==0: return (np.nan,np.nan,len(d),0)
    xm=d[x].mean(); ym=d[y].mean(); xc=d[x]-xm; b=(xc*(d[y]-ym)).sum()/(xc**2).sum(); e=d[y]-ym-b*xc
    g=(xc*e).groupby(d.key).sum(); se=np.sqrt((g**2).sum())/(xc**2).sum()
    return (b,se,len(d),d.key.nunique())
# ---- 1. unconditional relation, signed Up-token variables, rel 100-200
FV['ocU']=100*(FV.winU-FV.mid)
print('\n=== 1. UNCONDITIONAL relation (all samples, signed gap of the Up token, window-clustered): slope of y on gap (y in cents per cent of gap)')
print('unit regime  zone       |  d2  d5  d10  d30  d60 (mid change)  |  outcome-mid  | n samples / windows')
for u in ['v2','v7','v2h','live']:
    for reg in ['all','calm','hot']:
        for lo,hi in [(100,200)]+([(30,100)] if u in('v7','v2h') else []):
            g=FV[(FV.unit==u)&(FV.rel>=lo)&(FV.rel<hi)]
            if reg!='all': g=g[g.reg==reg]
            if len(g)<300: continue
            out=[]
            for y in ['dU2','dU5','dU10','dU30','dU60','ocU']:
                b,se,n,w=clus_slope(g,'gapU',y); out.append(f'{b:5.2f}({se:4.2f})')
            print(f'{u:5s} {reg:5s} [{lo:3d},{hi:3d}) | '+' '.join(out)+f' | n {len(g)} / {g.key.nunique()}')
pickle.dump(None,open('done1.flag','wb'))
