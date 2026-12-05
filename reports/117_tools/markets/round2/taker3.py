"""Round 2 MARKETS part 3: delay/race brackets for the taker entries, paired v2-vs-live windows, permutation placebo, price level, sizing."""
import numpy as np, pandas as pd, json
F=pd.read_pickle('fv_feat2.pkl')
F['day']=pd.to_datetime(F.t,unit='s').dt.strftime('%m-%d')
def entries(df,x,maxsp=2.0,unit=None):
    d=df[(df.gap>=x)&(df.hsf<=maxsp/2)].sort_values(['unit','key','t']); return d.groupby(['unit','key']).head(1)
def net(e,slip=0.0): return e.oc-e.hsf-e.fee-slip
def line(lbl,e,slip=0.0):
    if len(e)<12: print(f'  {lbl:40s} n {len(e):4d}'); return
    v=net(e,slip); m=v.mean(); se=v.std()/np.sqrt(len(v)); print(f'  {lbl:40s} n {len(e):4d} gap {e.gap.mean():5.1f} oc {e.oc.mean():6.2f}  NET {m:6.2f} (se {se:4.2f}, t {m/se:5.2f})')
Z=F[(F.unit=='v2')&(F.rel>=100)&(F.rel<200)]
print('=== 1. DELAY: closing of the entries (first sample with gap>=x) at 0.5/1/2 s in the dense 3-4 Dec windows (all units, one entry per unit-window)')
D=F[F.unit.isin(['v7','v7e','v7f','v2h','v3h'])&(F.rel>=30)&(F.rel<200)&(F.t>1796385600)]
for x in (6,8,12):
    e=entries(D,x)
    print(f'  x={x}: n {len(e)} windows {e.key.nunique()} | gap {e.gap.mean():5.1f} | mid gain of the token after 0.5 s {e["d0.5"].mean():5.2f} (n {e["d0.5"].notna().sum()}), 1 s {e["d1"].mean():5.2f} ({e["d1"].notna().sum()}), 2 s {e["d2"].mean():5.2f} ({e["d2"].notna().sum()}), 5 s {e["d5"].mean():5.2f}, 30 s {e["d30"].mean():5.2f}  | outcome gain {e.oc.mean():5.2f}')
print('\n=== 2. FILL-CONDITIONAL bracket (v2, x=6 and x=12, rel 100-200): a taker is filled at the old ask only if the book has not already moved; split entries by how far the mid moved toward fair within 5 s (c5 = d5/gap)')
for x in (6,12):
    e=entries(Z,x); e=e.assign(c5=e.d5/e.gap)
    print(f' x={x}: all n {len(e)}')
    for lo,hi,nm in [(-9,0.1,'book did NOT move (c5<=0.1)'),(0.1,0.4,'moved 10-40 %'),(0.4,9,'moved > 40 % (race lost)')]:
        g=e[(e.c5>lo)&(e.c5<=hi)]; line(f'   {nm}',g)
    g=e[e.c5<=0.4]; line('   fills if closing <= 40 % (A+B)',g)
print('\n=== 3. PAIRED: v2 entries on the windows that the live unit sampled, vs live unit entries (same market, same fair feed; fv analysis is execution-free)')
kl=set(F[F.unit=='live'].key)
for x in (6,8):
    line(f'v2 on live windows x={x}',entries(Z[Z.key.isin(kl)],x)); line(f'live (same windows) x={x}',entries(F[(F.unit=='live')&(F.rel>=100)&(F.rel<200)],x))
    line(f'v2 on all OTHER windows x={x}',entries(Z[~Z.key.isin(kl)],x))
print('\n=== 4. PERMUTATION PLACEBO (v2, rel 100-200): shuffle the signed gap among samples of the same day x 20-s rel bucket, 300 shuffles; constant half-spread 0.5; NET of the first-crossing entry')
rng=np.random.default_rng(7)
Z=Z.dropna(subset=['ocU']).copy(); Z['rb']=(Z.rel//20).astype(int); Z['strat']=Z.day+'_'+Z.rb.astype(str)
idx_by=Z.groupby('strat').indices; gU=Z.gapU.values; ocU=Z.ocU.values; mid=Z.mid.values; keys=Z.key.values; order_t=Z.t.values
def run(gv,x):
    tok=np.where(gv>=0,1,-1); gap=np.abs(gv); sign=tok
    oc=ocU*sign; m=np.where(tok==1,mid,1-mid); fe=100*0.05*(m+0.005)*(1-(m+0.005)); nv=oc-0.5-fe
    d=pd.DataFrame(dict(key=keys,t=order_t,gap=gap,nv=nv)); d=d[d.gap>=x].sort_values(['key','t']).groupby('key').head(1)
    return d.nv.mean(),len(d)
for x in (6,8,12):
    real,n=run(gU,x); sims=[]
    for _ in range(300):
        gp=gU.copy()
        for ix in idx_by.values(): gp[ix]=gU[rng.permutation(ix)]
        sims.append(run(gp,x)[0])
    sims=np.array(sims); print(f'  x={x}: real NET {real:5.2f} (n {n}) | placebo mean {sims.mean():5.2f} sd {sims.std():4.2f} | p(placebo >= real) = {(sims>=real).mean():.3f}')
print('\n=== 5. x=12 and x=6: side, price level, regime (v2)')
for x in (6,12):
    e=entries(Z,x)
    for nm,g in (('Up token',e[e.tok=='U']),('Down token',e[e.tok=='D']),('ask<0.30',e[e.ask<0.30]),('ask 0.30-0.45',e[(e.ask>=0.30)&(e.ask<0.45)]),('ask>=0.45',e[e.ask>=0.45]),('calm',e[e.reg=='calm']),('hot',e[e.reg=='hot'])): line(f'x={x} {nm}',g)
print('\n=== 6. SIZING (x=6, 5 shares, v2 days): entries/day, sd per entry, windows needed')
e=entries(Z,6); nd=e.day.nunique(); v=net(e); print(f'  entries/day {len(e)/nd:5.0f}  mean net {v.mean():5.2f} c  sd per entry {v.std():5.1f} c -> per day at 5 sh: ${len(e)/nd*5*v.mean()/100:5.1f} +- ${np.sqrt(len(e)/nd)*5*v.std()/100:4.1f}')
for tgt in (1.0,1.5,2.6):
    print(f'  windows needed for t=2.5 at a true net of +{tgt} c: {int((2.5*v.std()/tgt)**2)}  (= {int((2.5*v.std()/tgt)**2/185)} days of ~185 entries/day)')
