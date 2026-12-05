"""ROUND 2 / task 2: CAPACITY-CAPPED version of the tightening policy: only intervals that actually filled are scaled up (hazard x exp(0.533*delta)), capped at the quote size;
value per share moves by slope*delta with slope = 0 (conservative, ladder units show no depth gradient) or -0.6 c/c (pooled fit)."""
import numpy as np, pandas as pd
I = pd.read_pickle('r2_intervals_hon.pkl'); I = I[I.dm.between(0, 15) & I.state.str.startswith('S+') & (I.f_sh > 0)].copy()
unit_hours = 3 * 25.2 + 2 * 8.7; sc = 24.0 / unit_hours; rng = np.random.default_rng(3); wins = I.win.unique(); groups = {w: g for w, g in I.groupby('win')}
def gain(d, a, g0, floor, slope, col):
    delta = np.minimum(a * np.maximum(d.qgap.values - g0, 0.0), np.maximum(d.dm.values - floor, 0.0)); sh = d.f_sh.values; v = d[col].values / sh      # $ per share
    new_sh = np.minimum(sh * np.exp(0.533 * delta), d['size'].values); new_v = v + (-slope) * delta / 100.0
    return (new_sh * new_v - sh * v).sum()
for a, g0, floor in [(1.0, 4, 3.0), (2.0, 4, 3.0)]:
    for slope in (0.0, -0.6):
        out = []
        for col, nm in (('f_mm', 'mid'), ('f_o', 'outcome'), ('f_v', 'v30')):
            pt = gain(I, a, g0, floor, slope, col); bs = [gain(pd.concat([groups[w] for w in rng.choice(wins, len(wins))]), a, g0, floor, slope, col) for _ in range(200)]
            out.append(f'{nm}: {pt*sc:5.2f} [{np.quantile(bs,.025)*sc:5.2f}, {np.quantile(bs,.975)*sc:5.2f}]')
        print(f'depth -= {a} c per c of gap above {g0}, floor {floor} c, value/share slope {slope:4.1f} c/c: $ per unit-day ' + ' | '.join(out))
print('observed S+ fills: shares per unit-day', round(I.f_sh.sum() * sc, 0), ' mid $/unit-day', round(I.f_mm.sum() * sc, 2), ' outcome', round(I.f_o.sum() * sc, 2))
