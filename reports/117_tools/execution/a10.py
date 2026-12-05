import sys, glob, os
from tk import *
from lib import wmean, cluster_stat, T_COMMON, build_fills
from scipy.stats import norm
pd.set_option('display.width',250)
F=pickle.load(open('fills2.pkl','rb')); E=pickle.load(open('episodes.pkl','rb'))
# ---------------- paired window dose-response on the common period (no ticks) ----------------
W={}
for u in ['maker-v7','maker-v7e','maker-v7f']:
    f=F[u]; f=f[(f.t>=T_COMMON)&f.has_out]
    W[u]=f.groupby('key').apply(lambda d: pd.Series(dict(sh=d['size'].sum(),v30=(d.v30*d['size']).sum(),v30m=(d.v30m.fillna(d.v30*0+np.nan)*d['size']).sum(),pnl=(d.pnl_sh*d['size']).sum(),stale=(d['size']*(d.edge<0)).sum())),include_groups=False)
allk=sorted(set().union(*[set(W[u].index) for u in W])); Wd={u:W[u].reindex(allk).fillna(0.0) for u in W}
print('windows in the common period with settle & any fill in some unit:',len(allk))
for a,b in (('maker-v7e','maker-v7'),('maker-v7f','maker-v7'),('maker-v7f','maker-v7e')):
    for col,nm in (('v30','value30 $/window'),('pnl','outcome $/window'),('sh','shares/window'),('stale','stale shares/window')):
        d=(Wd[a][col]-Wd[b][col]).values; print(f'  {a} - {b}: {nm:20s} mean {d.mean():7.3f}  se {d.std(ddof=1)/math.sqrt(len(d)):.3f}  t {d.mean()/(d.std(ddof=1)/math.sqrt(len(d))):5.2f}')
tot={u:(Wd[u].v30.sum(),Wd[u].pnl.sum(),Wd[u].sh.sum(),Wd[u].stale.sum()) for u in Wd}; print('totals (value30 $, outcome $, shares, stale shares):',{u:tuple(round(x,1) for x in v) for u,v in tot.items()},'stale share:',{u:round(v[3]/v[2],3) for u,v in tot.items()})
# cluster bootstrap of the stale share by unit
rng=np.random.default_rng(5)
for u in Wd:
    d=Wd[u]; d=d[d.sh>0]; idx=np.arange(len(d)); bs=[]
    for _ in range(1000):
        i=rng.choice(idx,len(idx)); bs.append(d.stale.values[i].sum()/d.sh.values[i].sum())
    print(f'  stale share {u}: {d.stale.sum()/d.sh.sum():.3f}  95% CI {np.quantile(bs,.025):.3f}..{np.quantile(bs,.975):.3f}  (windows {len(d)})')
# ---------------- tick coverage ----------------
cov=[]
if os.path.exists('ticks/d3.npz'): cov.append((1796256000.0,1796342400.0))
for f in sorted(glob.glob('ticks/h4_*.npz')):
    h=int(f.split('_')[-1][:2]); cov.append((1796342400.0+h*3600,1796342400.0+(h+1)*3600))
