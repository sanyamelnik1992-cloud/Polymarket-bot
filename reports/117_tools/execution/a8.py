from lib import *
import pickle
pd.set_option('display.width',250)
R='/Users/maksym/Projects/Polymarket-strategy/research-2026-12-03/work/'
lr=pickle.load(open(R+'live_rows.pkl','rb'))
L=pd.DataFrame([dict(pos=r['pos'],age=r['age'],inflight=r['inflight'],sz=r['sz'],edge=r['edge'],mo30=r['mo30'],bn2=r['bn2'],win=r['win'],price=r['price'],why=r['why'],q=r['q'],t=r['f']['t_known'],lag=r['f']['lag_ms'],place_ms=r['o']['place_ms'],key=r['f']['key']) for r in lr])
L['v30']=L.edge+L.mo30; L['pnl']=np.where(L.win,1.0,0.0)-L.price
print('LIVE maker (real money) fills:',len(L),'shares',L.sz.sum(),'windows',L.key.nunique(),'| mean edge %.2f c, value30 %.2f c, outcome %.2f c'%tuple(100*wmean(L[c].values,L.sz.values) for c in ('edge','v30','pnl')))
def tab(df,by,sz='sz'):
    return df.groupby(by,observed=True).apply(lambda d: pd.Series(dict(fills=len(d),shares=d[sz].sum(),share_pct=100*d[sz].sum()/df[sz].sum(),edge_c=100*wmean(d.edge.values,d[sz].values),v30_c=100*wmean(d.v30.values,d[sz].values),outcome_c=100*wmean(d.pnl.values,d[sz].values),stale=(d[sz]*(d.edge<0)).sum()/d[sz].sum())),include_groups=False).round(2)
print('--- live by queue/price position at placement'); print(tab(L,'pos').to_string())
print('--- live by inflight (fill while an order/cancel was in flight, per live_orders.py)'); print(tab(L,'inflight').to_string())
# paper twin v2h: same classes: price vs best bid at quote (bb_q): 0 = at/above best, 1 = 1c below, 2 = 2-3 c below, 3 = >=4c below
F=pickle.load(open('fills2.pkl','rb'))
def pclass(r):
    d=round(100*(r.bb_q-r.price)) if np.isfinite(r.bb_q) else np.nan
    if not np.isfinite(d): return None
    return '0 above/at best' if d<=0 else '1 1c below' if d==1 else '2 2-3c below' if d<=3 else '3 >=4c below'
for u in ['maker-v2h','maker-v3h','maker-v7']:
    f=F[u].copy(); f=f[f.has_out]; f['pos']=[pclass(r) for r in f.itertuples()]; f['sz']=f['size']; f['pnl']=f.pnl_sh
    f=f[f.pos.notna()]
    print(f'--- paper {u}: fills',len(f),'shares',round(f.sz.sum()),'| by position class at placement'); print(tab(f,'pos').to_string())
    print('   by_cancel (found by the cancel answer) share of shares: %.2f'%((f.sz*f.by_cancel).sum()/f.sz.sum()))
# queue ahead at placement: live (q) vs paper v2h (q_q) among FILLED orders
print('queue ahead at placement (shares displayed), filled orders: live median %.0f p25 %.0f p75 %.0f | v2h %.0f %.0f %.0f | v7 %.0f %.0f %.0f'%(*np.nanquantile(L.q,[.5,.25,.75])[[0,1,2]], *np.nanquantile(F['maker-v2h'].q_q,[.5,.25,.75])[[0,1,2]], *np.nanquantile(F['maker-v7'].q_q,[.5,.25,.75])[[0,1,2]]))
# age of the order at the fill (s): live vs paper v2h
print('order age at fill (s) quantiles 10/25/50/75/90: live',np.round(np.nanquantile(L.age,[.1,.25,.5,.75,.9]),2),'| v2h',np.round(np.nanquantile(F['maker-v2h'].age,[.1,.25,.5,.75,.9]),2),'| v7',np.round(np.nanquantile(F['maker-v7'].age,[.1,.25,.5,.75,.9]),2))
# fill lag (known - match): live vs paper
print('lag_ms (known - match) quantiles 10/25/50/75/90: live',np.round(np.nanquantile(L.lag,[.1,.25,.5,.75,.9]),0),'| v2h',np.round(np.nanquantile(F['maker-v2h'].lag_ms,[.1,.25,.5,.75,.9]),0))
# live: bn2 distribution vs paper (regime difference)
print('|bn2|>=3 bp share of shares: live %.2f | v2h %.2f | v7 %.2f'%(((L.sz*(L.bn2.abs()>=3)).sum()/L.sz.sum()),((F['maker-v2h']['size']*(F['maker-v2h'].bn2.abs()>=3)).sum()/F['maker-v2h']['size'].sum()),((F['maker-v7']['size']*(F['maker-v7'].bn2.abs()>=3)).sum()/F['maker-v7']['size'].sum())))
