"""Round 2 MARKETS part 5: WHY the maker side differs. Moderator's G1 gate (quote-time gap >= 4 c on the underpriced token) split by gap AGE at quote time
(fresh onset: the previous fv sample 3-9 s earlier had gap < 3 c; persistent: >= 3 c). Mid-markout 30 s from the periodic fv series, outcome, value30."""
import sys, bisect, pickle, collections
sys.path.insert(0,'../tools')
import numpy as np, pandas as pd
import journals as J
F2=pd.read_pickle('fv_feat2.pkl'); R=pickle.load(open('r2.pkl','rb')); FV0=R['FV']
ser={}
for (u,k),g in F2.groupby(['unit','key']): ser[(u,k)]=(g.t.values,g.gapU.values,g.reg.iloc[0])
ms=collections.defaultdict(list)
for k,t,m in zip(FV0.key,FV0.t,FV0.mid): ms[k].append((t,m))
MS={k:(np.array([x[0] for x in sorted(v)]),np.array([x[1] for x in sorted(v)])) for k,v in ms.items()}
def mid_at(k,t,tol=4.0):
    a=MS.get(k)
    if a is None: return np.nan
    i=bisect.bisect_left(a[0],t); b=None
    for j in (i-1,i):
        if 0<=j<len(a[0]) and abs(a[0][j]-t)<=tol and (b is None or abs(a[0][j]-t)<abs(a[0][b]-t)): b=j
    return np.nan if b is None else a[1][b]
rows=[]
for name in ['maker-v7','maker-v7e','maker-v7f','maker-v2h','maker-v3h','maker-v2']:
    Q,F,S=J.build(name); u=name.replace('maker-','')
    F=F[F.get('linked',True)==True].copy() if 'linked' in F else F
    print(name,'fills',len(F),flush=True)
    for r in F.itertuples():
        if r.bb is None or r.ba is None or np.isnan(r.bb) or np.isnan(r.ba) or r.t_q is None: continue
        qgap=100*(r.p_q-(r.bb+r.ba)/2)
        s=ser.get((u,r.key)); now=prev=np.nan; reg='na'
        if s is not None:
            ts,gu,reg=s; i=bisect.bisect_right(ts,r.t_q+0.2)-1
            sign=1 if r.side=='U' else -1
            if i>=0 and r.t_q-ts[i]<=6:
                now=sign*gu[i]
                if i>=1 and 2.5<=ts[i]-ts[i-1]<=9: prev=sign*gu[i-1]
        m=mid_at(r.key,r.rt+30); m30=np.nan
        if not np.isnan(m): m30=100*((m if r.side=='U' else 1-m)-r.price)
        rows.append((u,r.key,r.side,r.size,qgap,now,prev,m30,100*r.out if r.out==r.out else np.nan,100*r.v30 if r.v30==r.v30 else np.nan,reg,100*((r.bb+r.ba)/2-r.price)))
A=pd.DataFrame(rows,columns=['unit','key','side','size','qgap','gnow','gprev','m30','out','v30','reg','cush'])
A.to_pickle('maker_age.pkl')
def st(d,c):
    d=d.dropna(subset=[c]); s=d['size'].sum()
    if s<1: return (np.nan,np.nan)
    m=(d[c]*d['size']).sum()/s; g=d.assign(a=d[c]*d['size']).groupby('key').agg(a=('a','sum'),s=('size','sum')); return (m,np.sqrt(((g['a']-m*g['s'])**2).sum())/s)
def row(lbl,d):
    if d['size'].sum()<25: print(f'  {lbl:34s} sh {d["size"].sum():5.0f}'); return
    a=st(d,'m30'); b=st(d,'out'); c=st(d,'v30'); print(f'  {lbl:34s} fills {len(d):4d} win {d.key.nunique():4d} sh {d["size"].sum():6.0f} | mid-markout30 {a[0]:6.2f} ({a[1]:4.2f}) | outcome {b[0]:6.2f} ({b[1]:5.2f}) | value30 {c[0]:6.2f} ({c[1]:4.2f})')
HON=A[A.unit.isin(['v7','v7e','v7f','v2h','v3h'])]
for nm,d in (('HONEST (v2h+v3h+v7+v7e+v7f; hot)',HON),('PLAIN v2 calm',A[(A.unit=='v2')&(A.reg=='calm')]),('PLAIN v2 hot',A[(A.unit=='v2')&(A.reg=='hot')])):
    print('\n###',nm,' total shares',round(d['size'].sum()))
    k=d[d.qgap>=4]; rm=d[d.qgap<4]
    row('G1 kept (qgap>=4), all',k); row('   fresh onset (prev gap<3)',k[k.gprev<3]); row('   persistent (prev gap>=3)',k[k.gprev>=3]); row('   age unknown',k[k.gprev.isna()])
    row('G1 removed (qgap<4), all',rm)
    row('removed but fresh-onset against us? (gnow<=-4: token overpriced)',d[d.gnow<=-4])

print('\n### CUSHION split: G1-kept fills (qgap>=4) by how far below the book mid the bid stood at placement (c)')
for nm,d in (('HONEST',HON),('PLAIN v2 calm',A[(A.unit=='v2')&(A.reg=='calm')]),('PLAIN v2 hot',A[(A.unit=='v2')&(A.reg=='hot')])):
    k=d[d.qgap>=4]; print(nm)
    for lo,hi in [(-9,2),(2,4),(4,6),(6,9),(9,99)]: row(f'  cushion [{lo},{hi}) c',k[(k.cush>=lo)&(k.cush<hi)])
    r=d[d.qgap<4]
    for lo,hi in [(-9,2),(2,4),(4,6),(6,99)]: row(f'  REMOVED cushion [{lo},{hi}) c',r[(r.cush>=lo)&(r.cush<hi)])
