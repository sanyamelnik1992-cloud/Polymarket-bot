from lib import *
pd.set_option('display.width',250); pd.set_option('display.max_columns',40)
F=pickle.load(open('fills.pkl','rb'))
# ---- mid-based markout 30 s after the known time, from fv events (mid of Up, ~5 s grid)
def add_mid30(u):
    f=F[u]; fv=EV[u]['fv'][['t','key','mid','p']].sort_values('t')
    g=fv.groupby('key')
    res=[]
    for k,grp in g:
        pass
    f=f.copy(); f['mid30']=np.nan; f['dm']=np.nan
    byk={k:(grp.t.values,grp.mid.values,grp.p.values) for k,grp in fv.groupby('key')}
    for i,(k,s,t) in enumerate(zip(f.key.values,f.side.values,f.t.values)):
        if k not in byk: continue
        tt,mm,pp=byk[k]; j=np.searchsorted(tt,t+30.0)
        c=[x for x in (j-1,j) if 0<=x<len(tt)]
        if not c: continue
        x=min(c,key=lambda x:abs(tt[x]-(t+30.0)))
        if abs(tt[x]-(t+30.0))>4.0: continue
        mu=mm[x]; f.iat[i,f.columns.get_loc('mid30')]=mu if s=='U' else 1-mu
    f['v30m']=f.mid30-f.price
    return f
for u in ['maker-v7','maker-v7e','maker-v7f','maker-v2h','maker-v3h']: F[u]=add_mid30(u)
pickle.dump(F,open('fills2.pkl','wb'))
print('--- value30 (fair-marked) vs value30m (market-mid-marked) vs outcome, c/share, windows clustered; common period for v7 family')
rows=[]
for u in F:
    f=F[u]; f=f[f.has_out&f.mid30.notna()]
    if u in ('maker-v7','maker-v7e','maker-v7f'): f=f[f.t>=T_COMMON]
    for nm,d in [('all',f),('edge<0',f[f.edge<0]),('edge>=0',f[f.edge>=0])]:
        a=cluster_stat(d,'v30'); b=cluster_stat(d,'v30m'); c=cluster_stat(d,'pnl_sh')
        rows.append(dict(unit=u,set=nm,shares=round(a[3]),win=a[2],v30_fair=round(100*a[0],2),se1=round(100*a[1],2),v30_mid=round(100*b[0],2),se2=round(100*b[1],2),outcome=round(100*c[0],2),se3=round(100*c[1],2)))
print(pd.DataFrame(rows).to_string(index=False))
# ---- episodes (resting rungs) and hazard per exposure-hour
def episodes(u):
    e=EV[u]; q=e['mm_quote'][['t','key','side','rung','depth','price','p','ref','eff','rel']].copy(); c=e['mm_cancel'][['t','key','side','rung','why']].copy()
    q['rung']=q.rung.astype(int); c['rung']=c.rung.astype(int)
    q=q.sort_values('t'); c=c.sort_values('t')
    cs={k:g.t.values for k,g in c.groupby(['key','side','rung'])}; cw={k:g.why.values for k,g in c.groupby(['key','side','rung'])}
    qs={k:g.t.values for k,g in q.groupby(['key','side','rung'])}
    f=F[u]; fs={}
    for r in f.itertuples():
        fs.setdefault((r.key,r.side,r.price),[]).append(r)
    rows=[]
    for r in q.itertuples():
        k=(r.key,r.side,r.rung); ct=cs.get(k,np.array([])); qt=qs[k]
        i=np.searchsorted(ct,r.t,side='right'); tc=ct[i] if i<len(ct) else np.inf; why=cw[k][i] if i<len(ct) else None
        j=np.searchsorted(qt,r.t,side='right'); tn=qt[j] if j<len(qt) else np.inf
        end=min(tc,tn,wstart(r.key)+300.0)
        # fills of this episode
        fl=[x for x in fs.get((r.key,r.side,r.price),[]) if abs(x.tq-r.t)<1e-6] if True else []
        sh=sum(x.size for x in fl); tfill=min([x.ts_s for x in fl]) if fl else np.inf
        full = sh>=4.999
        endx=min(end,tfill) if fl else end
        rows.append(dict(unit=u,key=r.key,side=r.side,rung=r.rung,depth=r.depth,price=r.price,tq=r.t,rel=r.rel,end=endx,dur=max(0.0,endx-r.t),why=(why if end==tc else 'replaced' if end==tn else 'window'),shares_filled=sh,nfill=len(fl)))
    return pd.DataFrame(rows)
E={u:episodes(u) for u in ['maker-v7','maker-v7e','maker-v7f']}
pickle.dump(E,open('episodes.pkl','wb'))
rows=[]
for u,ep in E.items():
    ep=ep[(ep.tq>=T_COMMON)]
    for r in (0,1,2):
        d=ep[ep.rung==r]
        rows.append(dict(unit=u,rung=r,episodes=len(d),rest_hours=round(d.dur.sum()/3600,1),depth_c=round(100*d.depth.median(),1),dur_med_s=round(d.dur.median(),1),fill_sh=round(d.shares_filled.sum()),sh_per_rest_hour=round(d.shares_filled.sum()/(d.dur.sum()/3600),1),ends_near=round((d.why=='near').mean(),2),ends_far=round((d.why=='far').mean(),2),ends_pause=round((d.why=='pause').mean(),2),ends_other=round((~d.why.isin(['near','far','pause'])).mean(),2)))
print('--- rung episodes (common period)'); print(pd.DataFrame(rows).to_string(index=False))
