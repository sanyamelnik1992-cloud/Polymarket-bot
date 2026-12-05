from lib import *
pd.set_option('display.width',250); pd.set_option('display.max_columns',40)
F=pickle.load(open('fills.pkl','rb'))
def q(x,ps=(.1,.25,.5,.75,.9)): return [round(float(np.nanquantile(x,p)),2) for p in ps]
print('--- edge / mo30 means in buckets (c/share), common period')
for u in ['maker-v7','maker-v7e','maker-v7f']:
    f=F[u]; f=f[(f.t>=T_COMMON)&f.has_out&f.mo30.notna()]
    for nm,d in [('edge<0',f[f.edge<0]),('edge>=0',f[f.edge>=0])]:
        w=d['size']; print(u,nm,'shares',round(w.sum()),'mean edge',round(100*wmean(d.edge.values,w.values),2),'mean mo30',round(100*wmean(d.mo30.values,w.values),2),'mean mo5',round(100*wmean(d.mo5.values,w.values),2),'value30',round(100*wmean(d.v30.values,w.values),2))
print('--- stale share by lag_ms bucket (all v7-family pooled, common period)')
P=pd.concat([F[u].assign(unit=u) for u in ['maker-v7','maker-v7e','maker-v7f']]); P=P[(P.t>=T_COMMON)&P.has_out]
P['lagb']=pd.cut(P.lag_ms,[-1,300,600,900,1300,2000,9999])
g=P.groupby('lagb',observed=True).apply(lambda d: pd.Series(dict(fills=len(d),shares=d['size'].sum(),stale_share=(d['size']*(d.edge<0)).sum()/d['size'].sum(),edge_c=100*wmean(d.edge.values,d['size'].values),v30_c=100*wmean(d.v30.values,d['size'].values),mo30_c=100*wmean(d.mo30.values,d['size'].values),by_cancel=(d['size']*d.by_cancel).sum()/d['size'].sum())),include_groups=False)
print(g.round(2).to_string())
print('lag_ms quantiles by_cancel',q(P[P.by_cancel].lag_ms),' not by_cancel',q(P[~P.by_cancel].lag_ms))
print('--- by |bn2| bucket (move against = bn2<0 for our side; sign per move_toward_bp: >0 = side worth more)')
P['bnb']=pd.cut(P.bn2,[-999,-5,-3,-1.5,-0.5,0.5,1.5,3,5,999])
g=P.groupby('bnb',observed=True).apply(lambda d: pd.Series(dict(fills=len(d),shares=d['size'].sum(),stale_share=(d['size']*(d.edge<0)).sum()/d['size'].sum(),edge_c=100*wmean(d.edge.values,d['size'].values),v30_c=100*wmean(d.v30.values,d['size'].values),mo30_c=100*wmean(d.mo30.values,d['size'].values))),include_groups=False)
print(g.round(2).to_string())
print('--- by rung, per unit (common period)')
rows=[]
for u in ['maker-v7','maker-v7e','maker-v7f']:
    f=P[P.unit==u]
    for r in (0,1,2):
        d=f[f.rung==r]; m,se,nw,sh=cluster_stat(d,'v30')
        rows.append(dict(unit=u,rung=r,fills=len(d),shares=round(sh),depth_med_c=round(100*d.depth.median(),1),age_med_s=round(d.age.median(),1),edge_c=round(100*wmean(d.edge.values,d['size'].values),2),stale=round((d['size']*(d.edge<0)).sum()/max(1e-9,d['size'].sum()),2),v30_c=round(100*m,2),se=round(100*se,2)))
print(pd.DataFrame(rows).to_string(index=False))
print('--- pull -> cancel ack latency (why=pause), v7 family')
for u in ['maker-v7','maker-v7e','maker-v7f']:
    e=EV[u]; pl=e['mm_pull']; pl=pl[pl.key!='*'] if 'key' in pl else pl; c=e['mm_cancel']; c=c[c.why=='pause'].sort_values('t')
    lat=[]
    ct=c.t.values; ck=c.key.values
    for t,k in zip(pl.t.values,pl.key.values):
        i=np.searchsorted(ct,t-0.001)
        while i<len(ct) and ct[i]-t<3.0:
            if ck[i]==k: lat.append(ct[i]-t); break
            i+=1
    print(u,'pulls (non-guard rows)',len(pl),'matched ack',len(lat),'ack latency quantiles',q(lat))
    pg=e['mm_pull']; print('   guard rows',int((pg.key=='*').sum()),'per-key rows',int((pg.key!='*').sum()))
