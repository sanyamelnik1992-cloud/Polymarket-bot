from tk import *
from lib import wmean, cluster_stat, T_COMMON
from scipy.stats import norm
import glob, os
F=pickle.load(open('fills2.pkl','rb')); tt,pp,qq,mm=load_ticks()
cov=[]
if os.path.exists('ticks/d3.npz'): cov.append((1796256000.0,1796342400.0))
for f in sorted(glob.glob('ticks/h4_*.npz')):
    h=int(f.split('_')[-1][:2]); cov.append((1796342400.0+h*3600,1796342400.0+(h+1)*3600))
def covered(a,b): return any(lo<=a and b<=hi for lo,hi in cov)
for u in ['maker-v7','maker-v7e','maker-v7f']:
    K=strikes(u); sg=EV[u]['sigma']; sgt=sg.t.values; sgv=sg.sg.values
    f=F[u]; f=f[f.has_out&f.p.between(0.02,0.98)]
    if u!='maker-v7': f=f[f.t>=T_COMMON]
    f=f[[covered(r.ts_s-16,r.t+32) for r in f.itertuples()]]
    def pt(key,side,t,delay=0.15):
        k=K[key]['bn_strike']; S=S_at(tt,pp,t-delay); i=np.clip(np.searchsorted(sgt,t,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4
        tau=wstart(key)+238-t; z=math.log(S/k)/(sig*math.sqrt(max(tau,0.0)+19.5)); pu=norm.cdf(z); return (pu if side=='U' else 1-pu),S,sig,tau
    rows=[]
    for r in f.itertuples():
        if r.key not in K or 'bn_strike' not in K[r.key]: continue
        pk,S0,sig,tau=pt(r.key,r.side,r.t); p30=pt(r.key,r.side,r.t+30.0)[0]; pm=pt(r.key,r.side,r.ts_s)[0]
        pu=r.p if r.side=='U' else 1-r.p; pu=min(max(pu,1e-4),1-1e-4)
        Sb=K[r.key]['bn_strike']*math.exp(norm.ppf(pu)*sig*math.sqrt(max(tau,0)+19.5))
        rows.append(dict(key=r.key,size=r.size,edge_j=r.edge,v30_j=r.v30,pnl_sh=r.pnl_sh,edge_tick=pk-r.price,v30_tick=p30-r.price,edge_match=pm-r.price,dS=abs(1e4*math.log(Sb/S0))))
    if not rows: print(u,'no fills with tick coverage'); continue
    D=pd.DataFrame(rows); D['big']=D.dS>0.5
    print(f'=== {u}: fills with tick coverage {len(D)} ({D["size"].sum():.0f} sh, {D.key.nunique()} windows); bot price off by >0.5 bp: {100*(D["size"]*D.big).sum()/D["size"].sum():.0f}% of shares')
    for nm,d in (('all',D),('bot price off',D[D.big]),('bot price ok',D[~D.big])):
        if len(d)==0: continue
        w=d['size'].values; s=cluster_stat(d,'v30_j'); t_=cluster_stat(d,'v30_tick'); o=cluster_stat(d,'pnl_sh')
        print(f'  {nm:14s} sh {w.sum():5.0f} win {s[2]:3d} | edge journal {100*wmean(d.edge_j.values,w):6.2f} tick@known {100*wmean(d.edge_tick.values,w):6.2f} tick@match {100*wmean(d.edge_match.values,w):6.2f} | stale: journal {(w*(d.edge_j<0)).sum()/w.sum():.2f} tick@match {(w*(d.edge_match<0)).sum()/w.sum():.2f} | v30 journal {100*s[0]:6.2f} (se {100*s[1]:.2f}) tick-based {100*t_[0]:6.2f} (se {100*t_[1]:.2f}) | outcome {100*o[0]:6.2f} (se {100*o[1]:.2f})')
