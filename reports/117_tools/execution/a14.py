from tk import *
from scipy.stats import norm
import json, glob
F=pickle.load(open('fills2.pkl','rb')); tt,pp,qq,mm=load_ticks(); lo,hi=tt[0],tt[-1]
u='maker-v7'; K=strikes(u); sg=EV[u]['sigma']; sgt=sg.t.values; sgv=sg.sg.values
# status events: per-30s loop stats
st=[]
for fpath in sorted(glob.glob('/private/tmp/claude-501/s/439239089489/scratchpad/d5/j/maker-v7/*/events.jsonl')):
    for line in open(fpath):
        if 'status' in line:
            r=json.loads(line)
            if r.get('type')!='status': continue
            s=r['stats']; st.append((r['t'],s.get('lag_max_ms'),s.get('fut_age_ms'),s.get('decide_max_ms'),s.get('lag_over_100ms')))
S=pd.DataFrame(st,columns=['t','lag_max','fut_age','decide_max','lag_over']).sort_values('t'); S['dlag_over']=S.lag_over.diff().clip(lower=0)
f=F[u]; f=f[(f.t>lo+20)&(f.t<hi-5)&f.p.between(0.02,0.98)].copy()
rows=[]
for r in f.itertuples():
    if r.key not in K: continue
    k=K[r.key]['bn_strike']; i=np.clip(np.searchsorted(sgt,r.t,side='right')-1,0,len(sgv)-1); sig=sgv[i]*1e-4; tau=wstart(r.key)+238-r.t
    pu=r.p if r.side=='U' else 1-r.p; Sb=k*math.exp(norm.ppf(min(max(pu,1e-4),1-1e-4))*sig*math.sqrt(max(tau,0)+19.5)); S0=S_at(tt,pp,r.t-0.15)
    j=np.argmin(np.abs(S.t.values-r.t)); 
    rows.append(dict(t=r.t,big=abs(1e4*math.log(Sb/S0))>0.5,lag_max=S.lag_max.values[j],fut_age=S.fut_age.values[j],decide_max=S.decide_max.values[j],dlag_over=S.dlag_over.values[j],dt_status=abs(S.t.values[j]-r.t),mv2=abs(r.bn2)))
D=pd.DataFrame(rows); D=D[D.dt_status<=20]
print('status-event stats around v7 fills (30 s resolution), n=',len(D))
print(D.groupby('big')[['lag_max','fut_age','decide_max','dlag_over','mv2']].agg(['median','mean']).round(1).to_string())
print('status intervals overall: median lag_max %.0f ms, p90 %.0f, p99 %.0f; share of 30-s intervals with lag_max>=300 ms: %.2f; >=500: %.2f'%(S.lag_max.median(),S.lag_max.quantile(.9),S.lag_max.quantile(.99),(S.lag_max>=300).mean(),(S.lag_max>=500).mean()))
for uu in ['maker-v7e','maker-v7f']:
    SS=[]
    for fpath in sorted(glob.glob(f'/private/tmp/claude-501/s/439239089489/scratchpad/d5/j/{uu}/*/events.jsonl')):
        for line in open(fpath):
            if 'status' in line:
                r=json.loads(line)
                if r.get('type')=='status': SS.append(r['stats'].get('lag_max_ms'))
    SS=np.array([x for x in SS if x is not None]); print(uu,'30-s intervals',len(SS),'median lag_max',np.median(SS),'p90',np.quantile(SS,.9),'share>=300ms',round((SS>=300).mean(),3),'share>=500ms',round((SS>=500).mean(),3))
