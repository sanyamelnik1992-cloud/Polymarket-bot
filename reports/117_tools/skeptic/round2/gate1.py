from h import *
S=samples()
print('### (1) replicate moderator (tool-style join, gap in cents), kept MINUS removed, window-clustered; kept-level mm/out in brackets')
def tab(d,thr,gate,cols=('mm30','out','full')):
    g=d['gapb']; keep=(g>=thr) if gate=='G1' else (g.abs()>=thr)
    s=[cl_diff(d,keep,c) for c in cols]; k=d[keep]
    km=cl_mean(k,'mm30'); ko=cl_mean(k,'out')
    return f'kept {100*k["size"].sum()/d["size"].sum():4.1f}% sh {k.key.nunique():4d}w | ' + ' | '.join(f'{c} {x[0]:+6.2f} (t{x[2]:5.1f})' for c,x in zip(cols,s)) + f' | kept lvl mm {km[0]:+5.2f} out {ko[0]:+5.2f}'
for n,d in S.items():
    for gate in ('G1','G2'): print(f' {n:14s} {gate}(4) {tab(d,4,gate)}')
print('\n### (2) book sanity inside the kept set: share of fills with a crossed book or spread>=10c; and the gate re-run on CLEAN books only')
for n,d in S.items():
    bad=(d['crossed']==True)|(d['spread_c']>=10)
    for gate in ('G1','G2'):
        g=d['gapb']; keep=(g>=4) if gate=='G1' else (g.abs()>=4)
        print(f' {n:14s} {gate} bad-book share: kept {bad[keep].mean():5.3f} removed {bad[~keep].mean():5.3f} | CLEAN only -> {tab(d[~bad],4,gate)}')
print('\n### (3) wedge decomposition (model-free) kept vs removed: mm0 = mid at match - price ; drift = mid(t+30) - mid(match) ; resid = settle payoff - mid(t+30)')
for n in ('HON2 (v2h+v7)','V2calm','V2hot','LIVE'):
    d=S[n].copy(); d['resid']=d['out']-d['mm30']
    for gate in ('G1','G2'):
        g=d['gapb']; keep=(g>=4) if gate=='G1' else (g.abs()>=4)
        parts=[]
        for c in ('mm0','drift30','mm30','resid','out'):
            x=cl_diff(d,keep,c); km=cl_mean(d[keep],c); rm=cl_mean(d[~keep],c)
            parts.append(f'{c}: K {km[0]:+5.2f} R {rm[0]:+5.2f} diff {x[0]:+5.2f} (t{x[2]:4.1f})')
        print(f' {n:14s} {gate} '+' | '.join(parts))
print('\n### (4) THRESHOLD CURVE kept-minus-removed (t), thresholds 0..8 c, pooled samples')
for n in ('HON2 (v2h+v7)','HONall','V2calm','V2hot','LIVE'):
    d=S[n]
    for gate in ('G1','G2'):
        out=[]
        for thr in (0,1,2,3,4,5,6,8):
            g=d['gapb']; keep=(g>=thr) if gate=='G1' else (g.abs()>=thr)
            a=cl_diff(d,keep,'mm30'); b=cl_diff(d,keep,'out'); sh=100*d.loc[keep,'size'].sum()/d['size'].sum()
            out.append(f'{thr}:{a[0]:+5.1f}({a[2]:+4.1f})/{b[0]:+5.1f}({b[2]:+4.1f})[{sh:2.0f}%]')
        print(f' {n:14s} {gate} mm/out diff (t) [kept share]: '+'  '.join(out))
