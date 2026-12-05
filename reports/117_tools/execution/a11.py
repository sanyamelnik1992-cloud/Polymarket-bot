from tk import *
from lib import wmean
from scipy.stats import norm
F=pickle.load(open('fills2.pkl','rb')); tt,pp,qq,mm=load_ticks(); lo,hi=tt[0],tt[-1]
u='maker-v7'; K=strikes(u); sg=EV[u]['sigma']; sgt=sg.t.values; sgv=sg.sg.values
f=F[u]; f=f[(f.t>lo+20)&(f.t<hi-5)&f.p.between(0.03,0.97)]
def prec(r,delay,sigscale=1.0):
    k=K[r.key]['bn_strike']; S=S_at(tt,pp,r.t-delay); i=np.clip(np.searchsorted(sgt,r.t,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4*sigscale
    tau=wstart(r.key)+238-r.t; z=math.log(S/k)/(sig*math.sqrt(tau+19.5)); pu=norm.cdf(z); return pu if r.side=='U' else 1-pu
print('fills',len(f))
for ss in (0.8,1.0,1.25):
    for d in (0.0,0.15,0.3,0.5,0.75,1.0,1.5):
        e=np.array([prec(r,d,ss)-r.p for r in f.itertuples() if r.key in K and 'bn_strike' in K[r.key]])
        print(f'sigma x{ss} delay {d:4.2f}s: mean(recon p - journal p) {100*e.mean():6.2f} c, median |err| {100*np.median(np.abs(e)):5.2f} c, share |err|<0.5c {np.mean(np.abs(e)<0.005):.2f}')
# the same on random fv points (not fills) for reference
fv=EV[u]['fv']; fv=fv[(fv.t>lo+20)&(fv.t<hi-5)&fv.p.between(0.03,0.97)].sample(1500,random_state=0)
for d in (0.0,0.15,0.5):
    e=[]
    for r in fv.itertuples():
        if r.key not in K or 'bn_strike' not in K[r.key]: continue
        k=K[r.key]['bn_strike']; S=S_at(tt,pp,r.t-d); i=np.clip(np.searchsorted(sgt,r.t,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4
        tau=wstart(r.key)+238-r.t; e.append(norm.cdf(math.log(S/k)/(sig*math.sqrt(tau+19.5)))-r.p)
    e=np.array(e); print(f'fv points delay {d}: mean err {100*e.mean():.2f} c, median |err| {100*np.median(np.abs(e)):.2f} c')
