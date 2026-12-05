import pickle, numpy as np, pandas as pd, math
from stats import *
from decomp import per_window, qk, wsig, sigma_at
rng=np.random.default_rng(11)
print('###### (A) mechanism test on COMMON windows (98): does pulling earlier remove stale fills AND raise per-share value?')
common=sorted(qk['v7']&qk['v7e']&qk['v7f'])
for u in ('v7','v7e','v7f','v2h'):
    x=F(u); x=x[x['key'].isin(common)&x['v30'].notna()]; sh=x['size'].sum()
    s=x[x['edge']<0]; n=x[x['edge']>=0]
    print(f'{u:4s} shares {sh:6.0f} ({sh/98:4.1f}/win) stale share {s["size"].sum()/sh:4.2f} | v30 stale {100*(s.v30*s["size"]).sum()/s["size"].sum():6.2f} non-stale {100*(n.v30*n["size"]).sum()/n["size"].sum():6.2f} | $ v30 stale {(s.v30*s["size"]).sum():7.2f}  non-stale {(n.v30*n["size"]).sum():7.2f}  total {(x.v30*x["size"]).sum():7.2f}')
print('\n###### (B) toxic-fill bucket: adverse Binance move >= 3 bp in last 2 s (sign by side: U fill adverse = bn2<0 ; D fill adverse = bn2>0)')
for u in ('live','v2','v2h','v7','v7e','v3h'):
    x=F(u); x=x[x['v30'].notna()&x['bn2'].notna()].copy(); x['adv']=np.where(x['side']=='U',-x['bn2'],x['bn2'])
    t=x[x['adv']>=3]; r=x[x['adv']<3]
    a=v30(t); b=v30(r); o=oc(t)
    print(f'{u:4s} toxic: shares {a[2]:6.0f} ({a[2]/x["size"].sum():4.2f}) windows {a[3]:3d} v30 {a[0]:6.2f} (se {a[1]:4.2f}, t {a[4]:5.1f}) outcome {o[0]:6.2f} (se {o[1]:5.2f}) | rest: v30 {b[0]:5.2f} (se {b[1]:4.2f})')
print('  by hot/calm, plain v2 toxic:')
x=F('v2'); x=x[x['v30'].notna()&x['bn2'].notna()].copy(); x['adv']=np.where(x['side']=='U',-x['bn2'],x['bn2'])
for lab,g in (('calm',x[(x.adv>=3)&(x.sig<1.3)]),('hot',x[(x.adv>=3)&(x.sig>=1.3)])): print('   ',fmt(g,lab))
print('\n###### (C) hot-minus-calm for plain v2: block bootstrap by 6-hour blocks (honest uncertainty with autocorrelated regimes)')
ks=sorted(qk['v2']); wsg=np.array([wsig(k) for k in ks]); ok=~np.isnan(wsg); ks=[k for k,o in zip(ks,ok) if o]; wsg=wsg[ok]
X,S,O,So=per_window('v2',ks); st=np.array([int(k.split('-')[1]) for k in ks]); blk=(st//21600)
ub=np.unique(blk); H=wsg>=1.3
def stat(idx_blocks):
    m=np.isin(blk,idx_blocks)  # not resampling with duplicates -> do weights
    return None
bidx={b:np.where(blk==b)[0] for b in ub}
def hc(sel):
    h=np.concatenate([bidx[b][H[bidx[b]]] for b in sel]); c=np.concatenate([bidx[b][~H[bidx[b]]] for b in sel])
    return 100*(X[h].sum()/S[h].sum()-X[c].sum()/S[c].sum()) if len(h) and len(c) and S[h].sum()>0 and S[c].sum()>0 else np.nan
est=hc(ub); bs=np.array([hc(rng.choice(ub,len(ub))) for _ in range(4000)]); bs=bs[~np.isnan(bs)]
print(f'  plain v2: hot-minus-calm = {est:.2f} c/sh ; 6h-block bootstrap se {bs.std():.2f}, 95% CI [{np.percentile(bs,2.5):.2f},{np.percentile(bs,97.5):.2f}], blocks={len(ub)}')
# outcome-based (model-free) same contrast
def hco(sel):
    h=np.concatenate([bidx[b][H[bidx[b]]] for b in sel]); c=np.concatenate([bidx[b][~H[bidx[b]]] for b in sel])
    return 100*(O[h].sum()/So[h].sum()-O[c].sum()/So[c].sum()) if len(h) and len(c) and So[h].sum()>0 and So[c].sum()>0 else np.nan
bo=np.array([hco(rng.choice(ub,len(ub))) for _ in range(4000)]); bo=bo[~np.isnan(bo)]
print(f'  outcome-based hot-minus-calm = {hco(ub):.2f} c/sh ; block-bootstrap se {bo.std():.2f}, CI [{np.percentile(bo,2.5):.2f},{np.percentile(bo,97.5):.2f}]')
# only calm WEEK (26 Nov-3 Dec 19:54): hot windows inside the calm week vs calm windows (replication of the regime effect w/o the hot days)
wk=st<1796327640
print('  calm-week only: hot windows',int((H&wk).sum()),'v30 %.2f c/sh (%.0f sh) | calm windows %d v30 %.2f c/sh'%(100*X[H&wk].sum()/S[H&wk].sum(),S[H&wk].sum(),int((~H&wk).sum()),100*X[~H&wk].sum()/S[~H&wk].sum()))
print('\n###### (D) honest regime model: honest = plain - haircut(regime); numbers')
print('   plain calm 1.14 | plain hot 4.92 (all 26 Nov-4 Dec)  ; haircut hot (v2h-v2 same win) -4.25 se 1.2 ; haircut calm (live-v2 same win) -1.91 se 1.2 (live all-calm vs plain all-calm: -1.63-1.14=-2.77)')
print('   => predicted honest calm = %.2f..%.2f ; honest hot = %.2f (observed v2h +1.18, v7 +1.37)'%(1.14-2.77,1.14-1.91,4.92-4.25))
