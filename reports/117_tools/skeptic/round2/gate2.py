from h import *
import numpy as np
S=samples(); rng=np.random.default_rng(21)
def dd(d,thr=4,gate='G1',cols=('drift30','mm30','out')):
    g=d['gapb']; keep=(g>=thr) if gate=='G1' else (g.abs()>=thr)
    r=[cl_diff(d,keep,c) for c in cols]; k=d[keep]
    return f'kept {k.key.nunique():3d}w {100*k["size"].sum()/d["size"].sum():4.1f}%sh | '+' | '.join(f'{c} {x[0]:+6.2f} (t{x[2]:+4.1f})' for c,x in zip(cols,r))
def wls_cl(d,y,xs):
    d=d.dropna(subset=[y]+xs); X=np.column_stack([np.ones(len(d))]+[d[x].values for x in xs]); w=d['size'].values; Y=d[y].values
    W=np.sqrt(w); b=np.linalg.lstsq(X*W[:,None],Y*W,rcond=None)[0]; r=(Y-X@b)*W; A=np.linalg.pinv((X*W[:,None]).T@(X*W[:,None]))
    cl=pd.factorize(d['key'])[0]; G=cl.max()+1; M=np.zeros((X.shape[1],X.shape[1]))
    sc=np.zeros((G,X.shape[1])); np.add.at(sc,cl,(X*W[:,None])*r[:,None]); M=sc.T@sc*G/(G-1)
    V=A@M@A; se=np.sqrt(np.diag(V)); return b,se,len(d),G
print('### (5) REGIME INTERACTION: G1(4) kept-minus-removed by sigma at window START (tool definition)')
v2=rows[(rows.unit=='v2')&rows.gapb.notna()]
for lab,lo,hi in (('<0.8',0,0.8),('0.8-1.3',0.8,1.3),('1.3-2.3',1.3,2.3),('>=2.3',2.3,99)):
    d=v2[(v2.sig_tool>=lo)&(v2.sig_tool<hi)]; print(f' V2 sigma_start {lab:8s} n_win {d.key.nunique():4d} {dd(d)}')
hon=S['HON2 (v2h+v7)']
for lab,lo,hi in (('1.3-2.3',1.3,2.3),('>=2.3',2.3,99),('1.3-1.9',1.3,1.9),('1.9-2.7',1.9,2.7),('>=2.7',2.7,99)):
    d=hon[(hon.sig_tool>=lo)&(hon.sig_tool<hi)]; print(f' HON2 sigma_start {lab:8s} n_win {d.key.nunique():4d} {dd(d)}')
print(' interaction regressions (WLS by size, cluster by window): y ~ gp + z + gp*z ; gp=clip(gap,0,12) in c ; z=log(sigma_start/1.3)')
for nm,d in (('V2 all',v2),('HON2',hon)):
    d=d.copy(); d['gp']=d['gapb'].clip(lower=0,upper=12); d['z']=np.log(d['sig_tool'].clip(lower=0.3)/1.3); d['gz']=d['gp']*d['z']
    for y in ('drift30','mm30','out'):
        dy=d.copy(); dy[y]=dy[y]*100
        b,se,n,G=wls_cl(dy,y,['gp','z','gz']); print(f'  {nm:7s} {y:8s} n={n:5d} win={G:4d} gp {b[1]:+5.2f} (t{b[1]/se[1]:+4.1f}) | gp*z {b[3]:+5.2f} (t{b[3]/se[3]:+4.1f})')
print('\n### (6) DAY and UNIT holdouts, G1(4) and G2(4)')
hon['day']=pd.to_datetime(hon['start'],unit='s').dt.strftime('%m-%d')
for dday,d in hon.groupby('day'): print(f' HON2 day {dday}: G1 {dd(d)} || G2 {dd(d,gate="G2")}')
for u in ('v2h','v7','v3h','v7e','v7f'):
    d=rows[(rows.unit==u)&rows.gapb.notna()]; print(f' unit {u:4s}: G1 {dd(d)} || G2 {dd(d,gate="G2")}')
