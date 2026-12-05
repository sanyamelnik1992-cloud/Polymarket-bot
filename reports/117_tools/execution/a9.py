from lib import *
import pickle, math
pd.set_option('display.width',250)
F=pickle.load(open('fills2.pkl','rb')); E=pickle.load(open('episodes.pkl','rb'))
rng=np.random.default_rng(11)
# ---------- pooled fills of the 3 units (common period), regress per-share value on quote depth (c) ----------
P=pd.concat([F[u].assign(unit=u) for u in ['maker-v7','maker-v7e','maker-v7f']]); P=P[(P.t>=T_COMMON)&P.has_out&P.depth.notna()].copy()
P['dc']=100*P.depth; P['sz']=P['size']
def wls(df,ycol,xcols,cl='key'):
    d=df[np.isfinite(df[ycol])&np.all(np.isfinite(df[xcols].values),axis=1)]
    X=np.column_stack([np.ones(len(d))]+[d[c].values for c in xcols]); y=d[ycol].values; w=d.sz.values
    W=w[:,None]; beta=np.linalg.solve(X.T@(W*X),X.T@(w*y)); res=y-X@beta
    g=pd.DataFrame(X*(w*res)[:,None]).groupby(d[cl].values).sum().values
    bread=np.linalg.inv(X.T@(W*X)); V=bread@(g.T@g)@bread
    return beta,np.sqrt(np.diag(V)),len(g)
for ycol in ('v30','v30m','pnl_sh'):
    b,se,ng=wls(P,ycol,['dc']); print(f'value vs quote depth: {ycol:7s} intercept {100*b[0]:6.2f} c (se {100*se[0]:.2f}) slope per +1 c of depth {100*b[1]:6.2f} c (se {100*se[1]:.2f}, t {b[1]/se[1]:.2f}) windows {ng}')
b,se,ng=wls(P,'v30',['dc','edge_known']) if False else (None,None,None)
# ---------- hazard of fills per resting hour vs depth (episodes, common period) ----------
EP=pd.concat([E[u].assign(unit=u) for u in E]); EP=EP[EP.tq>=T_COMMON].copy(); EP['dc']=100*EP.depth
EP['hrs']=EP.dur/3600
# Poisson regression of filled shares/5 on depth with offset log(hours): use statsmodels-free Newton
def pois(y,X,off):
    beta=np.zeros(X.shape[1]); beta[0]=math.log(max(1e-9,y.sum()/np.exp(off).sum()))
    for _ in range(60):
        mu=np.exp(X@beta+off); g=X.T@(y-mu); H=X.T@(X*mu[:,None]); step=np.linalg.solve(H,g); beta+=step
        if np.abs(step).max()<1e-9: break
    return beta,np.linalg.inv(H)
y=(EP.shares_filled/5.0).values; X=np.column_stack([np.ones(len(EP)),EP.dc.values]); off=np.log(np.maximum(EP.hrs.values,1e-9))
beta,cov=pois(y,X,off)
# cluster (window) robust se
mu=np.exp(X@beta+off); sc=X*(y-mu)[:,None]; g=pd.DataFrame(sc).groupby(EP.key.values).sum().values; Vr=cov@(g.T@g)@cov
print('fill hazard (fills of 5 sh per rest-hour) = exp(%.2f %+.3f*depth_c): decay per +1 c = x%.2f (95%% CI x%.2f..x%.2f); at 3 c = %.0f sh/rest-h, 5 c = %.0f, 7 c = %.0f, 9 c = %.0f'%(beta[0],beta[1],math.exp(beta[1]),math.exp(beta[1]-1.96*math.sqrt(Vr[1,1])),math.exp(beta[1]+1.96*math.sqrt(Vr[1,1])),*[5*math.exp(beta[0]+beta[1]*d) for d in (3,5,7,9)]))
# does the pull ratio matter for hazard at equal depth? add unit dummies
X2=np.column_stack([X,(EP.unit=='maker-v7e').values.astype(float),(EP.unit=='maker-v7f').values.astype(float)])
b2,c2=pois(y,X2,off); mu2=np.exp(X2@b2+off); g2=pd.DataFrame(X2*(y-mu2)[:,None]).groupby(EP.key.values).sum().values; V2=c2@(g2.T@g2)@c2
print('same depth, unit effect on fill hazard (ladder_in 0.7 / 0.85 vs 0.5): v7e x%.2f (z=%.1f), v7f x%.2f (z=%.1f); depth decay x%.2f/c'%(math.exp(b2[2]),b2[2]/math.sqrt(V2[2,2]),math.exp(b2[3]),b2[3]/math.sqrt(V2[3,3]),math.exp(b2[1])))
# ---------- EV curve vs depth shift (all rungs shifted by D c from v7 schedule), per window-hour: uses fitted hazard and fitted value line ----------
bv30=wls(P,'v30',['dc'])[0]; bm=wls(P,'v30m',['dc'])[0]
base=EP[EP.unit=='maker-v7']; rest_h=base.hrs.sum()    # rung-resting hours of v7 in the common period
print('v7 rest hours (6 rungs) in the common period: %.1f of %.1f h (rungs x hours %.1f)'%(rest_h,(1796418530-T_COMMON)/3600,6*(1796418530-T_COMMON)/3600/2))
rows=[]
for D in (-2,-1,0,1,2,3,4,6):
    sh=0;ev30=0;evm=0
    for r in base.itertuples():
        d=r.dc+D
        if d<1: continue
        lam=5*math.exp(beta[0]+beta[1]*d)       # shares per rest-hour at depth d
        s=lam*r.hrs; sh+=s; ev30+=s*(bv30[0]+bv30[1]*d); evm+=s*(bm[0]+bm[1]*d)
    rows.append(dict(shift_c=D,shares=round(sh),v30_fair_usd=round(ev30,1),v30_mid_usd=round(evm,1)))
