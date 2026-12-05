from tk import *
from lib import wmean, cluster_stat
from scipy.stats import norm
F=pickle.load(open('fills2.pkl','rb')); tt,pp,qq,mm=load_ticks(); lo,hi=tt[0],tt[-1]
u='maker-v7'; K=strikes(u); sg=EV[u]['sigma']; sgt=sg.t.values; sgv=sg.sg.values
f=F[u]; f=f[(f.t>lo+20)&(f.t<hi-40)&f.p.between(0.02,0.98)&f.has_out].copy()
def ptick(key,side,t,delay=0.15):
    k=K[key]['bn_strike']; S=S_at(tt,pp,t-delay); i=np.clip(np.searchsorted(sgt,t,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4
    tau=wstart(key)+238-t; z=math.log(S/k)/(sig*math.sqrt(max(tau,0.0)+19.5)); pu=norm.cdf(z); return pu if side=='U' else 1-pu
rows=[]
for r in f.itertuples():
    if r.key not in K or 'bn_strike' not in K[r.key]: continue
    pk=ptick(r.key,r.side,r.t); p30=ptick(r.key,r.side,r.t+30.0); pm=ptick(r.key,r.side,r.ts_s)
    rows.append(dict(key=r.key,size=r['size'] if isinstance(r,dict) else r.size,price=r.price,edge_j=r.edge,v30_j=r.v30,v30m=r.v30m,pnl_sh=r.pnl_sh,edge_tick=pk-r.price,v30_tick=p30-r.price,edge_match_tick=pm-r.price,dS=abs(1e4*math.log(K[r.key]['bn_strike']*math.exp(norm.ppf(min(max(r.p if r.side=='U' else 1-r.p,1e-4),1-1e-4))*sgv[np.clip(np.searchsorted(sgt,r.t,side='right')-1,0,len(sgv)-1)]*1e-4*math.sqrt(max(wstart(r.key)+238-r.t,0)+19.5))/S_at(tt,pp,r.t-0.15))),by_cancel=r.by_cancel,rel=r.rel))
D=pd.DataFrame(rows); D['big']=D.dS>0.5
print('v7 fills with ticks +30 s available:',len(D),'shares',round(D['size'].sum()),'| big (bot price != tick price by >0.5 bp):',int(D.big.sum()),'fills',round(D[D.big]['size'].sum()),'shares')
def grp(d,nm):
    w=d['size'].values
    s=cluster_stat(d,'v30_j'); t_=cluster_stat(d,'v30_tick'); o=cluster_stat(d,'pnl_sh')
    print(f'{nm:14s} shares {w.sum():5.0f} windows {s[2]:3d} | edge journal {100*wmean(d.edge_j.values,w):6.2f}  edge tick@known {100*wmean(d.edge_tick.values,w):6.2f}  edge tick@match {100*wmean(d.edge_match_tick.values,w):6.2f} | stale share: journal {(w*(d.edge_j<0)).sum()/w.sum():.2f} tick@known {(w*(d.edge_tick<0)).sum()/w.sum():.2f} | value30 journal {100*s[0]:6.2f} (se {100*s[1]:.2f}) tick-based {100*t_[0]:6.2f} (se {100*t_[1]:.2f}) | outcome {100*o[0]:6.2f} (se {100*o[1]:.2f})')
grp(D,'all'); grp(D[D.big],'bot price off'); grp(D[~D.big],'bot price ok')
print('edge sign flips: journal edge>=0 but tick edge@known<0 in %.2f of shares; journal<0 and tick>=0 in %.2f'%(((D['size']*((D.edge_j>=0)&(D.edge_tick<0))).sum()/D['size'].sum()),((D['size']*((D.edge_j<0)&(D.edge_tick>=0))).sum()/D['size'].sum())))
# what moments are the 'bot price off' fills? time of day and the loop-lag stats
f2=f.reset_index(drop=True); import datetime as dt
big_t=[pd.to_datetime(r.t,unit='s').strftime('%H:%M') for r in f.itertuples() if r.key in K][:0]
