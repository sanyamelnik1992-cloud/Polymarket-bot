import sys; sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import *
df = load()
base = df[df['v30'].notna()].copy()
base['hon'] = base['unit'].isin(HON)
base['x_t'] = 1/np.sqrt(base['tleft'].clip(lower=20))*10 - 1.0     # ~0 at tleft=100, +/-
base['adist'] = (base['p']-0.5).abs()
base['pdist'] = (base['price']-0.5).abs()
base['inv'] = np.select([(base['hist_same']<=0.011)&(base['hist_opp']<=0.011), (base['hist_same']>0.011)&(base['hist_opp']<=0.011), (base['hist_same']<=0.011)&(base['hist_opp']>0.011)], [1, 2, 3], 4)
base['spr'] = (base['ba']-base['bb'])
base['gap_c'] = base['gap']*100
base['v30c'] = base['v30']*100; base['mo30c'] = base['mo30']*100; base['outc'] = base['pnl_out_ps']*100
DS = {'HON': base[base['hon']], 'V2calm': base[(base['unit']=='maker-v2') & (~base['hot'])], 'LIVE': base[base['unit']=='maker-live'], 'V2hot': base[(base['unit']=='maker-v2') & (base['hot'])]}
print('=== (a) TIME: WLS of v30 (c) on z = 10/sqrt(tleft) - 1 (tleft=100 -> 0; tleft=250 -> -0.37; tleft=60 -> +0.29); cluster-robust by window')
for n, d in DS.items():
    r, N, G = wls_cl(d, 'v30c', ['x_t'])
    r2, _, _ = wls_cl(d, 'outc', ['x_t'])
    r3, _, _ = wls_cl(d, 'mo30c', ['x_t'])
    print(f'{n:7s} n={N:5d} win={G:4d} | v30: const {r["const"][0]:6.2f} slope {r["x_t"][0]:7.2f} (se {r["x_t"][1]:5.2f}, t {r["x_t"][2]:5.2f}) | mo30 slope {r3["x_t"][0]:7.2f} (t {r3["x_t"][2]:5.2f}) | outcome slope {r2["x_t"][0]:7.2f} (t {r2["x_t"][2]:5.2f})')
print('--- dispersion of mo30 (c) by time-left bin (std, mean abs) -- does the 1/sqrt(tleft) law hold?')
for n in ['HON', 'V2calm', 'V2hot', 'LIVE']:
    d = DS[n].copy(); d['b'] = pd.cut(d['tleft'], [0, 100, 130, 160, 190, 230, 300], right=False)
    out = []
    for b, g in d.groupby('b', observed=True):
        out.append(f'{b}: sd {g["mo30c"].std():5.2f} mabs {g["mo30c"].abs().mean():5.2f} n {len(g)}')
    print(n, ' | '.join(out))
print('predicted sd ratio sqrt(tleft_a/tleft_b): tleft 250 vs 100 =', round((100/250)**0.5,2), ' ; 70 vs 100 =', round((100/70)**0.5,2))

# ---------------- GATE SCAN: removed set = fills the gate would NOT take
gates = []
def G(name, mask_remove, kind): gates.append((name, kind, mask_remove))
# a: time
for N in (120, 150, 180): G(f'a1 rel>{N} removed', lambda d, N=N: d['rel'] > N, 'ex-ante')
# d: price level
for x in (0.15, 0.25): G(f'd1 |price-.5|>{x} removed', lambda d, x=x: d['pdist'] > x, 'ex-ante')
G('d2 price>0.6 removed', lambda d: d['price'] > 0.6, 'ex-ante')
# b: inventory
G('b1 add-same removed', lambda d: d['inv'] == 2, 'ex-ante')
G('b2 both-held-add removed', lambda d: d['inv'] == 4, 'ex-ante')
G('b3 first fill removed', lambda d: d['inv'] == 1, 'ex-ante')
# queue/age
for Q in (50, 200, 500): G(f'q1 q>{Q} removed', lambda d, Q=Q: d['q'] > Q, 'ex-ante')
for A in (5, 10): G(f'q2 qage>{A}s removed', lambda d, A=A: d['qage'] > A, 'ex-ante')
# c: adverse flow (fill-time = diagnostic upper bound)
for x in (1.5, 3.0): G(f'c1 bn2<-{x}bp removed', lambda d, x=x: d['bn2'] < -x, 'fill-time')
for x in (3, 6): G(f'c2 gap<-{x}c removed', lambda d, x=x: d['gap_c'] < -x, 'fill-time')
for x in (0.0, -1.0): G(f'c3 edge<{x}c removed', lambda d, x=x: d['edge']*100 < x, 'fill-time')
G('c4 pulls30>=1 removed', lambda d: d['pulls30'] >= 1, 'ex-ante')
G('c5 since_pull<10s removed', lambda d: d['since_pull'] < 10, 'ex-ante')
print('\n=== GATE SCAN (%d variants).  rem%% = share of shares removed; remV30/remOUT = c/share of the REMOVED fills (negative = gate helps); gain = $ per 1000 original shares = -sum(removed size*value)/1000' % len(gates))
hon = DS['HON']
splits = {'HON': hon, 'HON-even': hon[hon['wpar']==0], 'HON-odd': hon[hon['wpar']==1], 'HON-3Dec': hon[hon['day']=='12-03'], 'HON-4Dec': hon[hon['day']=='12-04'], 'V2calm': DS['V2calm'], 'LIVE': DS['LIVE'], 'V2hot': DS['V2hot']}
rows = []
for name, kind, f in gates:
    for sn, d in splits.items():
        m = f(d).fillna(False)
        R, K = d[m], d[~m]
        if len(R) < 10: continue
        mv, sv, _, Wr = cl_mean(R, 'v30c'); mo, so, _, _ = cl_mean(R, 'outc')
        kv, ksv, _, _ = cl_mean(K, 'v30c'); ko, kso, _, _ = cl_mean(K, 'outc'); av, asv, _, Wa = cl_mean(d, 'v30c')
        ao, _, _, _ = cl_mean(d, 'outc')
        gain_v = -(Wr * mv/100) / Wa * 1000; gain_o = -(Wr * mo/100)/Wa*1000
        rows.append(dict(gate=name, kind=kind, ds=sn, rem=100*Wr/Wa, remV30=mv, remV30_se=sv, remOUT=mo, remOUT_se=so, keptV30=kv, allV30=av, keptOUT=ko, allOUT=ao, gainV=gain_v, gainO=gain_o))
R = pd.DataFrame(rows)
R.to_pickle(f'{OUTD}/scan_rows.pkl')
for name, kind, f in gates:
    print(f'--- {name}  [{kind}]')
    g = R[R['gate']==name]
    for _, r in g.iterrows():
        print(f'   {r.ds:9s} rem {r.rem:5.1f}% | removed: v30 {r.remV30:6.2f} (se {r.remV30_se:4.2f}) out {r.remOUT:6.2f} (se {r.remOUT_se:5.2f}) | kept v30 {r.keptV30:5.2f} vs all {r.allV30:5.2f} | out kept {r.keptOUT:5.2f} vs all {r.allOUT:5.2f} | gain $/1000sh v30 {r.gainV:5.2f} out {r.gainO:5.2f}')