def covered(a,b): return any(lo<=a and b<=hi for lo,hi in cov)
tt,pp,qq,mm=load_ticks(); print('tick files',len(cov),'ticks',len(tt))
XS=(0.5,0.7,0.85,1.0,1.25); X0={'maker-v7':0.5,'maker-v7e':0.7,'maker-v7f':0.85}
def trig_times(tgrid,k,w,sgt,sgv,side,b,dep,delay=0.15):
    S=S_at(tt,pp,tgrid-delay); i=np.clip(np.searchsorted(sgt,tgrid,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4; tau=np.maximum(w+238-tgrid,0.0)
    z=np.log(S/k)/(sig*np.sqrt(tau+19.5)); pu=norm.cdf(z); ps=pu if side=='U' else 1-pu
    S1=S_at(tt,pp,tgrid-delay-1.0); mv=1e4*np.log(S/S1)*(1 if side=='U' else -1)
    dp=np.exp(-0.5*z**2)/np.sqrt(2*np.pi)/np.sqrt(tau+19.5)/(sig*1e4); eff=ps-dp*np.maximum(0.0,-mv)
    return eff-b, ps
OUT={}
def calibK(u,K,sgt,sgv):
    fv=EV[u]['fv']; fv=fv[fv.p.between(0.05,0.95)]; out={}; nbad=0; n=0
    for key,g in fv.groupby('key'):
        w=wstart(key); ts=g.t.values
        if not covered(ts.min()-2,ts.max()+2): continue
        S=S_at(tt,pp,ts-0.15); i=np.clip(np.searchsorted(sgt,ts,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4; tau=np.maximum(w+238-ts,1.0)
        z=norm.ppf(g.p.values); ok=np.abs(z)>0.15
        if ok.sum()<6: continue
        ki=S[ok]/np.exp(z[ok]*sig[ok]*np.sqrt(tau[ok]+19.5)); kw=float(np.median(ki)); out[key]=kw
        k0=K.get(key,{}).get('bn_strike'); n+=1
        if k0 and abs(math.log(kw/k0))*1e4>0.5: nbad+=1
    print(u,'windows with calibrated K',n,'| logged bn_strike differs from the K implied by the fv points by >0.5 bp in',nbad,'windows')
    return out
for u in ['maker-v7','maker-v7e','maker-v7f']:
    K=strikes(u); sg=EV[u]['sigma']; sgt=sg.t.values; sgv=sg.sg.values
    Kw=calibK(u,K,sgt,sgv)
    # reaction-time sample: near-cancel episodes under the unit's own x
    ep=E[u]; ep=ep[(ep.why=='near')]; ep=ep[[covered(r.tq-1,r.end+1) for r in ep.itertuples()]]
    if len(ep)>500: ep=ep.sample(500,random_state=3)
    R=[]
    for r in ep.itertuples():
        k=Kw.get(r.key)
        if not k: continue
        g=np.arange(r.tq,r.end+1e-6,0.05); c,_=trig_times(g,k,wstart(r.key),sgt,sgv,r.side,r.price,r.depth)
        m=(c<X0[u]*r.depth)
        if m.any(): R.append(r.end-g[np.argmax(m)])
    R=np.sort(np.array(R)); 
    if len(R)<30: print(u,'too few reaction samples',len(R)); continue
    G=lambda x: np.searchsorted(R,x,side='right')/len(R)
    fl=F[u]; fl=fl[(fl.t>=T_COMMON)|(u=='maker-v7')]; fl=fl[fl.has_out&fl.depth.notna()]
    fl=fl[[covered(r.ts_s-16,r.ts_s+4) for r in fl.itertuples()]]
    rows=[]
    for r in fl.itertuples():
        k=Kw.get(r.key)
        if not k: continue
        g=r.ts_s+np.arange(-15.0,0.0001,0.02); ci=len(g)-1
        row=dict(size=r.size,v30=r.v30,v30m=r.v30m,edge_known=r.edge,by_cancel=r.by_cancel,depth=r.depth)
        c,ps=trig_times(g,k,wstart(r.key),sgt,sgv,r.side,r.price,r.depth); row['edge_match']=ps[ci]-r.price
        for x in XS:
            inside=c<x*r.depth; j=ci
            if inside[ci]:
                while j>0 and inside[j-1]: j-=1
                row[f'L{x}']=r.ts_s-g[j]
            else: row[f'L{x}']=0.0
        rows.append(row)
    D=pd.DataFrame(rows); OUT[u]=(D,R)
    w=D['size'].values; x0=X0[u]
    print(f'--- {u}: fills in tick coverage {len(D)} ({w.sum():.0f} sh) | reaction samples {len(R)}: ack - trigger(x={x0}) q10/25/50/75/90 = {np.round(np.quantile(R,[.1,.25,.5,.75,.9]),2)}')
    print(f'   edge at match {100*wmean(D.edge_match.values,w):.2f} c vs known {100*wmean(D.edge_known.values,w):.2f} c | stale share at match {(w*(D.edge_match<0)).sum()/w.sum():.2f} vs known {(w*(D.edge_known<0)).sum()/w.sum():.2f} | trigger(x0) fired before match in {100*(D[f"L{x0}"]>0).mean():.0f}% of fills, median lead {D.loc[D[f"L{x0}"]>0,f"L{x0}"].median():.2f}s')
    L0=D[f'L{x0}'].values
    for x1 in XS:
        if x1<=x0: continue
        L1=D[f'L{x1}'].values; pa=np.clip((G(L1)-G(L0))/np.maximum(1e-9,1-G(L0)),0,1)
        sh_av=(w*pa).sum()/w.sum()
        print(f'   x {x0}->{x1}: extra avoided shares {100*sh_av:5.1f}% | value30(fair) of avoided {100*wmean(D.v30.values,w*pa):6.2f} c vs kept {100*wmean(D.v30.values,w*(1-pa)):6.2f} c | mid-marked avoided {100*wmean(D.v30m.fillna(D.v30).values,w*pa):6.2f} c | edge_match of avoided {100*wmean(D.edge_match.values,w*pa):5.2f} c | avoided stale(edge_match<0) share of avoided {((w*pa)*(D.edge_match<0)).sum()/max(1e-9,(w*pa).sum()):.2f}')
pickle.dump({u:(OUT[u][0],OUT[u][1]) for u in OUT},open('a10_out.pkl','wb'))
