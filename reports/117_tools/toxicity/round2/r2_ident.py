"""ROUND 2 / task 3: identity attack on the gap effect. Model-free outcomes (mid-markout, settle), controls (depth, price, sigma, time, unit), price strata,
and the bounce hypothesis (gap = p - mid_q where mid_q is a transient dip that reverts)."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import load, cl_mean, cl_diff, wls_cl, HON
df = load(); b = df[df.v30.notna()].copy()
b['qmid'] = (b.bb + b.ba) / 2; b['qgap'] = (b.qp - b.qmid) * 100; b['qgp'] = b.qgap.clip(lower=0, upper=12); b['aq'] = b.qgap.abs()
b['dm'] = (b.qmid - b.price) * 100; b['p2'] = (b.price - 0.5) ** 2; b['mm30c'] = b.mm30 * 100; b['outc'] = b.pnl_out_ps * 100; b['v30c'] = b.v30 * 100
for h in (10, 30): b[f'dms{h}c'] = b[f'dms{h}'] * 100; b[f'dps{h}c'] = b[f'dps{h}'] * 100
b['sg'] = b.sigma.fillna(b.sigma.median()); b['relc'] = b.rel / 100; b['pbin'] = (b.price // 0.1).astype(int); b['hon'] = b.unit.isin(HON)
S = {'HON': b[b.hon], 'V2calm': b[(b.unit == 'maker-v2') & ~b.hot], 'V2hot': b[(b.unit == 'maker-v2') & b.hot], 'LIVE': b[b.unit == 'maker-live']}
def fe_gate(d, y, gate, strata):
    d = d.dropna(subset=[y]).copy(); g = gate.reindex(d.index).astype(float); w = d['size']
    key = strata.reindex(d.index).astype(str)
    def dem(x): return x - (x * w).groupby(key).transform('sum') / w.groupby(key).transform('sum')
    yt = dem(d[y]); gt = dem(g); den = (w * gt ** 2).sum()
    if den < 1e-9: return (np.nan, np.nan, np.nan)
    beta = (w * gt * yt).sum() / den; e = yt - beta * gt; sc = (w * gt * e).groupby(d.win.values).sum(); G = len(sc)
    se = np.sqrt((sc ** 2).sum() * G / max(G - 1, 1)) / den; return beta, se, beta / se
print('=== 1. price of kept vs removed fills (mean price, share of shares with price < 0.35 / in [0.35,0.65])')
for n, d in S.items():
    for gn, k in [('G1(4)', d.qgap >= 4), ('G2(4)', d.aq >= 4)]:
        a, c = d[k], d[~k]
        f = lambda x: (100 * x.loc[x.price < 0.35, 'size'].sum() / x['size'].sum(), 100 * x.loc[x.price.between(0.35, 0.65), 'size'].sum() / x['size'].sum())
        print(f'  {n:7s} {gn} kept: mean price {np.average(a.price, weights=a["size"]):.3f} cheap<0.35 {f(a)[0]:4.1f}% mid-band {f(a)[1]:4.1f}% | removed: mean price {np.average(c.price, weights=c["size"]):.3f} cheap {f(c)[0]:4.1f}% mid-band {f(c)[1]:4.1f}%')
print('\n=== 2. gate effect (kept minus removed, c/sh) WITHIN strata unit x price-bin(0.1); model-free columns; cluster by window')
for n, d in S.items():
    for gn, k in [('G1(4)', d.qgap >= 4), ('G2(4)', d.aq >= 4)]:
        st = d.unit + '_' + d.pbin.astype(str); r = []
        for y in ('mm30c', 'outc', 'v30c'):
            raw = cl_diff(d, k, y); fe = fe_gate(d, y, k, st); r.append(f'{y[:-1]:>5s} raw {raw[0]:5.1f} (t {raw[2]:4.1f}) FE {fe[0]:5.1f} (t {fe[2]:4.1f})')
        band = d[d.price.between(0.35, 0.65)]; kb = (band.qgap >= 4) if gn == 'G1(4)' else (band.aq >= 4)
        bd = cl_diff(band, kb, 'mm30c'); bo = cl_diff(band, kb, 'outc')
        print(f'  {n:7s} {gn} | ' + ' | '.join(r) + f' | price 0.35-0.65 only (n sh {band["size"].sum():5.0f}, kept {100*band.loc[kb,"size"].sum()/band["size"].sum():4.1f}%): mm {bd[0]:5.1f} (t {bd[2]:4.1f}) out {bo[0]:5.1f} (t {bo[2]:4.1f})')
print('\n=== 3. slopes of model-free outcomes on max(gap,0) (c per c), progressively more controls; cluster by window')
def run(d, y, xs, fe_unit):
    d = d.copy()
    if fe_unit:
        for u in d.unit.unique()[1:]: d['u_' + u[6:]] = (d.unit == u) * 1.0
        xs = xs + [c for c in d.columns if c.startswith('u_')]
    r, N, G = wls_cl(d, y, xs); return r['qgp'][0], r['qgp'][2], N
for n, d in S.items():
    d = d.dropna(subset=['dm', 'dms10c', 'dms30c', 'dps10c'])
    out = []
    for y in ('mm30c', 'outc'):
        m0 = run(d, y, ['qgp'], False); m1 = run(d, y, ['qgp', 'dm', 'price', 'p2', 'sg', 'relc'], True)
        m3 = run(d, y, ['qgp', 'dm', 'price', 'p2', 'sg', 'relc', 'dms10c', 'dms30c', 'dps10c'], True)
        out.append(f'{y[:-1]:>5s}: none {m0[0]:5.2f} (t {m0[1]:4.1f}) | +depth,price,sigma,time,unit {m1[0]:5.2f} (t {m1[1]:4.1f}) | +mid/fair momentum {m3[0]:5.2f} (t {m3[1]:4.1f})')
    print(f'  {n:7s} n={len(d):5d} ' + ' || '.join(out))
print('\n=== 4. does the mid own past move explain it? (bounce: mid fell recently -> reverts).  slope of mid-markout on mid change over last 30 s (side token, c), and gap slope with / without it')
for n, d in S.items():
    d = d.dropna(subset=['dms30c', 'dps30c' if 'dps30c' in d else 'dps10c'])
    a, N, G = wls_cl(d, 'mm30c', ['dms30c']); a2, _, _ = wls_cl(d, 'mm30c', ['qgp', 'dms30c'])
    print(f'  {n:7s} mm30 on dms30: {a["dms30c"][0]:6.3f} (t {a["dms30c"][2]:4.1f}); joint: qgp {a2["qgp"][0]:5.2f} (t {a2["qgp"][2]:4.1f}) dms30 {a2["dms30c"][0]:6.3f} (t {a2["dms30c"][2]:4.1f})')
