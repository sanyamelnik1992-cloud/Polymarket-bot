"""ROUND 2 / task 1: gap gate and z2 tables on tick-validated fills (correct vs faulty bot price)."""
import sys, glob, pickle, math, os, numpy as np, pandas as pd
from scipy.stats import norm
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import cl_mean, cl_diff, wls_cl
exec(open('r2_ticks.py').read().split("F = pd.read_pickle")[0])      # ticks, S_at, covered, EV, paths
HONU = ['maker-v2h', 'maker-v3h', 'maker-v7', 'maker-v7e', 'maker-v7f']
F = pd.read_pickle('r2_fills.pkl')
def calibK(u):
    fv = EV[u]['fv']; fv = fv[fv.p.between(0.05, 0.95)]; sgt = EV[u]['sigma'].t.values; sgv = EV[u]['sigma'].sg.values; out = {}
    for key, g in fv.groupby('key'):
        w = int(key.split('-')[1]); ts = g.t.values
        if not covered(ts.min() - 2, ts.max() + 2): continue
        S = S_at(ts - 0.15); i = np.clip(np.searchsorted(sgt, ts, side='right') - 1, 0, len(sgv) - 1); sig = sgv[i] * 1e-4; tau = np.maximum(w + 238 - ts, 1.0)
        z = norm.ppf(g.p.values); ok = np.abs(z) > 0.15
        if ok.sum() < 6: continue
        out[key] = float(np.median(S[ok] / np.exp(z[ok] * sig[ok] * np.sqrt(tau[ok] + 19.5))))
    return out
Kw = {u: calibK(u) for u in HONU}
F['Kw'] = [Kw[u].get(k, np.nan) for u, k in zip(F.unit, F.key)]
print('K calibrated windows:', {u: len(v) for u, v in Kw.items()})
print('log(Kw/K_bn) bp by unit: median / q10 / q90:', {u: tuple(np.round(np.nanquantile(1e4 * np.log(F.loc[F.unit == u, 'Kw'] / F.loc[F.unit == u, 'K']), [.5, .1, .9]), 2)) for u in HONU})
F = F[F.Kw.notna()].copy(); F['K0'] = F.K; F['K'] = F.Kw
def pup(S, K, sg, tau): return norm.cdf(np.log(S / K) / (sg * 1e-4 * np.sqrt(np.maximum(tau, 0) + 19.5)))
def Sfrom(pu, K, sg, tau): return K * np.exp(norm.ppf(np.clip(pu, 1e-4, 1 - 1e-4)) * sg * 1e-4 * np.sqrt(np.maximum(tau, 0) + 19.5))
isU = (F.side == 'U').values; sgn = np.where(isU, 1.0, -1.0)
def side(pu): return np.where(isU, pu, 1 - pu)
def pu_of(ps): return np.where(isU, ps, 1 - ps)
# quote-time delay calibration: the logged t of mm_quote is after the (simulated) place call; p was computed earlier
tq_tau = F.w.values + 238 - F.tq.values
res = {}
for dq in (0.15, 0.4, 0.7, 1.0, 1.4, 2.0):
    Sq = S_at(F.tq.values - dq); dS = 1e4 * np.log(Sfrom(pu_of(F.qp.values), F.K.values, F.sig_q.values, tq_tau) / Sq)
    res[dq] = dS
    print(f'  dq={dq:4.2f}: median|dSq| by unit ' + ' '.join(f'{u[6:]}={np.nanmedian(np.abs(dS[(F.unit==u).values])):.2f}' for u in HONU))
best = min(res, key=lambda k: np.nanmedian(np.abs(res[k][F.unit.isin(['maker-v7', 'maker-v7e', 'maker-v7f']).values]))); print('chosen dq', best)
Sq = S_at(F.tq.values - best); F['dSq'] = res[best]; F['p_tick_q'] = side(pup(Sq, F.K.values, F.sig_q.values, tq_tau)); F['gap_t'] = (F.p_tick_q - F.qmid) * 100; F['gap_j'] = (F.qp - F.qmid) * 100
Sf = S_at(F.t.values - 0.15); tf_tau = F.w.values + 238 - F.t.values
F['dSf'] = 1e4 * np.log(Sfrom(pu_of(F.p.values), F.K.values, F.sig_f.values, tf_tau) / Sf)
F['f_gap'] = (F.gap_j - F.gap_t).abs() > 1.0; F['f_fill'] = F.dSf.abs() > 0.5; F['f_bn2'] = (F.bn2 - F['bn2t_0.15']).abs() > 1.0
F['f_any'] = F.f_gap | F.f_fill
F['z2j'] = F.bn2 / (F.sigma * np.sqrt(2)); F['z2t'] = F['bn2t_0.15'] / (F.sigma * np.sqrt(2))
for c in ('v30', 'mm30', 'pnl_out_ps', 'v30t', 'edge', 'edge_m', 'edge_t'): F[c + 'c'] = F[c] * 100
F['stale_m'] = (F.edge_m < 0) * 1.0; F['stale_j'] = (F.edge < 0) * 1.0
F.to_pickle('r2_fills2.pkl')
print('\n=== A. flag rates, share of shares (all covered fills with calibrated K)')
for nm, g in [('v7 family', F[F.unit.isin(['maker-v7', 'maker-v7e', 'maker-v7f'])]), ('v2h+v3h', F[F.unit.isin(['maker-v2h', 'maker-v3h'])])] + [(u, F[F.unit == u]) for u in HONU]:
    s = g['size']; print(f'  {nm:10s} sh {s.sum():6.0f} | gap faulty (|gap_j-gap_t|>1c) {100*(s*g.f_gap).sum()/s.sum():4.1f}% | fill price faulty (dSf>0.5bp) {100*(s*g.f_fill).sum()/s.sum():4.1f}% | bn2 faulty (>1bp) {100*(s*g.f_bn2).sum()/s.sum():4.1f}% | any gap/fill {100*(s*g.f_any).sum()/s.sum():4.1f}%')
