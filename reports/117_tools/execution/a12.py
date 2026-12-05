from tk import *
from scipy.stats import norm
F=pickle.load(open('fills2.pkl','rb')); tt,pp,qq,mm=load_ticks(); lo,hi=tt[0],tt[-1]
u='maker-v7'; K=strikes(u); sg=EV[u]['sigma']; sgt=sg.t.values; sgv=sg.sg.values
f=F[u]; f=f[(f.t>lo+20)&(f.t<hi-5)&f.p.between(0.03,0.97)].copy()
rows=[]
for r in f.itertuples():
    if r.key not in K or 'bn_strike' not in K[r.key]: continue
    k=K[r.key]['bn_strike']; i=np.clip(np.searchsorted(sgt,r.t,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4; tau=wstart(r.key)+238-r.t
    pu=r.p if r.side=='U' else 1-r.p
    Sb=k*math.exp(norm.ppf(pu)*sig*math.sqrt(tau+19.5)); S0=S_at(tt,pp,r.t-0.15)
    g=r.t-np.arange(0,3.0,0.05); Sg=S_at(tt,pp,g)
    bn2t=1e4*math.log(S_at(tt,pp,r.t-0.15)/S_at(tt,pp,r.t-2.15))*(1 if r.side=='U' else -1)
    rows.append(dict(t=r.t,rel=r.rel,side=r.side,p=r.p,sig=sig*1e4,tau=tau,dS_bp=1e4*math.log(Sb/S0),Sb_in_range=bool(Sg.min()-0.5<=Sb<=Sg.max()+0.5),bn2=r.bn2,bn2_tick=bn2t,lag=r.lag_ms,by_cancel=r.by_cancel,edge=r.edge))
D=pd.DataFrame(rows); D['err']=D.dS_bp
print('n',len(D),'| implied S_bot vs tick S(t-0.15): dS_bp quantiles 5/25/50/75/95',np.round(np.quantile(D.dS_bp,[.05,.25,.5,.75,.95]),2))
D['big']=D.dS_bp.abs()>0.5
print('share with |dS|>0.5 bp: %.2f; of those: bot price HIGHER than tick price (+): %.2f; implied price inside the last-3s tick range: %.2f'%(D.big.mean(),(D[D.big].dS_bp>0).mean(),D[D.big].Sb_in_range.mean()))
print('big-error fills: by_cancel share %.2f vs others %.2f | median lag_ms %.0f vs %.0f | median |bn2| journal %.2f vs tick %.2f | sigma median %.2f vs %.2f | rel median %.0f vs %.0f'%(D[D.big].by_cancel.mean(),D[~D.big].by_cancel.mean(),D[D.big].lag.median(),D[~D.big].lag.median(),D[D.big].bn2.abs().median(),D[D.big].bn2_tick.abs().median(),D[D.big].sig.median(),D[~D.big].sig.median(),D[D.big].rel.median(),D[~D.big].rel.median()))
print('corr(journal bn2, tick bn2): all %.3f ; big-error %.3f ; normal %.3f'%(D.bn2.corr(D.bn2_tick),D[D.big].bn2.corr(D[D.big].bn2_tick),D[~D.big].bn2.corr(D[~D.big].bn2_tick)))
print(D[D.big].sort_values('dS_bp').head(8)[['t','rel','side','p','dS_bp','bn2','bn2_tick','lag','by_cancel','edge','Sb_in_range']].round(2).to_string())
print(D[D.big].sort_values('dS_bp').tail(4)[['t','rel','side','p','dS_bp','bn2','bn2_tick','lag','by_cancel','edge','Sb_in_range']].round(2).to_string())
# status stats on loop lag for the v7 family
import json
for uu in ['maker-v7','maker-v7e','maker-v7f']:
    st=EV[uu]['stopped']
    print(uu,[ (s['stats'].get('lag_max_ms'),s['stats'].get('lag_over_100ms'),s['stats'].get('decide_max_ms')) for s in st])
