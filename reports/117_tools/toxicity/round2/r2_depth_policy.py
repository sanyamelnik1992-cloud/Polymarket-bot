"""ROUND 2 / task 2: model-based policy evaluation of 'tighter in S+' (<=3 parameters: gap threshold g0, tightening a c per c of gap above g0, floor dm_min) with a window bootstrap."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
I = pd.read_pickle('r2_intervals_hon.pkl'); I = I[I.dm.between(0, 15) & I.state.str.startswith('S+')].copy()
unit_hours = 3 * 25.2 + 2 * 8.7
def fit(d):
    # hazard: Poisson on shares with exposure (no unit FE), r = exp(a + b*dm) shares/hour
    X = np.column_stack([np.ones(len(d)), d.dm.values]); y = d.f_sh.values; off = np.log(d.hr.values); b = np.array([np.log(max(y.sum(), 1e-9) / d.hr.sum()), 0.0])
    for _ in range(40):
        mu = np.exp(X @ b + off); step = np.linalg.solve(X.T @ (X * mu[:, None]) + 1e-9 * np.eye(2), X.T @ (y - mu)); b += step
        if np.abs(step).max() < 1e-9: break
    out = {'haz': b}
    F = d[d.f_sh > 0]
    for c, nm in (('f_mm', 'mm'), ('f_o', 'out'), ('f_v', 'v30')):
        v = 100 * F[c].values / F.f_sh.values; w = F.f_sh.values; Z = np.column_stack([np.ones(len(F)), F.dm.values]); out[nm] = np.linalg.solve(Z.T @ (Z * w[:, None]), Z.T @ (w * v))
    return out
def gain(d, m, a, g0, floor):
    dm = d.dm.values; gap = d.qgap.values; new = np.maximum(dm - a * np.maximum(gap - g0, 0.0), floor); new = np.minimum(new, dm); hr = d.hr.values; res = {}
    for nm in ('mm', 'out', 'v30'):
        r0 = np.exp(m['haz'][0] + m['haz'][1] * dm); r1 = np.exp(m['haz'][0] + m['haz'][1] * new)
        v0 = (m[nm][0] + m[nm][1] * dm) / 100; v1 = (m[nm][0] + m[nm][1] * new) / 100
        res[nm] = (hr * (r1 * v1 - r0 * v0)).sum()
    return res
m0 = fit(I); print('S+ hazard fit a,b:', np.round(m0['haz'], 3), '| value per share (c) = a + b*dm: mm', np.round(m0['mm'], 2), 'out', np.round(m0['out'], 2), 'v30', np.round(m0['v30'], 2))
rng = np.random.default_rng(11); wins = I.win.unique(); groups = {w: g for w, g in I.groupby('win')}
for (a, g0, floor) in [(1.0, 4, 3.0), (1.0, 4, 2.0), (2.0, 4, 3.0)]:
    pt = gain(I, m0, a, g0, floor); bs = {k: [] for k in pt}
    for _ in range(250):
        d = pd.concat([groups[w] for w in rng.choice(wins, len(wins))]); mb = fit(d); gb = gain(d, mb, a, g0, floor)
        for k in gb: bs[k].append(gb[k])
    sc = 24.0 / unit_hours
    print(f'rule: depth -= {a} c per c of gap above {g0} c, floor {floor} c | $ per unit-day  ' + ' | '.join(f'{k}: {pt[k]*sc:6.2f} [95% {np.quantile(bs[k],.025)*sc:6.2f}, {np.quantile(bs[k],.975)*sc:6.2f}]' for k in pt) + f' | share of S+ rest-hours moved {100*(I.dm.values>floor).mean():.0f}%')
print('\nreference: skipping the |gap|<4 quotes (exact subset, no model): see r2_final.log / r2_gate_ticks.log')