print(' plain v2 by day (all regimes), G1(4):')
pos=0; tot=0
for dday,d in v2.groupby('day'):
    g=d['gapb']; keep=g>=4
    if keep.sum()<5 or (~keep).sum()<5: continue
    x=cl_diff(d,keep,'drift30'); y=cl_diff(d,keep,'out'); tot+=1; pos+= x[0]>0
    print(f'   {dday}: {dd(d)}')
print(f'   days with positive drift effect: {pos}/{tot}')
print('\n### (7) PERMUTATIONS preserving window structure: statistic = G1(4) kept-minus-removed')
def stat_fn(g,keep_thr,y,w):
    k=g>=keep_thr
    if k.sum()==0 or (~k).sum()==0: return np.nan
    return 100*((w[k]*y[k]).sum()/w[k].sum()-(w[~k]*y[~k]).sum()/w[~k].sum())
def perms(d,col,R=1000):
    d=d[d[col].notna()].sort_values(['start','t']).reset_index(drop=True)
    w=d['size'].values; y=d[col].values; g=d['gapb'].values; keys=d['key'].values
    wins=pd.unique(keys); idx={k:np.where(keys==k)[0] for k in wins}; G=len(wins)
    obs=stat_fn(g,4,y,w)
    # (i) moderator style: shuffle gap among fills within unit x day
    day=d['day'].values if 'day' in d else pd.to_datetime(d['start'],unit='s').dt.strftime('%m-%d').values; grp=d['unit'].astype(str)+day
    gi=pd.Series(range(len(d))).groupby(grp.values).apply(list).values
    c1=0; nn=0
    for r in range(R):
        gg=g.copy()
        for ix in gi: gg[ix]=rng.permutation(g[ix])
        s=stat_fn(gg,4,y,w); 
        if not np.isnan(s): nn+=1; c1+= abs(s)>=abs(obs)
    # (ii) window-level label shuffle: whole gap vectors reassigned among windows with the same number of fills
    cnt=pd.Series({k:len(v) for k,v in idx.items()}); c2=0; n2=0
    byn={n:list(cnt.index[cnt==n]) for n in cnt.unique()}
    for r in range(R):
        gg=g.copy()
        for n,ks in byn.items():
            perm=rng.permutation(len(ks))
            for a,b in zip(ks,perm): gg[idx[a]]=g[idx[ks[b]]]
        s=stat_fn(gg,4,y,w)
        if not np.isnan(s): n2+=1; c2+= abs(s)>=abs(obs)
    # (iii) circular time shift of gap vectors by k windows (|k|>=12 windows = 1 h), cyclic reuse of the donor window's gaps
    c3=0; n3=0
    for k in range(12,G-12):
        gg=g.copy()
        for gi_,key in enumerate(wins):
            donor=idx[wins[(gi_+k)%G]]; me=idx[key]
            gg[me]=g[donor][np.arange(len(me))%len(donor)]
        s=stat_fn(gg,4,y,w)
        if not np.isnan(s): n3+=1; c3+= abs(s)>=abs(obs)
    return obs,(c1+1)/(nn+1),(c2+1)/(n2+1),(c3+1)/(n3+1),n3
for nm in ('HON2 (v2h+v7)','V2calm','V2hot','LIVE'):
    d=S[nm].copy(); d['day']=pd.to_datetime(d['start'],unit='s').dt.strftime('%m-%d')
    for col in ('drift30','mm30','out'):
        o,p1,p2,p3,n3=perms(d,col,R=600)
        print(f' {nm:14s} {col:8s} obs {o:+6.2f} c | p fill-shuffle(unit x day) {p1:.3f} | p window-label shuffle {p2:.3f} | p circular time-shift (n={n3}) {p3:.3f}')
