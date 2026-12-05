import pandas as pd, numpy as np, sys
W='/private/tmp/claude-501/s/439239089489/scratchpad/debate/markets/work'
Q=pd.read_pickle(f'{W}/quotes.pkl'); F=pd.read_pickle(f'{W}/fills.pkl')
Q['start']=Q['key'].str.split('-').str[1].astype(float)
Q['endc']=np.where(Q['end'].isna(), Q['start']+300, np.minimum(Q['end'], Q['start']+300)).astype(float)
Q['life']=(Q['endc']-Q['t_q']).clip(lower=0, upper=300)
Q['bbd']=Q['bb']-Q['price']
LAD=['maker-v7','maker-v7e','maker-v7f']
def stat(d, val='v30'):
    d=d.dropna(subset=[val])
    if len(d)==0: return (0,0,np.nan,np.nan)
    s=d['size'].sum(); m=(d[val]*d['size']).sum()/s
    g=d.assign(a=d[val]*d['size']).groupby('key').agg(a=('a','sum'), s=('size','sum'))
    se=np.sqrt(((g['a']-m*g['s'])**2).sum())/s
    return (g.shape[0], s, 100*m, 100*se)
def line(lbl,d):
    n,s,m,se=stat(d,'v30'); n2,s2,m2,se2=stat(d,'out')
    print(f'  {lbl:26s} fills {len(d):4d} win {n:4d} sh {s:6.0f}  v30 {m:6.2f} ({se:4.2f})   outcome {m2:7.2f} ({se2:5.2f})')
print('windows with quotes per unit:', Q.groupby('unit')['key'].nunique().to_dict())
print('first/last quote t per unit:'); 
for u,g in Q.groupby('unit'): print('  ',u, pd.to_datetime(g.t_q.min(),unit='s'), pd.to_datetime(g.t_q.max(),unit='s'))
bins=[-1,0.02,0.05,0.08,0.12,1]; labs=['<2c','2-5c','5-8c','8-12c','12c+']
for u in LAD+['maker-v2h','maker-v3h']:
    q=Q[Q.unit==u].copy(); f=F[(F.unit==u)].copy()
    q['b']=pd.cut(q['bbd'],bins,labels=labs); f['b']=pd.cut(f['bbd'],bins,labels=labs)
    nwin=q['key'].nunique()
    print(f'\n=== {u}: below-best-bid at placement | windows with quotes {nwin}')
    print('  bucket   quotes  rest_hours  fills  shares  shares/rest-hr   fills/window(5sh)')
    for b in labs:
        qq=q[q.b==b]; ff=f[f.b==b]
        hrs=qq['life'].sum()/3600
        print(f'  {b:7s} {len(qq):6d} {hrs:9.2f} {len(ff):5d} {ff["size"].sum():6.0f}  {ff["size"].sum()/max(hrs,1e-9):8.2f}    {ff["size"].sum()/nwin:6.2f}')
    for b in labs:
        line(b, f[f.b==b])
# pooled ladders
f=F[F.unit.isin(LAD)].copy(); f['b']=pd.cut(f['bbd'],bins,labels=labs)
print('\n=== pooled ladders v7+v7e+v7f (clustered by window key, windows repeat across units)')
for b in labs: line(b, f[f.b==b])
line('ALL', f)
print(' deep (>=5c below best bid) vs rest:'); line('>=5c', f[f.bbd>=0.05]); line('<5c', f[f.bbd<0.05])
print(' by rung:')
for r in (0,1,2): line(f'rung {r}', f[f.rung==r])
print(' by depth design:')
f['d3']=pd.cut(f['depth'],[0,0.04,0.06,0.08,0.11,1],labels=['<=3-4c','4-6c','6-8c','8-11c','11c+'])
for b in ['<=3-4c','4-6c','6-8c','8-11c','11c+']: line(b, f[f.d3==b])
print(' by fill late flag (cancel already decided):'); line('late', f[f.late]); line('not late', f[~f.late])
print(' by age at fill:')
for lo,hi in [(0,1),(1,3),(3,10),(10,30),(30,400)]: line(f'age [{lo},{hi})', f[(f.age>=lo)&(f.age<hi)])
print(' by rel at fill (second of window):')
for lo,hi in [(0,60),(60,100),(100,140),(140,180),(180,230),(230,300)]: line(f'rel [{lo},{hi})', f[(f.rel>=lo)&(f.rel<hi)])
# missing mo30 by rel
print(' share of fills without mo30 by rel:'); 
for lo,hi in [(0,100),(100,180),(180,230),(230,300)]:
    g=f[(f.rel>=lo)&(f.rel<hi)]; print('   ',lo,hi,len(g), round(g.mo30.isna().mean(),3))
# rest-hours by rel bucket for fill rate per hour
q=Q[Q.unit.isin(LAD)].copy(); q['rel_end']=q['endc']-q['start']
print(' resting rung-hours by 5m-window segment and fill rate (shares per rung-hour):')
segs=[(0,60),(60,100),(100,140),(140,180),(180,230),(230,300)]
for lo,hi in segs:
    # overlap of [t_q-start, endc-start] with [lo,hi]
    a=np.maximum(q['t_q']-q['start'],lo); b=np.minimum(q['rel_end'],hi); hrs=np.clip(b-a,0,None).sum()/3600
    ff=f[(f.rel>=lo)&(f.rel<hi)]
    print(f'   [{lo:3d},{hi:3d})  rung-hours {hrs:7.2f}  shares {ff["size"].sum():5.0f}  shares/rung-hr {ff["size"].sum()/max(hrs,1e-9):6.2f}')
