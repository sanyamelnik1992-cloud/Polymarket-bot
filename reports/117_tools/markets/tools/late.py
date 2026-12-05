import numpy as np, pandas as pd, glob, sys
D='/Users/maksym/Projects/Polymarket-strategy/research-2026-11-30/data-tape'
# ---- Nov 15m, taker-only rows -> maker acquired token & price; zero-sum: maker PnL = -taker PnL
rows=[]
for fn in sorted(glob.glob(f'{D}/btc_15m_2026-11-*.npz')):
    z=np.load(fn)
    wi=z['wi']; t=z['t'].astype(float); side=z['side']; oi=z['oi']; size=z['size'].astype(float); px=z['px'].astype(float); win=z['winner'][wi]; st=z['starts'][wi]
    # taker BUY X at px -> maker acquires complement at 1-px ; taker SELL X at px -> maker acquires X at px
    acq=np.where(side>0, 1-oi, oi); a=np.where(side>0, 1-px, px)
    won=(acq==win).astype(float)
    day=fn.split('_')[-1][:-4]
    rows.append(pd.DataFrame(dict(day=day,st=st,t=t,side=side,size=size,tpx=px,toi=oi,acq=acq,a=a,won=won,tw=(oi==win).astype(float))))
M=pd.concat(rows,ignore_index=True)
M['key']=M['st'].astype(str)
M['maker_pnl']=M['won']-M['a']
M['taker_pnl']=np.where(M['side']>0, M['tw']-M['tpx'], M['tpx']-M['tw'])   # = -maker_pnl
assert np.allclose(M['maker_pnl'],-M['taker_pnl'],atol=1e-4)
def stat(d,val):
    s=d['size'].sum()
    if s==0: return (0,0,np.nan,np.nan)
    m=(d[val]*d['size']).sum()/s
    g=d.assign(a_=d[val]*d['size']).groupby('key').agg(a_=('a_','sum'),s=('size','sum'))
    se=np.sqrt(((g['a_']-m*g['s'])**2).sum())/s
    return (g.shape[0],s,100*m,100*se)
print('Nov 1-30 BTC 15m, taker rows:',len(M),'windows',M['key'].nunique(),'shares/window',round(M['size'].sum()/M['key'].nunique()))
print('MARKET-WIDE maker outcome PnL c/sh (=-taker gross):', [round(x,2) for x in stat(M,'maker_pnl')])
for lo,hi in [(0,300),(300,600),(600,780),(780,840),(840,900)]:
    g=M[(M.t>=lo)&(M.t<hi)]; n,s,m,se=stat(g,'maker_pnl'); print(f'   t in [{lo},{hi}) shares {s:9.0f} maker out {m:6.2f} ({se:4.2f}) win {n}')
print('\nMaker LONG A HIGH-PRICED TOKEN (a>=0.90) = a resting bid on the near-certain winner, by time to end and acquired price a')
print('    (maker side of takers who SELL the favourite or BUY the underdog); loss = favourite did not win')
hi=M[M.a>=0.90]
for tlo,thi,lbl in [(840,900,'last 60 s'),(870,900,'last 30 s'),(780,840,'60-120 s before end'),(600,780,'2-5 min before end')]:
    print(f' -- {lbl}')
    for lo,hi_ in [(0.90,0.93),(0.93,0.95),(0.95,0.97),(0.97,0.99),(0.99,1.0)]:
        g=hi[(hi.t>=tlo)&(hi.t<thi)&(hi.a>=lo)&(hi.a<hi_)]
        if len(g)==0: continue
        n,s,m,se=stat(g,'maker_pnl'); lossrate=100*(g['size']*(1-g['won'])).sum()/g['size'].sum(); be=100*(1-g['a'].mean())
        print(f'    a [{lo:.2f},{hi_:.2f}) rows {len(g):6d} win {n:4d} shares {s:8.0f} ({s/30:6.0f}/day)  loss share {lossrate:5.2f}% (breakeven {be:4.1f}%)  maker PnL {m:6.2f} ({se:4.2f}) c/sh   $/day if 5 sh per window at this price: n/a')
print('\nCOMPARE same time/price: the TAKER buying the favourite at the ask (what our snipers do): taker BUY of token X at px>=0.90, by time to end')
tk=M[(M.side>0)&(M.tpx>=0.90)]
for tlo,thi,lbl in [(840,900,'last 60 s'),(780,840,'60-120 s before end'),(600,780,'2-5 min before end')]:
    print(f' -- {lbl}')
    for lo,hi_ in [(0.90,0.93),(0.93,0.95),(0.95,0.97),(0.97,0.99),(0.99,1.0)]:
        g=tk[(tk.t>=tlo)&(tk.t<thi)&(tk.tpx>=lo)&(tk.tpx<hi_)]
        if len(g)==0: continue
        n,s,m,se=stat(g,'taker_pnl'); lossrate=100*(g['size']*(1-g['tw'])).sum()/g['size'].sum()
        print(f'    px [{lo:.2f},{hi_:.2f}) rows {len(g):6d} win {n:4d} shares {s:8.0f} ({s/30:6.0f}/day)  loss share {lossrate:5.2f}%  taker gross PnL {m:6.2f} ({se:4.2f}) c/sh')
# first half / second half of November for the key bucket (holdout by day)
print('\nHoldout (odd/even days) for maker long fav a in [0.95,0.99), last 120 s:')
g=hi[(hi.t>=780)&(hi.a>=0.95)&(hi.a<0.99)]
g=g.assign(par=(g.day.str[-2:].astype(int)%2))
for p in (0,1):
    n,s,m,se=stat(g[g.par==p],'maker_pnl'); print('   parity',p,'win',n,'shares',round(s),'PnL',round(m,2),'(',round(se,2),')')
M.to_pickle('work/nov15.pkl')
