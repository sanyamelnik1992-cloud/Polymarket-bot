import sys; sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import *
df = load()
base = df[df['v30'].notna()].copy(); base['hon'] = base['unit'].isin(HON)
for c in ['v30','mo30','pnl_out_ps','mm30','edge']: base[c+'c'] = base[c]*100
base['qgap'] = (base['qp'] - (base['bb']+base['ba'])/2)*100
base['aq'] = base['qgap'].abs()
base['stale'] = (base['edge']<0)*1.0
base['qgp'] = base['qgap'].clip(lower=0, upper=12); base['aqc'] = base['aq'].clip(upper=12)
hon = base[base['hon']]; v2c = base[(base['unit']=='maker-v2') & (~base['hot'])]; live = base[base['unit']=='maker-live']; v2h_ = base[(base['unit']=='maker-v2') & (base['hot'])]
S = {'HON': hon, 'HON-even': hon[hon['wpar']==0], 'HON-odd': hon[hon['wpar']==1], 'HON-3Dec': hon[hon['day']=='12-03'], 'HON-4Dec': hon[hon['day']=='12-04'],
     'V2calm': v2c, 'V2calm-even': v2c[v2c['wpar']==0], 'V2calm-odd': v2c[v2c['wpar']==1], 'LIVE': live, 'V2hot': v2h_}
def evalgate(d, rem):
    R, K = d[rem.reindex(d.index).fillna(False)], d[~rem.reindex(d.index).fillna(False)]
    if len(R) < 5 or len(K) < 5: return None
    rv, rse, _, Wr = cl_mean(R, 'v30c'); ro, rose, _, _ = cl_mean(R, 'pnl_out_psc'); kv, kse, _, Wk = cl_mean(K, 'v30c'); ko, kose, _, _ = cl_mean(K, 'pnl_out_psc')
    av, ase, _, Wa = cl_mean(d, 'v30c'); ao, _, _, _ = cl_mean(d, 'pnl_out_psc'); rm, rmse, _, _ = cl_mean(R, 'mm30c'); km, kmse, _, _ = cl_mean(K, 'mm30c')
    return dict(keptsh=100*Wk/Wa, rv=rv, rt=rv/rse, kv=kv, kt=kv/kse, av=av, ro=ro, rot=ro/rose, ko=ko, ao=ao, rm=rm, km=km, gainv=-(Wr*rv/100)/Wa*1000, gaino=-(Wr*ro/100)/Wa*1000, nw=K['win'].nunique())
variants = []
for x in (2, 3, 4, 5, 6):
    variants.append((f'G1 keep qgap>={x}', lambda d, x=x: d['qgap'] < x))
for x in (2, 3, 4, 5, 6):
    variants.append((f'G2 keep |qgap|>={x}', lambda d, x=x: d['aq'] < x))
print('=== %d variants.  For each: kept = fills the gate would still take; removed v30 negative = gate adds value.  gain = $ per 1000 ORIGINAL shares (-sum removed value)' % len(variants))
for name, f in variants:
    print('\n' + name)
    for sn, d in S.items():
        r = evalgate(d, f(d))
        if r is None: print(f'   {sn:12s} -'); continue
        print(f'   {sn:12s} kept {r["keptsh"]:5.1f}% sh (win {r["nw"]:3d}) | KEPT v30 {r["kv"]:6.2f} (t {r["kt"]:4.1f}) mid-mk {r["km"]:5.2f} out {r["ko"]:6.2f} | all v30 {r["av"]:5.2f} out {r["ao"]:5.2f} | REMOVED v30 {r["rv"]:6.2f} (t {r["rt"]:5.1f}) mid-mk {r["rm"]:5.2f} out {r["ro"]:6.2f} (t {r["rot"]:5.1f}) | gain$/1000sh v30 {r["gainv"]:6.2f} out {r["gaino"]:6.2f}')
print('\n=== per unit (HON units, whole sample) for G1(4) and G2(4)')
for u in HON:
    d = hon[hon['unit']==u]
    for name, f in [('G1(4)', lambda d: d['qgap']<4), ('G2(4)', lambda d: d['aq']<4)]:
        r = evalgate(d, f(d))
        if r: print(f'   {u:11s} {name} kept {r["keptsh"]:5.1f}% | kept v30 {r["kv"]:6.2f} (t {r["kt"]:4.1f}) out {r["ko"]:6.2f} | all v30 {r["av"]:5.2f} out {r["ao"]:5.2f} | removed v30 {r["rv"]:6.2f} (t {r["rt"]:5.1f}) | gain$/1000sh v30 {r["gainv"]:6.2f}')
print('\n=== V2 plain (all days) G2(4) / G1(4) by day: removed v30 and kept v30')
v2 = base[base['unit']=='maker-v2']
for dd, d in v2.groupby('day'):
    for name, f in [('G1(4)', lambda d: d['qgap']<4), ('G2(4)', lambda d: d['aq']<4)]:
        r = evalgate(d, f(d))
        if r: print(f'   {dd} {name} kept {r["keptsh"]:5.1f}% | kept v30 {r["kv"]:6.2f} | all v30 {r["av"]:5.2f} | removed v30 {r["rv"]:6.2f} (t {r["rt"]:5.1f}) | gain$/1000sh {r["gainv"]:6.2f}')
print('\n=== threshold-free: WLS v30c ~ qgp (=max(qgap,0) clipped 12) and ~ aqc (=|qgap| clipped 12); cluster-robust by window')
for n, d in [('HON', hon), ('V2calm', v2c), ('LIVE', live), ('V2hot', v2h_)]:
    a, N, G = wls_cl(d, 'v30c', ['qgp']); b, _, _ = wls_cl(d, 'v30c', ['aqc']); c, _, _ = wls_cl(d, 'pnl_out_psc', ['qgp']); e, _, _ = wls_cl(d, 'mm30c', ['qgp'])
    print(f'   {n:7s} n={N:5d} win={G:4d} | v30 on qgap+ : slope {a["qgp"][0]:5.2f} c per c (t {a["qgp"][2]:4.1f}); |qgap|: {b["aqc"][0]:5.2f} (t {b["aqc"][2]:4.1f}) | mid-mk on qgap+ {e["qgp"][0]:5.2f} (t {e["qgp"][2]:4.1f}) | outcome on qgap+ {c["qgp"][0]:5.2f} (t {c["qgp"][2]:4.1f})')
print('\n=== is qgap just a proxy for fill-time flow? 2x2 in HON / V2calm / LIVE: qgap>=4 x bn2>=-0.5 (no adverse flow) -- v30 c/sh (shares)')
for n, d in [('HON', hon), ('V2calm', v2c), ('LIVE', live)]:
    for gq, mq in [('qgap>=4', d['qgap']>=4), ('|qgap|<4', d['aq']<4), ('qgap<=-4', d['qgap']<=-4)]:
        for gb, mb in [('bn2<-1.5', d['bn2']<-1.5), ('bn2 in[-1.5,0.5)', (d['bn2']>=-1.5)&(d['bn2']<0.5)), ('bn2>=0.5', d['bn2']>=0.5)]:
            x = d[mq & mb]
            if x['size'].sum() >= 40:
                m, se, G, W = cl_mean(x, 'v30c'); o, ose, _, _ = cl_mean(x, 'pnl_out_psc')
                print(f'   {n:7s} {gq:9s} {gb:17s} sh {W:6.0f} win {G:4d} v30 {m:6.2f} (se {se:4.2f}) out {o:6.2f} stale {100*x.loc[x["stale"]==1,"size"].sum()/W:4.1f}%')
