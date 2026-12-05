import json, glob, bisect, collections, numpy as np, pandas as pd
D='/private/tmp/claude-501/s/439239089489/scratchpad/d5/j'
W='/private/tmp/claude-501/s/439239089489/scratchpad/debate/markets/work'
F=pd.read_pickle(f'{W}/fills.pkl')
LAD=['maker-v7','maker-v7e','maker-v7f']
fv={}
for u in LAD+['maker-v2h','maker-v3h']:
    d=collections.defaultdict(list)
    for fn in glob.glob(f'{D}/{u}/*/events.jsonl'):
        for line in open(fn):
            if '"fv"' in line:
                r=json.loads(line)
                if r.get('type')=='fv': d[r['key']].append((r['t'],r['mid'],r['p']))
    for k in d: d[k].sort()
    fv[u]=d
def mid_at(u,key,t,side,maxgap=5.0):
    L=fv[u].get(key)
    if not L: return np.nan
    ts=[x[0] for x in L]; i=bisect.bisect_left(ts,t)
    cands=[j for j in (i-1,i) if 0<=j<len(L) and abs(L[j][0]-t)<=maxgap]
    if not cands: return np.nan
    j=min(cands,key=lambda j:abs(L[j][0]-t)); m=L[j][1]
    return m if side=='U' else 1-m
F=F[F.unit.isin(LAD+['maker-v2h','maker-v3h'])].copy()
F['mid0']=[mid_at(r.unit,r.key,r.rt,r.side) for r in F.itertuples()]
F['mid30']=[mid_at(r.unit,r.key,r.rt+30,r.side) for r in F.itertuples()]
F['m30']=F['mid30']-F['price']; F['m0']=F['mid0']-F['price']
F.to_pickle(f'{W}/fills_mid.pkl')
def stat(d,val):
    d=d.dropna(subset=[val])
    if len(d)==0: return (0,0,np.nan,np.nan)
    s=d['size'].sum(); m=(d[val]*d['size']).sum()/s
    g=d.assign(a=d[val]*d['size']).groupby('key').agg(a=('a','sum'),s=('size','sum'))
    se=np.sqrt(((g['a']-m*g['s'])**2).sum())/s
    return (g.shape[0],s,100*m,100*se)
def row(lbl,d):
    d=d.dropna(subset=['m30','v30'])
    n,s,m,se=stat(d,'m30'); n2,s2,v,sev=stat(d,'v30'); n3,s3,o,seo=stat(d,'out'); _,_,m0,_=stat(d,'m0')
    print(f'   {lbl:24s} win {n:4d} sh {s:6.0f} | mid-at-fill minus price {m0:5.2f} | MID markout30 {m:6.2f} ({se:4.2f}) | fair markout30 (v30) {v:6.2f} ({sev:4.2f}) | outcome {o:6.2f} ({seo:5.2f})')
L=F[F.unit.isin(LAD)].copy(); L['gap']=L['p_q']-(L['bb']+L['ba'])/2
print('coverage: fills with mid30', L.m30.notna().sum(), 'of', len(L))
print('pooled ladders (clustered by window; fills with a mid sample 30 s later):')
row('ALL',L)
for lo,hi in [(0,0.02),(0.02,0.05),(0.05,0.08),(0.08,0.12),(0.12,1)]: row(f'below best bid [{lo*100:.0f},{hi*100:.0f})',L[(L.bbd>=lo)&(L.bbd<hi)])
row('deep >=5c',L[L.bbd>=0.05]); row('shallow <5c',L[L.bbd<0.05])
for r in (0,1,2): row(f'rung {r}',L[L.rung==r])
row('gap>+2c',L[L.gap>0.02]); row('gap in [-2,2]',L[(L.gap<=0.02)&(L.gap>=-0.02)]); row('gap<-2c',L[L.gap<-0.02])
row('gap>+5c',L[L.gap>0.05])
row('edge<0 (stale)',L[L.edge<0]); row('edge 0-2c',L[(L.edge>=0)&(L.edge<0.02)]); row('edge>=2c',L[L.edge>=0.02])
row('late (cancel decided)',L[L.late]); row('not late',L[~L.late])
for u in ['maker-v2h','maker-v3h']:
    print(u); row('ALL',F[F.unit==u])
