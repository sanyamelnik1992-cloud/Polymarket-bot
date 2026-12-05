import sys
from tk import *
from lib import wmean
from scipy.stats import norm
F=pickle.load(open('fills2.pkl','rb')); E=pickle.load(open('episodes.pkl','rb'))
tt,pp,qq,mm=load_ticks(); lo,hi=tt[0],tt[-1]
def q(x,ps=(.1,.25,.5,.75,.9)): return [round(float(np.nanquantile(x,p)),2) for p in ps]
res={}
for u in [x for x in ('maker-v7','maker-v7e','maker-v7f') if x in F]:
    K=strikes(u); sg=EV[u]['sigma']; sgt=sg.t.values; sgv=sg.sg.values
    # (1) effective feed delay of the bot's price at fills and at fv points: invert journal p -> S_bot, find latest tick time within +-0.5 USD
    def eff_delay(t,key,side,pj):
        k=K.get(key,{}).get('bn_strike'); 
        if not k or not (lo+5<t<hi-1) or not (0.03<pj<0.97): return np.nan
        i=np.clip(np.searchsorted(sgt,t,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4; tau=wstart(key)+238-t
        if tau<=5 or sig<=0: return np.nan
        pu=pj if side=='U' else 1-pj
        Sb=k*math.exp(norm.ppf(pu)*sig*math.sqrt(tau+19.5))
        g=t-np.arange(0.0,3.0,0.02); Sg=S_at(tt,pp,g)
        tol=max(0.6,Sb*0.15e-4)       # 0.15 bp
        ok=np.where(np.abs(Sg-Sb)<=tol)[0]
        return g[0]-g[ok[0]] if len(ok) else np.nan   # first (latest) grid time at which the tick price matches the bot's price
    f=F[u]; f=f[(f.t>lo+5)&(f.t<hi-1)]
    if len(f)==0: continue
    d_f=np.array([eff_delay(r.t,r.key,r.side,r.p) for r in f.itertuples()])
    fv=EV[u]['fv']; fv=fv[(fv.t>lo+5)&(fv.t<hi-1)].sample(min(1500,len(fv)),random_state=1) if len(fv) else fv
    d_v=np.array([eff_delay(r.t,r.key,'U',r.p) for r in fv.itertuples()])
    print(u,'effective feed delay of the bot (s), quantiles 10/25/50/75/90: at FILLS',q(d_f),'(n',int(np.isfinite(d_f).sum()),') | at random fv points',q(d_v),'(n',int(np.isfinite(d_v).sum()),')')
    f=f.assign(d_eff=d_f)
    for nm,sel in (('bn2<-3 (adverse)',f.bn2<-3),('bn2 in [-3,3]',f.bn2.between(-3,3)),('bn2>3',f.bn2>3)):
        print('     fills',nm,'n',int(sel.sum()),'delay q',q(f.d_eff[sel]))
    # (2) reaction time of near-cancels: ack - first time p-only trigger condition is true (x = the unit's ladder_in)
    x={'maker-v7':0.5,'maker-v7e':0.7,'maker-v7f':0.85}[u]; ep=E[u]; ep=ep[(ep.why=='near')&(ep.tq>lo+20)&(ep.end<hi-3)]
    if len(ep)>600: ep=ep.sample(600,random_state=2)
    R=[];Rb=[]
    for r in ep.itertuples():
        k=K.get(r.key,{}).get('bn_strike')
        if not k: continue
        w=wstart(r.key); g=np.arange(r.tq,r.end+0.0001,0.05)
        for delay,store in ((0.15,R),):
            S=S_at(tt,pp,g-delay); i=np.clip(np.searchsorted(sgt,g,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4; tau=np.maximum(w+238-g,0.0)
            z=np.log(S/k)/(sig*np.sqrt(tau+19.5)); pu=norm.cdf(z); ps=pu if r.side=='U' else 1-pu
            S1=S_at(tt,pp,g-delay-1.0); mv=1e4*np.log(S/S1)*(1 if r.side=='U' else -1)
            dp=np.exp(-0.5*z**2)/np.sqrt(2*np.pi)/np.sqrt(tau+19.5)/(sig*1e4); eff=ps-dp*np.maximum(0.0,-mv)
            cond=(eff-r.price)<x*r.depth
            j=np.argmax(cond) if cond.any() else None
            if j is None: continue
            store.append(r.end-g[j])
    R=np.array(R); print(u,'near-cancel episodes',len(ep),'with replay trigger',len(R),'| ack - p-only trigger time (s) q10/25/50/75/90',q(R),'| share R<0 (replay later than actual):',round(float((R<0).mean()),2))
    res[u]=dict(d_f=d_f,d_v=d_v,R=R)
pickle.dump(res,open('a7_res_%s.pkl'%(sys.argv[1] if len(sys.argv)>1 else 'x'),'wb'))
