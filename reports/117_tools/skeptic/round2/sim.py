from h import *
import pickle, numpy as np
rng=np.random.default_rng(5)
qw=pickle.load(open('qwin.pkl','rb'))
print('### (A) STRICT join sensitivity (quote at or before the MATCH time) for HON2 G1(4)/G2(4): drift30, mm30, out kept-minus-removed')
d=rows[rows.unit.isin(['v2h','v7'])]
for lab,col in (('tool join','gap_tool'),('strict join','gap_strict')):
    x=d[d[col].notna()]; 
    for gate,thr in (('G1',4),('G2',4)):
        g=x[col]; keep=(g>=thr) if gate=='G1' else (g.abs()>=thr)
        r=[cl_diff(x,keep,c) for c in ('drift30','mm30','out')]
        print(f' {lab:12s} {gate}: kept {100*x.loc[keep,"size"].sum()/x["size"].sum():4.1f}%sh '+' | '.join(f'{c} {a[0]:+5.2f} (t{a[2]:+4.1f})' for c,a in zip(('drift30','mm30','out'),r)))
print('\n### (B) hot baselines (c/sh, window-clustered): model mark (full) vs market mark (mm30) vs outcome')
for nm,uu in (('v2h',['v2h']),('v7',['v7']),('HON2',['v2h','v7']),('v3h',['v3h']),('v7e',['v7e']),('v7f',['v7f']),('LIVE',['live']),('v2 hot',['v2'])):
    x=rows[rows.unit.isin(uu)]
    if nm=='v2 hot': x=x[x.hot==True]
    f=cl_mean(x,'full'); m=cl_mean(x,'mm30'); o=cl_mean(x,'out')
    x2=x[x.mm30.notna()]; dfm=x2.assign(dd=x2['full']-x2['mm30']); z=cl_mean(dfm,'dd')
    print(f' {nm:7s} win {f[2]:4d} sh {f[3]:6.0f} | full {f[0]:+5.2f} (se {f[1]:4.2f}) | mid {m[0]:+5.2f} (se {m[1]:4.2f}) | out {o[0]:+5.2f} (se {o[1]:4.2f}) | full-mid {z[0]:+5.2f} (se {z[1]:4.2f}, t {z[0]/z[1] if z[1] else float("nan"):+4.1f})')
print('\n### (C) operating characteristics of the verdict decision logic: tool as written (re-run every ~72 hot windows = daily at 29% hot) vs single pre-registered looks at 500 / 1000')
keys=sorted(k for k,(a,b) in qw['v2h'].items() if a is not None and a>=1.3)
d=rows[rows.unit=='v2h']
def arr(col):
    x=d[d[col].notna()]; X=(x['size']*x[col]).groupby(x['key']).sum().reindex(keys).fillna(0).values; S=x['size'].groupby(x['key']).sum().reindex(keys).fillna(0).values; return X,S
Xf,Sf=arr('full'); Xm,Sm=arr('mm30'); Xo,So=arr('out'); n0=len(keys)
def decide(N,Xf_,Sf_,Xm_,Sm_,Xo_,So_,par):
    est=Xf_.sum()/Sf_.sum()*100; m=Xf_.sum()/Sf_.sum(); g=Xf_-m*Sf_; se=100*math.sqrt((g**2).sum())/Sf_.sum(); t=est/se if se>0 else 0
    out=Xo_.sum()/So_.sum()*100; mid=Xm_.sum()/Sm_.sum()*100
    h=[(Xf_[par==k].sum()/max(Sf_[par==k].sum(),1e-9)) for k in (0,1)]
    side=(out>0 and mid>=0 and h[0]>0 and h[1]>0 and t>=2)
    if N<500: return None
    if N<1000:
        if est<0.2: return 'KILL'
        if est>=1.5 and side: return 'PASS'
        return None
    if est<0.5: return 'KILL'
    if est>=1.2 and side: return 'PASS'
    return 'CLOSED'
def sim(mu,mode,R=1500):
    res={'PASS':0,'KILL':0,'CLOSED':0,'NONE':0}
    for _ in range(R):
        L=1500; j=rng.integers(0,n0,L)
        # shift each metric so its per-share mean = mu
        def sh(X,S): return X+(mu/100-X.sum()/S.sum())*S
        xf,sf=sh(Xf,Sf)[j],Sf[j]; xm,sm=sh(Xm,Sm)[j],Sm[j]; xo,so=sh(Xo,So)[j],So[j]; par=np.arange(L)%2
        Ns=list(range(72,L+1,72)) if mode=='monitor' else [500,1000]
        out='NONE'
        for N in Ns:
            r=decide(N,xf[:N],sf[:N],xm[:N],sm[:N],xo[:N],so[:N],par[:N])
            if r: out=r; break
        res[out]+=1
    return {k:round(v/R,3) for k,v in res.items()}
for mu in (-1.6,0,0.5,1.0,1.5,2.0,3.0):
    a=sim(mu,'monitor'); b=sim(mu,'single')
    print(f' true edge {mu:+4.1f} c/sh (all three marks equal): TOOL monitored -> {a} | single looks -> {b}')
print('\n### (D) $20 real probe, paired with the paper twin: simulated on resampled v2h hot windows (mid-marked $) + haircut h c/sh + paired noise')
cmn=sorted(set(qw['live'])&set(qw['v2']))
def pw(u,col,keys_):
    x=rows[(rows.unit==u)&rows[col].notna()&rows.key.isin(keys_)]; return (x['size']*x[col]).groupby(x['key']).sum().reindex(keys_).fillna(0).values,x['size'].groupby(x['key']).sum().reindex(keys_).fillna(0).values
Xl,Sl=pw('live','full',cmn); Xv,Sv=pw('v2','full',cmn); gapw=Xl-Xv
sd_gap=gapw.std(ddof=1); Sbar=Sl.mean()
print(f' live-vs-plain paired gap per window ($): mean {gapw.mean():+.3f} sd {sd_gap:.2f} (n={len(cmn)} windows, live shares/window {Sbar:.1f}) => se of gap in c/sh after N windows = {100*sd_gap/(Sbar*math.sqrt(1)):.0f}/sqrt(N)')
Xp,Sp=arr('mm30')
for h in (0.0,1.5,3.6):
    for N_end in (100,200,300):
        hit=0; stops=[]; ests=[]
        for _ in range(2000):
            j=rng.integers(0,n0,N_end); Sw=Sp[j]; paper=Xp[j]
            gap=rng.normal(-h/100*Sw, sd_gap*np.sqrt(np.maximum(Sw,0.5)/Sbar)) # noise scaled with shares
            live=paper+gap; cum=np.cumsum(live); stop=np.argmax(cum<=-20) if (cum<=-20).any() else N_end
            hit+= (cum<=-20).any(); stops.append(stop+1 if (cum<=-20).any() else N_end)
            n=stops[-1]; ests.append(gap[:n].sum()/max(Sw[:n].sum(),1e-9)*100)
        se_n=100*sd_gap/(Sbar*math.sqrt(np.median(stops)))
        ests=np.array(ests); print(f' true haircut {h:3.1f} c/sh, probe length cap {N_end:3d} windows: P(hit -$20 marked cap) {hit/2000:.2f}, median windows used {int(np.median(stops))}, se of paired gap {se_n:4.1f} c/sh, mean est {ests.mean():+.1f}; P(est < -1.64*se) {np.mean(ests< -1.64*se_n):.2f}')
