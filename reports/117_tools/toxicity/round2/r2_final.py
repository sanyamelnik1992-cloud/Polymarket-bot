"""ROUND 2: holdouts of the tick-validated gap gate (v7 family) and z2 table, and the power of a forward A/B."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import cl_mean, cl_diff, wls_cl
F = pd.read_pickle('r2_fills2.pkl'); F['wpar'] = (F.win // 300) % 2
L = F[F.unit.isin(['maker-v7', 'maker-v7e', 'maker-v7f']) & F.v30.notna()].copy()
def row(d, k, label):
    if k.sum() < 8 or (~k).sum() < 8: print(f'  {label:34s} too few'); return
    s = f'  {label:34s} win {d.win.nunique():3d} sh {d["size"].sum():5.0f} kept {100*d.loc[k,"size"].sum()/d["size"].sum():4.1f}% |'
    for c in ('mm30c', 'pnl_out_psc', 'v30c'):
        dd, se, t = cl_diff(d, k, c); s += f' {c[:-1]:>11s} {dd:5.1f} (t {t:4.1f}) |'
    print(s)
print('=== 1. validated gap gate, v7 family, kept minus removed (c/sh): journal gap vs TICK gap; holdouts')
for gn, fj, ft in [('G1(4)', lambda d: d.gap_j >= 4, lambda d: d.gap_t >= 4), ('G2(4)', lambda d: d.gap_j.abs() >= 4, lambda d: d.gap_t.abs() >= 4)]:
    print('--', gn)
    for lab, d in [('ALL', L), ('3 Dec', L[L.day == '12-03']), ('4 Dec', L[L.day == '12-04']), ('even windows', L[L.wpar == 0]), ('odd windows', L[L.wpar == 1]), ('v7 only', L[L.unit == 'maker-v7']), ('v7e+v7f', L[L.unit != 'maker-v7'])]:
        row(d, fj(d), lab + ' journal gap'); row(d, ft(d), lab + ' TICK gap')
print('\n=== 2. per-window gain of the gate on v7 (dollars of removed fills, sign flipped) and the length of a paired forward test')
v7 = F[(F.unit == 'maker-v7') & F.v30.notna()].copy()
for gn, rem in [('G2(4) journal', v7.gap_j.abs() < 4), ('G2(4) tick', v7.gap_t.abs() < 4), ('G1(4) journal', v7.gap_j < 4)]:
    for c, nm in (('mm30', 'mid-mk'), ('pnl_out_ps', 'outcome'), ('v30t', 'value30(tick)')):
        d = v7.assign(g=-(v7['size'] * v7[c]).where(rem, 0.0)); w = d.groupby('win').g.sum()      # gain per window = - value of removed fills (windows without fills = 0 gain)
        nwin = w.size; m = w.mean(); sd = w.std(); n25 = (2.5 * sd / abs(m)) ** 2 if m != 0 else np.inf; n30 = (3.0 * sd / abs(m)) ** 2 if m != 0 else np.inf
        print(f'  {gn:14s} {nm:14s}: mean gain ${m:6.3f}/window-with-fills (sd {sd:5.2f}, {nwin} windows) -> t {m/sd*np.sqrt(nwin):4.1f}; windows with fills needed for t=2.5: {n25:7.0f}, t=3: {n30:7.0f}')
print('\n=== 3. validated z2 table: removed set (journal z2 <= -x on bn2-correct fills / tick z2 on all) by day and halves, all five units, c/sh')
H = F[F.v30.notna()].copy(); H['z2t'] = H['bn2t_0.15'] / (H.sigma * np.sqrt(2))
for x in (1.0, 1.5):
    print('-- x =', x)
    for lab, d in [('ALL', H), ('3 Dec', H[H.day == '12-03']), ('4 Dec', H[H.day == '12-04']), ('even', H[H.wpar == 0]), ('odd', H[H.wpar == 1])]:
        row(d, d.z2t > -x, lab + ' TICK z2 (kept = z2>-x)')
