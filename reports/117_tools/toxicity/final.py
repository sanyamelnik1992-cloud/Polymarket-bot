import sys; sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import *
df = load()
base = df[df['v30'].notna()].copy(); base['hon'] = base['unit'].isin(HON)
for c in ['v30','mo30','pnl_out_ps','mm30','edge']: base[c+'c'] = base[c]*100
base['qgap'] = (base['qp'] - (base['bb']+base['ba'])/2)*100; base['aq'] = base['qgap'].abs()
base['qgp'] = base['qgap'].clip(lower=0, upper=12)
base['z2'] = base['bn2']/(base['sigma']*np.sqrt(2)); base['stale'] = (base['edge']<0)*1.0
base['pr2'] = (base['price']-0.5)**2; base['adist'] = (base['p']-0.5).abs()
base['inv_add'] = ((base['hist_same']>0.011))*1.0; base['inv_opp'] = ((base['hist_same']<=0.011)&(base['hist_opp']>0.011))*1.0
base['sig_c'] = base['sigma']
hon = base[base['hon']]; v2c = base[(base['unit']=='maker-v2') & (~base['hot'])]; live = base[base['unit']=='maker-live']; v2h_ = base[(base['unit']=='maker-v2') & (base['hot'])]
print('=== 1. does the qgap slope survive controls? WLS v30c ~ qgp + controls; cluster-robust by window')
for n, d in [('HON', hon), ('V2calm', v2c), ('V2hot', v2h_), ('LIVE', live)]:
    d = d.copy(); d['relc'] = d['rel']/100
    r, N, G = wls_cl(d, 'v30c', ['qgp', 'price', 'pr2', 'adist', 'relc', 'inv_add', 'inv_opp'])
    r0, _, _ = wls_cl(d, 'v30c', ['qgp'])
    print(f'   {n:7s} n={N:5d} win={G:4d} | qgp slope alone {r0["qgp"][0]:5.2f} (t {r0["qgp"][2]:4.1f}) -> with controls {r["qgp"][0]:5.2f} (t {r["qgp"][2]:4.1f}) | price {r["price"][2]:4.1f} price2 {r["pr2"][2]:4.1f} |p-.5| {r["adist"][2]:4.1f} rel {r["relc"][2]:4.1f} add {r["inv_add"][2]:4.1f} opp {r["inv_opp"][2]:4.1f}')
print('\n=== 2. adverse flow in sigma units, per unit: share of shares with z2<-1 and their v30 vs the rest (fill-time diagnostic)')
for u in ['maker-live','maker-v2','maker-v2h','maker-v3h','maker-v7','maker-v7e','maker-v7f']:
    d = base[base['unit']==u]; m = d['z2'] < -1
    a, b = d[m], d[~m]
    if len(a) < 5: print(f'   {u:11s} z2<-1: {100*a["size"].sum()/d["size"].sum():4.1f}% of shares (n tiny)'); continue
    ma, sa, _, Wa = cl_mean(a, 'v30c'); mb, sb, _, Wb = cl_mean(b, 'v30c'); oa, _, _, _ = cl_mean(a, 'pnl_out_psc'); ob, _, _, _ = cl_mean(b, 'pnl_out_psc')
    print(f'   {u:11s} z2<-1: {100*Wa/(Wa+Wb):4.1f}% of shares | v30 {ma:6.2f} (se {sa:4.2f}) out {oa:6.2f} | rest v30 {mb:6.2f} out {ob:6.2f} | total v30 $ in z2<-1 set {Wa*ma/100:7.2f}')
print('   (pull trigger in the configs = 2.5 sigma*sqrt(2) = |z2| >= 2.5; fills are already toxic from z2 <= -1)')
# ---- $/day conversions
def hours(d): return (d['t'].max() - d['t'].min())/3600
H = {'HON3 (v2h,v3h,v7; 25.2 h each)': (base[base['unit'].isin(['maker-v2h','maker-v3h','maker-v7'])], 3*25.2),
     'HON-ladder-e/f (v7e,v7f; 8.7 h each)': (base[base['unit'].isin(['maker-v7e','maker-v7f'])], 2*8.7),
     'LIVE (21.0 h)': (live, 21.0), 'V2calm (plain, calm)': (v2c, hours(v2c)), 'V2hot (plain, 3-4 Dec)': (v2h_, hours(v2h_))}
cands = [('none', None),
         ('a1 rel>120 removed', lambda d: d['rel']>120), ('a1 rel>150 removed', lambda d: d['rel']>150), ('a1 rel>180 removed', lambda d: d['rel']>180),
         ('d1 |price-.5|>.25 removed', lambda d: (d['price']-0.5).abs()>0.25), ('b1 add-same removed', lambda d: d['hist_same']>0.011),
         ('q1 q>200 removed', lambda d: d['q']>200), ('q2 qage>5s removed', lambda d: d['qage']>5),
         ('G1(4) keep qgap>=4', lambda d: d['qgap']<4), ('G2(4) keep |qgap|>=4', lambda d: d['aq']<4),
         ('[fill-time] z2<-1 removed', lambda d: d['z2']<-1), ('[fill-time] edge<0 removed', lambda d: d['edge']<0), ('[fill-time] bn2<-1.5bp removed', lambda d: d['bn2']<-1.5)]
print('\n=== 3. $/day (sum of size*value; per unit-day, i.e. divided by number of units; 5-share rungs): baseline vs gated.  v30 = value30, out = settle outcome')
for hn, (d, hh) in H.items():
    nu = d['unit'].nunique(); scale = 24.0/hh   # hh already total unit-hours
    print(f'--- {hn}: units {nu}, shares/unit-day {d["size"].sum()*scale:6.0f}')
    b30 = (d['size']*d['v30']).sum(); bo = (d['pnl_out']).sum()
    for nm, f in cands:
        if f is None:
            print(f'   {nm:32s} kept shares 100% | v30 $/unit-day {b30*scale:7.2f} | out $/unit-day {bo*scale:7.2f}'); continue
        rem = f(d).fillna(False); k = d[~rem]
        k30 = (k['size']*k['v30']).sum(); ko = k['pnl_out'].sum()
        print(f'   {nm:32s} kept shares {100*k["size"].sum()/d["size"].sum():5.1f}% | v30 $/unit-day {k30*scale:7.2f} (delta {(k30-b30)*scale:+7.2f}) | out $/unit-day {ko*scale:7.2f} (delta {(ko-bo)*scale:+7.2f})')