def tab(d, keepmask, label, cols=('mm30c', 'pnl_out_psc', 'v30c', 'v30tc')):
    d = d.copy(); k = keepmask.reindex(d.index).fillna(False)
    if k.sum() < 8 or (~k).sum() < 8: print(f'  {label:34s} too few'); return
    s = f'  {label:34s} win {d.win.nunique():3d} sh {d["size"].sum():5.0f} kept {100*d.loc[k,"size"].sum()/d["size"].sum():4.1f}% |'
    for c in cols:
        mk = cl_mean(d[k], c)[0]; mr = cl_mean(d[~k], c)[0]; dd, se, t = cl_diff(d, k, c)
        s += f' {c[:-1]:>11s}: kept {mk:5.1f} rem {mr:5.1f} diff {dd:5.1f} (t {t:4.1f}) |'
    print(s)
print('\n=== B. GAP GATE on the v7 family (futures feed = validated): kept minus removed, journal gap_j vs true gap_t; correct vs faulty fills')
L = F[F.unit.isin(['maker-v7', 'maker-v7e', 'maker-v7f']) & F.v30.notna()].copy()
for gname, fn in [('G1(4)', lambda d, g: d[g] >= 4), ('G2(4)', lambda d, g: d[g].abs() >= 4)]:
    print(f'-- {gname}')
    tab(L, fn(L, 'gap_j'), 'ALL fills, journal gap')
    tab(L, fn(L, 'gap_t'), 'ALL fills, TICK gap')
    for nm, m in [('gap correct', ~L.f_gap), ('gap faulty', L.f_gap), ('fill price correct', ~L.f_fill), ('fill price faulty', L.f_fill), ('both correct', ~L.f_any), ('either faulty', L.f_any)]:
        tab(L[m], fn(L[m], 'gap_j'), f'{nm}: journal gap')
        if nm in ('gap faulty', 'either faulty'): tab(L[m], fn(L[m], 'gap_t'), f'{nm}: TICK gap')
print('\n-- threshold curve on correct-gap fills (G1 / G2), kept minus removed mid-markout and outcome (c/sh)')
Lc = L[~L.f_gap]
for x in (2, 3, 4, 5, 6):
    out = []
    for gname, g in [('G1', Lc.gap_j >= x), ('G2', Lc.gap_j.abs() >= x)]:
        a = cl_diff(Lc, g, 'mm30c'); b = cl_diff(Lc, g, 'pnl_out_psc'); out.append(f'{gname}: mm {a[0]:5.1f} (t {a[2]:4.1f}) out {b[0]:5.1f} (t {b[2]:4.1f}) kept {100*Lc.loc[g,"size"].sum()/Lc["size"].sum():4.1f}%')
    print(f'  x={x}: ' + ' | '.join(out))
print('\n=== C. SLOPE of mm30 / outcome on max(gap,0): journal vs tick gap, v7 family; all / correct / faulty')
L['gj'] = L.gap_j.clip(lower=0, upper=12); L['gt'] = L.gap_t.clip(lower=0, upper=12)
for nm, d in [('all', L), ('gap correct', L[~L.f_gap]), ('gap faulty', L[L.f_gap])]:
    for gv in ('gj', 'gt'):
        a, N, G = wls_cl(d, 'mm30c', [gv]); b, _, _ = wls_cl(d, 'pnl_out_psc', [gv])
        print(f'  {nm:12s} {gv}: n={N:4d} win={G:3d} mm slope {a[gv][0]:5.2f} (t {a[gv][2]:4.1f}) | outcome slope {b[gv][0]:5.2f} (t {b[gv][2]:4.1f})')
print('\n=== D. z2 GATE (removed set z2<=-x): all five units; bn2 consistency flag (|journal - tick| > 1 bp); journal z2 vs tick z2')
H = F[F.v30.notna()].copy()
for x in (1.0, 1.5):
    print(f'-- x={x}')
    for nm, d in [('ALL', H), ('bn2 correct', H[~H.f_bn2]), ('bn2 faulty', H[H.f_bn2]), ('v7 fam, fill price correct', H[H.unit.isin(["maker-v7", "maker-v7e", "maker-v7f"]) & ~H.f_fill]), ('v7 fam, fill price faulty', H[H.unit.isin(["maker-v7", "maker-v7e", "maker-v7f"]) & H.f_fill])]:
        tab(d, d.z2j > -x, f'{nm}: journal z2 (keep z2>-{x})', cols=('mm30c', 'pnl_out_psc', 'v30c', 'v30tc'))
    tab(H, H.z2t > -x, f'ALL: TICK z2 (keep z2>-{x})', cols=('mm30c', 'pnl_out_psc', 'v30c', 'v30tc'))
    tab(H[~H.f_bn2], H[~H.f_bn2].z2t > -x, f'bn2 correct: TICK z2', cols=('mm30c', 'pnl_out_psc', 'v30c', 'v30tc'))
print('\nstale share (edge<0): journal %.1f%% vs tick@match %.1f%% (v7 family, shares)' % (100 * (L['size'] * L.stale_j).sum() / L['size'].sum(), 100 * (L['size'] * L.stale_m).sum() / L['size'].sum()))