print('model EV for the common period (8.7 h) of v7 rungs moved deeper by D c (rest times as v7):'); print(pd.DataFrame(rows).to_string(index=False))
# bootstrap by window of the slope of EV in D: refit hazard slope and value slope
keys=P.key.unique(); ek=EP.key.unique()
boot=[]
for _ in range(200):
    kb=rng.choice(keys,len(keys)); eb=rng.choice(ek,len(ek))
    Pb=pd.concat([P[P.key==k] for k in kb]) if False else P[P.key.isin(set(kb))]
    EPb=EP[EP.key.isin(set(eb))]
    try:
        yb=(EPb.shares_filled/5).values; Xb=np.column_stack([np.ones(len(EPb)),EPb.dc.values]); bb,_=pois(yb,Xb,np.log(np.maximum(EPb.hrs.values,1e-9)))
        vb=wls(Pb,'v30m',['dc'])[0]
    except Exception: continue
    # EV at D=0 and D=+2 using v7 episodes
    res=[]
    for D in (0,2,4):
        s=0;e=0
        for r in base.itertuples():
            d=r.dc+D; lam=5*math.exp(bb[0]+bb[1]*d); s+=lam*r.hrs; e+=lam*r.hrs*(vb[0]+vb[1]*d)
        res.append(e)
    boot.append(res)
boot=np.array(boot); print('bootstrap (200, by window) mid-marked EV $ over 8.7 h at shift 0 / +2 / +4 c: mean',np.round(boot.mean(0),1),'| P(EV(+2)>EV(0)) = %.2f, P(EV(+4)>EV(0)) = %.2f, P(EV(0)>0) = %.2f'%((boot[:,1]>boot[:,0]).mean(),(boot[:,2]>boot[:,0]).mean(),(boot[:,0]>0).mean()))
# ---------- one-sided vs two-sided windows ----------
rows=[]
for u in ['maker-v7','maker-v7e','maker-v7f','maker-v2h','maker-v3h']:
    f=F[u]; f=f[f.has_out]; 
    if u.startswith('maker-v7'): f=f[f.t>=T_COMMON]
    g=f.groupby('key').apply(lambda d: pd.Series(dict(up=d.loc[d.side=='U','size'].sum(),dn=d.loc[d.side=='D','size'].sum(),pnl=(d.pnl_sh*d['size']).sum(),v30=(d.v30*d['size']).sum(),sh=d['size'].sum())),include_groups=False)
    g['both']=(g.up>0)&(g.dn>0)
    for nm,d in (('both sides',g[g.both]),('one side',g[~g.both])):
        n=len(d); rows.append(dict(unit=u,set=nm,windows=n,shares=round(d.sh.sum()),pnl_per_win_usd=round(d.pnl.sum()/max(1,n),2),pnl_se=round(d.pnl.std()/math.sqrt(max(1,n)),2),v30_per_win_usd=round(d.v30.sum()/max(1,n),2),v30_se=round(d.v30.std()/math.sqrt(max(1,n)),2)))
print(pd.DataFrame(rows).to_string(index=False))
