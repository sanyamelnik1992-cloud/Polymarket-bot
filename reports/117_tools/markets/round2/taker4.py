"""Round 2 MARKETS part 4: race model for the taker. A FAK order with limit = ask + L fills only if the mid has not moved more than L by the time it matches (~0.6 s after the sample)."""
import numpy as np, pandas as pd
F=pd.read_pickle('fv_feat2.pkl')
def entries(df,x,maxsp=2.0):
    d=df[(df.gap>=x)&(df.hsf<=maxsp/2)].sort_values(['unit','key','t']); return d.groupby(['unit','key']).head(1)
Z=F[(F.unit=='v2')&(F.rel>=100)&(F.rel<200)]
D=F[F.unit.isin(['v7','v7e','v7f','v2h','v3h'])&(F.rel>=30)&(F.rel<200)&(F.t>1796385600)]
print('=== 1. DENSE windows (3-4 Dec; mid known at +0.5 / +1 s): entries split by how much the book moved in the first second; d0.6 = interpolated move at 0.6 s')
for x in (6,12):
    e=entries(D,x); e=e.dropna(subset=['d0.5','d1']).copy(); e['d06']=e['d0.5']+0.2*(e['d1']-e['d0.5']); e['c1']=e['d1']/e.gap
    print(f' x={x}: entries with both marks {len(e)} (windows {e.key.nunique()}), mean d0.6 {e.d06.mean():.2f} c, d5 {e.d5.mean():.2f}')
    for lo,hi,nm in [(-9,0.1,'book moved <=10 % of gap in 1 s'),(0.1,0.4,'10-40 %'),(0.4,9,'> 40 %')]:
        g=e[(e.c1>lo)&(e.c1<=hi)]
        if len(g)<8: print('   ',nm,len(g)); continue
        nv=g.oc-g.hsf-g.fee; print(f'    {nm:34s} n {len(g):3d} oc {g.oc.mean():6.2f} NET {nv.mean():6.2f} (se {nv.std()/np.sqrt(len(g)):4.2f}) d5 {g.d5.mean():5.2f}')
    for L in (0.5,1.0,2.0):
        f=e[e.d06<=L]; nv=f.oc-f.hsf-f.fee-f.d06.clip(lower=0)
        print(f'    FAK limit ask+{L} c: filled {len(f)}/{len(e)} ({100*len(f)/len(e):.0f} %)  NET per filled share {nv.mean():6.2f} (se {nv.std()/np.sqrt(max(len(f),2)):4.2f})  | NET per ATTEMPT (non-fill = 0) {nv.sum()/len(e):6.2f}')
k=(lambda e: (e['d0.5']+0.2*(e['d1']-e['d0.5'])).mean()/e.d5.mean())(entries(D,6).dropna(subset=['d0.5','d1','d5']))
print(f'\n closing profile from the dense entries: mean d0.6 / mean d5 = {k:.2f}')
print('\n=== 2. v2 entries (1,668 windows at x=6; 569 at x=12) with the race model: d0.6 = k * d5 (k from the dense data and 0.5/1.5 x), fill if d0.6 <= L')
for x in (6,12):
    e=entries(Z,x).dropna(subset=['d5']).copy()
    for kk in (0.5*k,k,1.5*k):
        e['d06']=kk*e.d5
        out=[]
        for L in (0.5,1.0,2.0):
            f=e[e.d06<=L]; nv=f.oc-f.hsf-f.fee-f.d06.clip(lower=0)
            out.append(f'L={L}: fill {100*len(f)/len(e):3.0f}% NET/filled {nv.mean():6.2f} (t {nv.mean()/(nv.std()/np.sqrt(max(len(f),2))):5.2f}) per attempt {nv.sum()/len(e):5.2f}')
        print(f' x={x} k={kk:.2f}: '+' | '.join(out))
print('\n=== 3. what the maker avoids: same v2 entries, the value of a RESTING bid placed 4 c below the mid BEFORE the gap, filled only when the market comes to it (c5<=0.1 group: book did not rise)')
for x in (6,):
    e=entries(Z,x).copy(); e['c5']=e.d5/e.gap
    g=e[e.c5<=0.1]
    for depth in (3,4,5):
        print(f' x={x} depth {depth} c: in the stale-book group the outcome gain vs mid is {g.oc.mean():5.2f} c, so a bid {depth} c below the mid earns {g.oc.mean()+depth:5.2f} c per share (no fee, no spread) IF it is filled there; n {len(g)}')
