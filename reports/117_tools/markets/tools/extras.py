import numpy as np, pandas as pd
W='/private/tmp/claude-501/s/439239089489/scratchpad/debate/markets/work'
F=pd.read_pickle(f'{W}/fills.pkl'); T=pd.read_pickle(f'{W}/tape_5m.pkl')
LAD=['maker-v7','maker-v7e','maker-v7f']
def stat(d,val='v30'):
    d=d.dropna(subset=[val])
    if len(d)==0: return (0,0,np.nan,np.nan)
    s=d['size'].sum(); m=(d[val]*d['size']).sum()/s
    g=d.assign(a=d[val]*d['size']).groupby('key').agg(a=('a','sum'),s=('size','sum'))
    se=np.sqrt(((g['a']-m*g['s'])**2).sum())/s
    return (g.shape[0],s,100*m,100*se)
def row(lbl,d):
    n,s,m,se=stat(d,'v30'); n2,s2,m2,se2=stat(d,'out'); e=stat(d,'edge')[2]
    print(f'   {lbl:20s} win {n:4d} sh {s:8.0f}  edge {e:6.2f}  v30 {m:6.2f} ({se:4.2f})  mo30 {m-e:6.2f}  outcome {m2:6.2f} ({se2:5.2f})')
L=F[F.unit.isin(LAD)].copy()
print('=== 1. EQUAL-EDGE comparison: our honest-paper ladder fills (hot, 3-4 Dec) vs ALL makers in the 5m tape (centre 0.2-0.8, 1-3 Dec); mo30 = v30 - edge = what the fair did after the fill')
edges=[(-1,-0.02),(-0.02,0),(0,0.01),(0.01,0.02),(0.02,0.03),(0.03,0.05),(0.05,1)]
print(' ours (pooled v7/v7e/v7f):')
for lo,hi in edges: row(f'edge [{lo*100:.0f},{hi*100:.0f})',L[(L.edge>=lo)&(L.edge<hi)])
print(' tape all makers:')
c=T[(T.price>=.2)&(T.price<=.8)]
for lo,hi in edges: row(f'edge [{lo*100:.0f},{hi*100:.0f})',c[(c.edge>=lo)&(c.edge<hi)])
print('\n=== 2. favoured vs disfavoured quote (fair above/below the book mid at placement), ladders + v2h + v3h')
for u in LAD+['maker-v2h','maker-v3h']:
    g=F[F.unit==u].copy(); g['gap']=g['p_q']-(g['bb']+g['ba'])/2
    print(u); row('gap>+2c (model likes)',g[g.gap>0.02]); row('gap in [-2,+2]',g[(g.gap<=0.02)&(g.gap>=-0.02)]); row('gap<-2c (model dislikes)',g[g.gap<-0.02])
g=L.copy(); g['gap']=g['p_q']-(g['bb']+g['ba'])/2
print('pooled ladders'); row('gap>+2c',g[g.gap>0.02]); row('gap in [-2,+2]',g[(g.gap<=0.02)&(g.gap>=-0.02)]); row('gap<-2c',g[g.gap<-0.02])
row('gap>+5c',g[g.gap>0.05]); row('gap<-5c',g[g.gap<-0.05])
print('\n=== 3. window-level: both sides filled vs one side, per ladder unit (windows with fills; PnL by outcome incl. settle of held shares; value30 as shares-weighted)')
for u in LAD+['maker-v2h','maker-v3h']:
    g=F[F.unit==u]
    w=g.groupby('key').apply(lambda x: pd.Series(dict(nU=x[x.side=='U']['size'].sum(), nD=x[x.side=='D']['size'].sum(), pnl=((x['out'])*x['size']).sum(), v=((x['v30'])*x['size']).sum(), sh=x['size'].sum())))
    both=w[(w.nU>0)&(w.nD>0)]; one=w[(w.nU==0)|(w.nD==0)]
    print(f' {u:11s} windows {len(w):3d}: both {len(both):3d} (sh {both.sh.sum():5.0f}, outcome ${both.pnl.sum():7.2f}, v30 ${both.v.sum():7.2f}) | one-side {len(one):3d} (sh {one.sh.sum():5.0f}, outcome ${one.pnl.sum():7.2f}, v30 ${one.v.sum():7.2f})')
print('\n=== 4. persistence of maker skill across wallets in the 5m tape (is +x c/sh of the top wallets selection?)')
T=T.dropna(subset=['v30']).copy()
st=np.sort(T['st'].unique()); half=st[len(st)//2]
A=T[T.st<half]; B=T[T.st>=half]
def wtab(d): 
    g=d.groupby('wallet').apply(lambda x: pd.Series(dict(sh=x['size'].sum(), v=(x['v30']*x['size']).sum()/x['size'].sum()*100, o=(x['out']*x['size']).sum()/x['size'].sum()*100)))
    return g
a=wtab(A); b=wtab(B)
for mins in (500,2000,10000):
    ab=a[a.sh>=mins].join(b[b.sh>=mins],lsuffix='_a',rsuffix='_b',how='inner')
    if len(ab)<8: continue
    print(f' wallets with >= {mins} shares in both halves: {len(ab)}   rank corr v30 {ab.v_a.rank().corr(ab.v_b.rank()):.2f}   rank corr outcome {ab.o_a.rank().corr(ab.o_b.rank()):.2f}')
    top=ab.sort_values('o_a',ascending=False).head(max(5,len(ab)//5)); 
    print(f'    top fifth by FIRST-half outcome: first-half outcome {np.average(top.o_a,weights=top.sh_a):.2f}  -> second-half outcome {np.average(top.o_b,weights=top.sh_b):.2f} c/sh (n={len(top)});  by v30: ', end='')
    top=ab.sort_values('v_a',ascending=False).head(max(5,len(ab)//5)); print(f'first {np.average(top.v_a,weights=top.sh_a):.2f} -> second {np.average(top.v_b,weights=top.sh_b):.2f}')
