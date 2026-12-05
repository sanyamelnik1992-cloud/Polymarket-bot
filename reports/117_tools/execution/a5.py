import sys
from tk import *
from lib import wmean
from scipy.stats import norm
F=pickle.load(open('fills2.pkl','rb'))
tt,pp,qq,mm=load_ticks(); lo,hi=tt[0],tt[-1]
# contiguous coverage check: gaps > 5 s inside [lo,hi]
gaps=np.where(np.diff(tt)>5)[0]; print('ticks',len(tt),pd.to_datetime(lo,unit='s'),pd.to_datetime(hi,unit='s'),'gaps>5s:',len(gaps),[ (str(pd.to_datetime(tt[g],unit='s'))[11:19],round(tt[g+1]-tt[g])) for g in gaps[:8]])
CT=((45,100,195,431,755,1299,2314),(59,137,306,595,1003,1754,2733),(90,190,435,807,1276,2007,2808),(103,206,428,977,1530,2147,3302),(152,274,743,1462,1973,2573,4106))
QS=(0.05,0.25,0.5,0.75,0.9,0.97,0.995); EDG=(0.25,0.6,1.2,2.5)
def sampq(vals,u):
    if u<=QS[0]: return vals[0]*(0.5+0.5*u/QS[0])
    for i in range(1,len(QS)):
        if u<=QS[i]:
            w=(u-QS[i-1])/(QS[i]-QS[i-1]); return vals[i-1]+w*(vals[i]-vals[i-1])
    return vals[-1]
rng=np.random.default_rng(7)
def cancel_lat_ms(stress_bp,n=64):
    i=int(np.searchsorted(EDG,abs(stress_bp),side='right'))
    return np.array([sampq(CT[i],u) for u in rng.random(n)])
XS=(0.5,0.7,0.85,1.0,1.25)
def analyse(u,K,sgt,sgv,fl,d_bot=0.15):
    out=[]
    for r in fl.itertuples():
        k=K.get(r.key,{}).get('bn_strike')
        if not k or not (lo+20<r.ts_s<hi-5) or not np.isfinite(r.depth): continue
        w=wstart(r.key); b=r.price; dep=r.depth
        g=r.ts_s+np.arange(-15.0,3.0001,0.02)
        def pside(tq_,delay):
            S=S_at(tt,pp,tq_-delay); i=np.clip(np.searchsorted(sgt,tq_,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4
            tau=np.maximum(w+238-tq_,0.0); z=np.log(S/k)/(sig*np.sqrt(tau+19.5)); pu=norm.cdf(z)
            return (pu if r.side=='U' else 1-pu),z,sig,tau,S
        pb,zb,sig,tau,Sb=pside(g,d_bot); p0,_,_,_,S0=pside(g,0.0)
        # eff with anticipation: lower by dp_bp * adverse 1 s move (bot view)
        S1=S_at(tt,pp,g-d_bot-1.0); mv=1e4*np.log(Sb/S1)*(1 if r.side=='U' else -1)
        dp=np.exp(-0.5*zb**2)/np.sqrt(2*np.pi)/np.sqrt(tau+19.5)/(sig*1e4)
        eff=pb-dp*np.maximum(0.0,-mv)
        ci=int(np.argmin(np.abs(g-r.ts_s)))
        row=dict(unit=u,key=r.key,side=r.side,rung=r.rung,size=r.size,price=b,depth=dep,ts=r.ts_s,edge_known=r.edge,v30=r.v30,v30m=getattr(r,'v30m',np.nan),by_cancel=r.by_cancel,
                 edge_match_true=p0[ci]-b,edge_match_bot=pb[ci]-b,edge_known_rec=pside(np.array([r.t]),d_bot)[0][0]-b,cush_q=r.cush_q,bn2=r.bn2,lag=r.lag_ms,
                 stress=float(abs(1e4*np.log(S_at(tt,pp,r.ts_s-d_bot)/S_at(tt,pp,r.ts_s-d_bot-2.0)))))
        for x in XS:
            thr=x*dep; inside=(eff-b)<thr            # trigger condition true
            # last time the condition became true and stayed true until the match
            j=ci
            while j>0 and inside[j-1]: j-=1
            row[f'lead_{x}']=r.ts_s-g[j] if inside[ci] else -np.inf   # >0: trigger fired this long before the match
        out.append(row)
    return pd.DataFrame(out)
res={}
for u in ['maker-v7','maker-v2h','maker-v3h','maker-v7e','maker-v7f']:
    fl=F[u]; fl=fl[(fl.ts_s>lo+20)&(fl.ts_s<hi-5)]
    if u in ('maker-v2h','maker-v3h'): continue
    if len(fl)==0: continue
    sg=EV[u]['sigma']; res[u]=analyse(u,strikes(u),sg.t.values,sg.sg.values,fl)
    print(u,'fills analysed',len(res[u]))
pickle.dump(res,open('a5_res_%s.pkl'%(sys.argv[1] if len(sys.argv)>1 else 'x'),'wb'))
def rep(u,df):
    w=df['size']
    print(f'--- {u}: n={len(df)} fills, {w.sum():.0f} sh')
    print('   edge known(journal) %.2f | recon known %.2f | edge at MATCH (bot view) %.2f | at match (true S) %.2f c' % tuple(100*wmean(df[c].values,w.values) for c in ('edge_known','edge_known_rec','edge_match_bot','edge_match_true')))
    print('   stale share (edge<0): known %.2f | match(bot) %.2f | match(true) %.2f' % tuple((w*(df[c]<0)).sum()/w.sum() for c in ('edge_known','edge_match_bot','edge_match_true')))
    for x in XS:
        L=df[f'lead_{x}'].values
        # probability our cancel (decision lag U(0,200ms) + exchange answer by stress) beats the match, if the trigger were at fraction x
        pa=[]
        for l,s in zip(L,df.stress.values):
            if not np.isfinite(l) or l<=0: pa.append(0.0); continue
            R=(rng.random(64)*200+cancel_lat_ms(s,64))/1000.0   # decision wait + cancel (effect at ack-15ms ~ latency)
            pa.append(float((R<l).mean()))
        df[f'pavoid_{x}']=pa
        pas=np.array(pa)
        print(f'   x={x:4.2f}: trigger fired before match {100*(np.isfinite(L)&(L>0)).mean():5.1f}% of fills | median lead {np.nanmedian(L[np.isfinite(L)&(L>0)]) if (np.isfinite(L)&(L>0)).any() else np.nan:.2f}s | expected avoidable {100*wmean(pas,w.values):5.1f}% of shares | value30(fair) of avoidable-weighted {100*wmean(df.v30.values,w.values*pas) if (w*pas).sum()>0 else np.nan:6.2f} c, kept {100*wmean(df.v30.values,w.values*(1-pas)):6.2f} c (all {100*wmean(df.v30.values,w.values):.2f})')
for u,df in res.items(): rep(u,df)
