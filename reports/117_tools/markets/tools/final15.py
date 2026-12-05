import numpy as np, pandas as pd, warnings; warnings.filterwarnings('ignore')
W='/private/tmp/claude-501/s/439239089489/scratchpad/debate/markets/work'
T5=pd.read_pickle(f'{W}/tape_5m.pkl').dropna(subset=['v30']); T15=pd.read_pickle(f'{W}/tape_15m.pkl').dropna(subset=['v30'])
def stat(d,val='v30'):
    d=d.dropna(subset=[val]); s=d['size'].sum()
    if s==0: return (0,0,np.nan,np.nan)
    m=(d[val]*d['size']).sum()/s; g=d.assign(a=d[val]*d['size']).groupby('key').agg(a=('a','sum'),s=('size','sum')); se=np.sqrt(((g['a']-m*g['s'])**2).sum())/s
    return (g.shape[0],s,100*m,100*se)
print('windows 5m',T5.key.nunique(),'15m',T15.key.nunique())
# same hours: restrict 5m to the 15m windows' hours
st15=set(T15.st.unique()); 
def inh(st): return any(0<=st-s<900 for s in st15)
T5s=T5[T5.st.map(inh)]
for nm,d in [('5m (same quarter-hours)',T5s),('15m',T15)]:
    n,s,v,se=stat(d,'v30'); _,_,o,seo=stat(d,'out'); print(f'{nm:24s} windows {n:3d} maker sh/window {s/n:8.0f}  v30 {v:5.2f} ({se:4.2f})  outcome {o:5.2f} ({seo:5.2f})')
# wallet comparison: wallets with enough 15m shares
def wt(d):
    return d.groupby('wallet').apply(lambda x: pd.Series(dict(sh=x['size'].sum(), v=(x['v30']*x['size']).sum()/x['size'].sum()*100, o=(x['out']*x['size']).sum()/x['size'].sum()*100)))
w15=wt(T15); w5=wt(T5s)
big=w15[w15.sh>=3000].sort_values('sh',ascending=False)
print('\nwallets with >=3000 maker shares in the 15m sample:',len(big),' positive outcome PnL:',int((big.o>0).sum()),' positive v30:',int((big.v>0).sum()),' median outcome %.2f median v30 %.2f'%(big.o.median(),big.v.median()))
j=big.join(w5,rsuffix='_5',how='inner'); j=j[j.sh_5>=1500]
print('  of which also >=1500 shares on 5m same hours:',len(j),' 15m outcome mean(w) %.2f vs 5m %.2f ;  15m v30 %.2f vs 5m %.2f'%(np.average(j.o,weights=j.sh),np.average(j.o_5,weights=j.sh_5),np.average(j.v,weights=j.sh),np.average(j.v_5,weights=j.sh_5)))
print('  wallets better on 15m than 5m (v30):',int((j.v>j.v_5).sum()),'of',len(j),'; (outcome):',int((j.o>j.o_5).sum()),'of',len(j))
# top by profit in the first half of the 15m sample -> second half
st=np.sort(T15.st.unique()); half=st[len(st)//2]
A=wt(T15[T15.st<half]); B=wt(T15[T15.st>=half])
ab=A[A.sh>=1500].join(B[B.sh>=1500],lsuffix='_a',rsuffix='_b',how='inner')
if len(ab)>=6:
    top=ab.sort_values('o_a',ascending=False).head(max(4,len(ab)//5))
    print(f'\n15m selection test: {len(ab)} wallets; top fifth by FIRST-half outcome ({len(top)}): first {np.average(top.o_a,weights=top.sh_a):.2f} -> second {np.average(top.o_b,weights=top.sh_b):.2f} c/sh ; rank corr outcome {ab.o_a.rank().corr(ab.o_b.rank()):.2f}, v30 {ab.v_a.rank().corr(ab.v_b.rank()):.2f}')
# 9-of-9 logic: share of windows in which the maker group profit is the same sign (common factor)
w=T15.assign(a=T15.out*T15['size']).groupby('key')['a'].sum(); print('15m: share of windows with positive market-wide maker outcome PnL: %.2f ; top wallets share of volume: %.2f'%((w>0).mean(), big.sh.head(9).sum()/T15['size'].sum()))
# T_left comparison, centre only, equal time-left buckets
print('\nv30 (all makers, centre 0.2-0.8) at EQUAL time left, 5m vs 15m vs 1h:')
T1=pd.read_pickle(f'{W}/tape_1h.pkl').dropna(subset=['v30'])
for nm,d,dur in [('5m',T5,300),('15m',T15,900),('1h',T1,3600)]:
    d=d.assign(tleft=(d.st+dur-62)-(d.st+d.rel-2)); c=d[(d.price>=.2)&(d.price<=.8)]
    out=[]
    for lo,hi in [(30,120),(120,240),(240,500),(500,1000),(1000,2000),(2000,3600)]:
        g=c[(c.tleft>=lo)&(c.tleft<hi)]
        if g['size'].sum()>3000:
            n,s,v,se=stat(g,'v30'); out.append(f'T[{lo},{hi}) {v:5.2f}({se:4.2f}) sh/win {s/c.key.nunique():6.0f}')
    print(f'  {nm}: '+' | '.join(out))
for nm,d in [('15m',T15),('1h',T1)]:
    c=d[(d.price>=.2)&(d.price<=.8)]
    print(f'\n{nm} centre by depth in tx:'); 
    for lo,hi in [(-1,0.005),(0.005,0.015),(0.015,0.025),(0.025,0.045),(0.045,1)]:
        n,s,v,se=stat(c[(c.depth>=lo)&(c.depth<hi)],'v30'); _,_,o,seo=stat(c[(c.depth>=lo)&(c.depth<hi)],'out'); print(f'   depth [{lo*100:.1f},{hi*100:.1f}) win {n:3d} sh {s:8.0f} v30 {v:5.2f} ({se:4.2f}) outcome {o:5.2f} ({seo:5.2f})')
    print(f'{nm} by edge:')
    for lo,hi in [(-1,-0.02),(-0.02,0),(0,0.01),(0.01,0.02),(0.02,0.03),(0.03,0.05),(0.05,1)]:
        n,s,v,se=stat(c[(c.edge>=lo)&(c.edge<hi)],'v30'); print(f'   edge [{lo*100:.0f},{hi*100:.0f}) sh {s:8.0f} v30 {v:5.2f} ({se:4.2f})')
