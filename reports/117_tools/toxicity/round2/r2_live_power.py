"""ROUND 2: (A) LIVE bn2 / z2 check against 1-second Binance bars (30 Nov-3 Dec, research-2026-12-03/work/bn1s.npz); (B) v7 dollars with the tick-validated gate; (C) S+ episode power."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import load, cl_mean, cl_diff, wls_cl
z = np.load('/Users/maksym/Projects/Polymarket-strategy/research-2026-12-03/work/bn1s.npz', allow_pickle=True); t0 = int(z['t0']); S1 = z['BTCUSDT']; print('bn1s t0', t0, 'n', len(S1))
df = load(); L = df[(df.unit == 'maker-live') & (df.t >= t0 + 10) & (df.t < t0 + len(S1) - 5)].copy(); print('LIVE fills inside 1-s coverage', len(L), 'of', (df.unit == 'maker-live').sum())
sgn = np.where(L.side == 'U', 1.0, -1.0)
best = None
for d in (-1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0):
    i = np.floor(L.t.values - t0 - d).astype(int); b = sgn * 1e4 * np.log(S1[i] / S1[i - 2]); dd = np.abs(L.bn2.values - b)
    print(f'  offset {d:4.1f}s: median|diff| {np.nanmedian(dd):5.2f} bp, share>1.5bp {100*np.nanmean(dd>1.5):4.1f}%, corr {np.corrcoef(L.bn2.fillna(0), np.nan_to_num(b))[0,1]:5.3f}')
    if best is None or np.nanmedian(dd) < best[1]: best = (d, np.nanmedian(dd))
d = best[0]; i = np.floor(L.t.values - t0 - d).astype(int); L['bn2_1s'] = sgn * 1e4 * np.log(S1[i] / S1[i - 2]); print('chosen offset', d)
L['f_bn2'] = (L.bn2 - L.bn2_1s).abs() > 1.5
for c in ('v30', 'mm30', 'pnl_out_ps'): L[c + 'c'] = L[c] * 100
L['z2j'] = L.bn2 / (L.sigma * np.sqrt(2)); L['z2s'] = L.bn2_1s / (L.sigma * np.sqrt(2))
print(f'LIVE fills with bn2 off by >1.5 bp: {100*(L["size"]*L.f_bn2).sum()/L["size"].sum():.1f}% of shares (calm: 1-s bars add ~0.7 bp timing noise)')
def row(dd, k, label):
    if k.sum() < 8 or (~k).sum() < 8: print(f'  {label:36s} too few'); return
    s = f'  {label:36s} win {dd.win.nunique():3d} sh {dd["size"].sum():5.0f} kept {100*dd.loc[k,"size"].sum()/dd["size"].sum():4.1f}% |'
    for c in ('mm30c', 'pnl_out_psc', 'v30c'):
        a = cl_mean(dd[k], c)[0]; r = cl_mean(dd[~k], c)[0]; x, se, t = cl_diff(dd, k, c); s += f' {c[:-1]:>11s} kept {a:5.1f} rem {r:5.1f} diff {x:5.1f} (t {t:4.1f}) |'
    print(s)
print('=== A. LIVE z2 table (1-2 Dec sessions), real money: removed set z2<=-x')
for x in (1.0, 1.5):
    row(L, L.z2j > -x, f'journal z2 (all)  x={x}'); row(L[~L.f_bn2], L[~L.f_bn2].z2j > -x, f'journal z2 (bn2 consistent) x={x}'); row(L[L.f_bn2], L[L.f_bn2].z2j > -x, f'journal z2 (bn2 inconsistent) x={x}'); row(L, L.z2s > -x, f'1-s bars z2 (all) x={x}')
print('\n=== B. v7 dollars per day (24/25.2 h) with the tick-validated gate: baseline vs kept, three metrics')
F = pd.read_pickle('r2_fills2.pkl'); v7 = F[(F.unit == 'maker-v7') & F.v30.notna()]
for nm, kept in [('all fills', v7.gap_j > -99), ('G2(4) journal gap', v7.gap_j.abs() >= 4), ('G2(4) TICK gap', v7.gap_t.abs() >= 4), ('G1(4) TICK gap', v7.gap_t >= 4)]:
    k = v7[kept]; s = 24 / 25.2
    print(f'  {nm:20s} shares/day {k["size"].sum()*s:6.0f} | mid-marked ${ (k["size"]*k.mm30).sum()*s:7.2f}/day | outcome ${(k["size"]*k.pnl_out_ps).sum()*s:7.2f}/day | value30(journal) ${(k["size"]*k.v30).sum()*s:7.2f}/day | value30(tick) ${(k["size"]*k.v30t).sum()*s:7.2f}/day')
print('\n=== C. S+ episodes (unit, window, side with a quote placed at gap>=4): per-episode mid-marked $, tight (a quote at dm<4) vs deep, v7 only; windows needed for a two-sample t=2.5')
I = pd.read_pickle('r2_intervals_hon.pkl'); P = I[I.state.str.startswith('S+') & (I.unit == 'maker-v7')]
E = P.groupby(['key', 'side']).agg(mm=('f_mm', 'sum'), out=('f_o', 'sum'), v30=('f_v', 'sum'), sh=('f_sh', 'sum'), dmin=('dm', 'min')).reset_index(); E['tight'] = E.dmin < 4
for c in ('mm', 'out', 'v30'):
    a, b = E[E.tight][c], E[~E.tight][c]; sd = np.sqrt((a.var() + b.var()) / 2)
    print(f'  {c:4s}: tight n {len(a)} mean {a.mean():6.3f} sd {a.std():5.2f} | deep n {len(b)} mean {b.mean():6.3f} sd {b.std():5.2f} | diff {a.mean()-b.mean():6.3f} (t {(a.mean()-b.mean())/np.sqrt(a.var()/len(a)+b.var()/len(b)):4.1f}) | episodes per arm for t=2.5 at +$0.05: {2*(2.5*sd/0.05)**2:6.0f}, at +$0.10: {2*(2.5*sd/0.10)**2:6.0f}')
