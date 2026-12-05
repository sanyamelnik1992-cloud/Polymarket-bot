import numpy as np, pandas as pd, warnings; warnings.filterwarnings('ignore')
W='/private/tmp/claude-501/s/439239089489/scratchpad/debate/markets/work'
D={k:pd.read_pickle(f'{W}/tape_{k}.pkl') for k in ['5m','15m','1h','4h']}; DUR={'5m':300,'15m':900,'1h':3600,'4h':14400}
def stat(d,val='v30'):
    d=d.dropna(subset=[val]); s=d['size'].sum()
    if s==0: return (0,0,np.nan,np.nan)
    m=(d[val]*d['size']).sum()/s; g=d.assign(a=d[val]*d['size']).groupby('key').agg(a=('a','sum'),s=('size','sum')); se=np.sqrt(((g['a']-m*g['s'])**2).sum())/s
    return (g.shape[0],s,100*m,100*se)
print('PRODUCT SUMMARY (all makers; v30 / outcome c per share; clustered by window)')
for k,d in D.items():
    d=d.dropna(subset=['v30']); n,s,v,se=stat(d,'v30'); _,_,o,seo=stat(d,'out'); dur=DUR[k]
    neg=d[d.edge<0]; sn=neg['size'].sum()/d['size'].sum(); vn=stat(neg,'v30')[2]
    pos=d[(d.edge>=0.01)]; vp=stat(pos,'v30')[2]
    print(f'{k:4s} windows {n:3d} maker sh/window {s/n:7.0f}  maker $/window {(d["size"]*d["price"]).sum()/n:7.0f} -> $/s {(d["size"]*d["price"]).sum()/n/dur:6.2f} | v30 {v:5.2f} ({se:4.2f}) outcome {o:5.2f} ({seo:5.2f}) | stale share {100*sn:4.1f}% at v30 {vn:5.2f} | edge>=1c fills v30 {vp:5.2f}')
print('\nHOLDOUT for 15m early part (time left 240-1000 s, centre 0.2-0.8): alternate windows and by day; and 5m T 30-240')
for k,lo,hi in [('15m',240,1000),('5m',30,240),('1h',1000,3600)]:
    d=D[k].dropna(subset=['v30']); d=d.assign(tleft=(d.st+DUR[k]-62)-(d.st+d.rel-2)); c=d[(d.price>=.2)&(d.price<=.8)&(d.tleft>=lo)&(d.tleft<hi)]
    ws=np.sort(c.st.unique()); odd=set(ws[::2]); day=((c.st-1796083200)//86400)
    out=[f'{k} T[{lo},{hi}) all: v30 %.2f (%.2f) sh %d win %d'%(stat(c)[2],stat(c)[3],stat(c)[1],stat(c)[0])]
    out.append('even/odd windows: %.2f (%.2f) | %.2f (%.2f)'%(*stat(c[c.st.isin(odd)])[2:], *stat(c[~c.st.isin(odd)])[2:]))
    out.append('by day: '+' | '.join('d%d %.2f (%.2f)'%(dd,*stat(c[day==dd])[2:]) for dd in sorted(day.unique())))
    out.append('outcome %.2f (%.2f)'%stat(c,'out')[2:])
    print('  '+' ; '.join(out))
print('\nmarket-wide maker v30 difference 15m minus 5m, SAME quarter-hours (alternating cluster bootstrap by 15m window):')
T15=D['15m'].dropna(subset=['v30']); T5=D['5m'].dropna(subset=['v30'])
T5['q']=(T5.st//900)*900; ks=set(T15.st.unique()); T5q=T5[T5.q.isin(ks)]
rng=np.random.default_rng(1); qs=np.array(sorted(ks&set(T5q.q.unique())))
g15=T15.assign(a=T15.v30*T15['size']).groupby('st').agg(a=('a','sum'),s=('size','sum')); g5=T5q.assign(a=T5q.v30*T5q['size']).groupby('q').agg(a=('a','sum'),s=('size','sum'))
diffs=[]
for _ in range(2000):
    pick=rng.choice(qs,len(qs)); 
    a15=g15.loc[pick]; a5=g5.loc[pick]
    diffs.append(100*(a15.a.sum()/a15.s.sum()-a5.a.sum()/a5.s.sum()))
print('  quarter-hours %d: diff mean %.2f c/sh, 95%% CI [%.2f, %.2f]'%(len(qs),np.mean(diffs),np.percentile(diffs,2.5),np.percentile(diffs,97.5)))
