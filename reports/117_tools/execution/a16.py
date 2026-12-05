from lib import *
import pickle, math
exec(open('a9.py').read().split('# ---------- hazard of fills')[0].split("rng=np.random.default_rng(11)")[1].replace("F=pickle.load","F=pickle.load") if False else '')
F=pickle.load(open('fills2.pkl','rb'))
P=pd.concat([F[u].assign(unit=u) for u in ['maker-v7','maker-v7e','maker-v7f']]); P=P[(P.t>=T_COMMON)&P.has_out&P.depth.notna()].copy(); P['dc']=100*P.depth; P['sz']=P['size']
def wls(df,ycol,xcols,cl='key'):
    d=df[np.isfinite(df[ycol])]; X=np.column_stack([np.ones(len(d))]+[d[c].values for c in xcols]); y=d[ycol].values; w=d.sz.values
    beta=np.linalg.solve(X.T@(w[:,None]*X),X.T@(w*y)); res=y-X@beta; g=pd.DataFrame(X*(w*res)[:,None]).groupby(d[cl].values).sum().values
    bread=np.linalg.inv(X.T@(w[:,None]*X)); V=bread@(g.T@g)@bread; return beta,np.sqrt(np.diag(V))
P['half']=(P.key.map(lambda k:(wstart(k)//300)%2)).astype(int)
print('holdout by alternating windows (even/odd 5-min index): slope of per-share value vs quote depth, c per +1 c depth')
for h in (0,1):
    d=P[P.half==h]
    for y in ('v30','v30m','pnl_sh'):
        b,se=wls(d,y,['dc']); print(f'  half {h} n_sh {d.sz.sum():5.0f} {y:7s}: slope {100*b[1]:6.2f} (se {100*se[1]:.2f})  intercept {100*b[0]:6.2f}')
# stale share and value per share by half and unit
for h in (0,1):
    d=P[P.half==h]
    print(f'  half {h}:',{u:(round(float((d[d.unit==u].sz*(d[d.unit==u].edge<0)).sum()/d[d.unit==u].sz.sum()),3),round(100*float(wmean(d[d.unit==u].v30.values,d[d.unit==u].sz.values)),2),round(float(d[d.unit==u].sz.sum()))) for u in ['maker-v7','maker-v7e','maker-v7f']},'(stale share, value30 c, shares)')
# the live (calm) maker for comparison: value by depth class was shown; here the quote-depth classes of v7 family by edge sign at known time
