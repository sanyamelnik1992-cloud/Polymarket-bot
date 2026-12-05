from tk import *
tt,pp,qq,mm=load_ticks(); print('ticks',len(tt),pd.to_datetime(tt[0],unit='s'),pd.to_datetime(tt[-1],unit='s'))
u='maker-v7'; K=strikes(u); e=EV[u]
both=[k for k,v in K.items() if len(v)==2]; print('keys with both strikes',len(both),'| only bn',sum(1 for v in K.values() if list(v)==['bn_strike']),'only strike',sum(1 for v in K.values() if list(v)==['strike']))
if both: print([ (k,K[k]['bn_strike'],K[k]['strike']) for k in both[:3]])
fv=e['fv'].copy(); fv['w']=fv.key.map(wstart); sg=e['sigma']
fv=fv[(fv.t>tt[0]+5)&(fv.t<tt[-1]-5)&fv.p.between(0.03,0.97)]
print('fv points in tick coverage',len(fv))
res=[]
sgt=sg.t.values; sgv=sg.sg.values
for kname in ('bn_strike','strike'):
  for delay in (0.0,0.1,0.2,0.3):
    errs=[]
    for r in fv.itertuples():
        k=K.get(r.key,{}).get(kname)
        if not k: continue
        S=S_at(tt,pp,r.t-delay); i=np.searchsorted(sgt,r.t,side='right')-1
        if i<0: continue
        sig=sgv[i]*1e-4
        if sig<=0: continue
        tau0=r.w+238-r.t
        if tau0<=0: continue
        z=math.log(S/k)/(sig*math.sqrt(tau0+19.5)); pr=norm.cdf(z)
        errs.append(pr-r.p)
    errs=np.array(errs)
    print(kname,'delay',delay,'n',len(errs),'median abs err (c)',round(100*np.median(np.abs(errs)),2),'mean err',round(100*errs.mean(),2),'p90 abs',round(100*np.quantile(np.abs(errs),.9),2))
