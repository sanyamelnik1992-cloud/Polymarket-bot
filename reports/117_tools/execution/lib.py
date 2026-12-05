import pickle, numpy as np, pandas as pd, math, bisect, json
EV=pickle.load(open('/private/tmp/claude-501/s/439239089489/scratchpad/debate/execution/ev.pkl','rb'))
OUT=json.load(open('/private/tmp/claude-501/s/439239089489/scratchpad/d5/outcomes.json'))
T_COMMON=1796387029.0   # 4 Dec 12:23:49 UTC: v7e/v7f start
def wstart(key): return int(key.split('-')[1])
def build_fills(u):
    e=EV[u]; f=e['mm_fill'].copy(); q=e['mm_quote'].copy(); c=e['mm_cancel'].copy()
    f['unit']=u; f['w']=f.key.map(wstart); f['ts_s']=f.ts/1000.0
    # markouts: join by (key, side, price, size, h) nearest in time after fill
    mk=e['mm_markout']
    for h in (5,30):
        m=mk[mk.h==h][['t','key','side','price','size','d','p0','p1']].rename(columns={'t':'tm','d':f'mo{h}','p0':f'p0_{h}','p1':f'p1_{h}'})
        f=pd.merge_asof(f.sort_values('t'),m.sort_values('tm'),left_on='t',right_on='tm',by=['key','side','price','size'],direction='forward',tolerance=h+3.0)
        f=f.drop(columns=['tm'])
    f['v30']=f.edge+f.mo30
    # rung inference: latest mm_quote with same key/side/price at t_q <= t_fill (known)
    for col in ('rung','depth','eff'):
        if col not in q.columns: q[col]=np.nan
    if 'rung' not in c.columns: c['rung']=np.nan
    q=q.sort_values('t'); f=f.sort_values('t')
    qq=q[['t','key','side','price','rung','depth','p','ref','eff','q','bb','ba','rel']].rename(columns={'t':'tq','p':'p_q','ref':'ref_q','eff':'eff_q','q':'q_q','bb':'bb_q','ba':'ba_q','rel':'rel_q'})
    f=pd.merge_asof(f,qq,left_on='t',right_on='tq',by=['key','side','price'],direction='backward',tolerance=400.0)
    f['age']=f.ts_s-f.tq
    f['cush_q']=f.eff_q-f.price                     # cushion between reference and the rung at quote time
    # found by cancel: an mm_cancel (same key, side, price) within 0..60 ms after the mm_fill t
    cc=c[['t','key','side','price','why','rung']].rename(columns={'t':'tc','why':'cwhy','rung':'crung'}).sort_values('tc')
    f=f.sort_values('t')
    f['t_chk']=f.t-0.002
    f=pd.merge_asof(f,cc,left_on='t_chk',right_on='tc',by=['key','side','price'],direction='forward',tolerance=0.08)
    f['by_cancel']=f.tc.notna()
    # outcome
    f['win']=[ (OUT.get(k) is not None) and ((OUT[k]==1.0)==(s=='U')) for k,s in zip(f.key,f.side)]
    f['has_out']=[OUT.get(k) is not None for k in f.key]
    f['pnl_sh']=np.where(f.win,1.0,0.0)-f.price
    return f.sort_values('t').reset_index(drop=True)
def wmean(x,w): 
    m=np.isfinite(x)&np.isfinite(w)
    return (x[m]*w[m]).sum()/w[m].sum() if m.any() and w[m].sum()>0 else np.nan
def cluster_stat(df,col,wcol='size',by='key'):
    """weighted mean of col (per share) with window-clustered se"""
    d=df[np.isfinite(df[col])&np.isfinite(df[wcol])]
    if len(d)==0: return (np.nan,np.nan,0,0)
    tot=d[wcol].sum(); m=(d[col]*d[wcol]).sum()/tot
    g=d.assign(r=(d[col]-m)*d[wcol]).groupby(by).r.sum()
    se=math.sqrt((g**2).sum())/tot
    return (m,se,len(g),tot)
