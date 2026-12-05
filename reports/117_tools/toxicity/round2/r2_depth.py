"""ROUND 2 / task 2: gap-aware depth. Exposure-adjusted hazard and value by (gap state, depth) at QUOTE level, HON units, BTC."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import cl_mean, wls_cl
I = pd.read_pickle('/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity/intervals.pkl')
HON = ['maker-v2h', 'maker-v3h', 'maker-v7', 'maker-v7e', 'maker-v7f']
I = I[I.unit.isin(HON) & I.key.str.startswith('btc')].copy()
I = I[I.qgap.notna() & I.price.notna() & (I.dur > 0)].copy()
I['dm'] = (I.qmid - I.price) * 100; I['dfair'] = (I.qp - I.price) * 100; I['hr'] = I.dur / 3600.0
I['day'] = pd.to_datetime(I.t0, unit='s').dt.strftime('%m-%d'); I['wpar'] = (I.win // 300) % 2
I['state'] = np.select([I.qgap >= 4, I.qgap <= -4], ['S+ (gap>=4)', 'S- (gap<=-4)'], 'S0 (|gap|<4)')
I['fam'] = np.where(I.unit.isin(['maker-v2h', 'maker-v3h']), 'single-bid', 'ladder')
print('HON quote intervals', len(I), 'rest-hours', round(I.hr.sum(), 1), 'filled shares', round(I.f_sh.sum(), 0))
print('dm (c below the book mid) quantiles by unit:'); print(I.groupby('unit').dm.describe(percentiles=[.1, .5, .9]).round(2).to_string())
def agg(g):
    h = g.hr.sum(); sh = g.f_sh.sum()
    return pd.Series(dict(quotes=len(g), hrs=h, sh_hr=sh / h if h else np.nan, mm_sh=100 * g.f_mm.sum() / sh if sh > 0 else np.nan, out_sh=100 * g.f_o.sum() / sh if sh > 0 else np.nan,
                          v30_sh=100 * g.f_v.sum() / sh if sh > 0 else np.nan, mm_hr=g.f_mm.sum() / h, out_hr=g.f_o.sum() / h, v30_hr=g.f_v.sum() / h))
bins = [-5, 2, 3, 4, 6, 9, 40]
I['dmb'] = pd.cut(I.dm, bins, right=False)
print('\n=== 1. exposure-adjusted by gap state x depth-below-mid bin (HON pooled; $ per rest-hour = $ summed over fills / rest-hours of the quotes)')
for st, g in I.groupby('state'):
    print(f'-- {st}'); print(g.groupby('dmb', observed=True).apply(agg, include_groups=False).round(2).to_string())
print('\n=== 1b. same, single-bid units (v2h, v3h; favourite 1.5 c / underdog 10 c) vs ladder units, S+ state only')
for fam, g in I[I.state.str.startswith('S+')].groupby('fam'):
    print(f'-- {fam}'); print(g.groupby('dmb', observed=True).apply(agg, include_groups=False).round(2).to_string())
def lin(d, y, label):
    """value per rest-second linear in depth: y_i = (a + b*dm_i)*dur_i  (no intercept), cluster by window; returns a, b"""
    d = d[np.isfinite(d.dm)].copy(); d['x0'] = d.hr; d['x1'] = d.hr * d.dm
    X = d[['x0', 'x1']].values; Y = d[y].values; XtX = X.T @ X; beta = np.linalg.solve(XtX, X.T @ Y); e = Y - X @ beta
    g = pd.DataFrame(X * e[:, None]).groupby(d.win.values).sum().values; G = len(g); V = np.linalg.inv(XtX) @ (g.T @ g * G / max(G - 1, 1)) @ np.linalg.inv(XtX); se = np.sqrt(np.diag(V))
    return beta, se, G
print('\n=== 2. reduced form: $ per rest-hour = a + b * dm (dm in c), by gap state and metric.  b < 0 means tighter quotes earn more per rest-hour.  halves = even/odd windows; units pooled, clustered by window')
for st in ['S+ (gap>=4)', 'S0 (|gap|<4)', 'S- (gap<=-4)']:
    g = I[I.state == st]
    for y, nm in [('f_mm', 'mid-markout'), ('f_o', 'outcome'), ('f_v', 'value30')]:
        out = []
        for lab, d in [('all', g), ('even', g[g.wpar == 0]), ('odd', g[g.wpar == 1]), ('3Dec', g[g.day == '12-03']), ('4Dec', g[g.day == '12-04'])]:
            if len(d) < 50: continue
            b, se, G = lin(d, y, lab); out.append(f'{lab}: a {b[0]*3600:6.2f} b {b[1]*3600:6.2f} (t {b[1]/se[1]:4.1f})')
        print(f'  {st:13s} {nm:11s} $/hr | ' + ' | '.join(out))
print('\n=== 3. hazard slope: Poisson (log link) of filled shares on dm with exposure = rest-hours, unit fixed effects, cluster by window; exp(-b) = hazard ratio per +1 c of depth')
def poisson(d, cols, unit_fe=True, iters=30):
    X = d[cols].values.astype(float)
    if unit_fe:
        U = pd.get_dummies(d.unit, drop_first=True).values.astype(float); X = np.column_stack([np.ones(len(d)), X, U])
    else: X = np.column_stack([np.ones(len(d)), X])
    y = d.f_sh.values; off = np.log(d.hr.values); b = np.zeros(X.shape[1]); b[0] = np.log(max(y.sum(), 1e-9) / d.hr.sum())
    for _ in range(iters):
        mu = np.exp(X @ b + off); gr = X.T @ (y - mu); H = X.T @ (X * mu[:, None]); step = np.linalg.solve(H + 1e-9 * np.eye(len(b)), gr); b += step
        if np.abs(step).max() < 1e-8: break
    mu = np.exp(X @ b + off); sc = X * (y - mu)[:, None]; g = pd.DataFrame(sc).groupby(d.win.values).sum().values; G = len(g)
    Hi = np.linalg.inv(X.T @ (X * mu[:, None]) + 1e-9 * np.eye(len(b))); V = Hi @ (g.T @ g * G / max(G - 1, 1)) @ Hi
    return b, np.sqrt(np.diag(V))
for st in ['S+ (gap>=4)', 'S0 (|gap|<4)', 'S- (gap<=-4)']:
    g = I[(I.state == st) & (I.dm.between(0, 15))]
    for lab, d in [('all', g), ('even', g[g.wpar == 0]), ('odd', g[g.wpar == 1])]:
        b, se = poisson(d, ['dm']); print(f'  {st:13s} {lab:5s} hazard slope per +1 c of depth: {b[1]:6.3f} (se {se[1]:5.3f}) -> x{np.exp(b[1]):.2f}  [n quotes {len(d)}, filled sh {d.f_sh.sum():.0f}]')
print('\n=== 4. value per filled share vs depth (WLS on fills only, weight = shares), by state')
Fq = I[I.f_sh > 0].copy(); 
for c in ('f_mm', 'f_o', 'f_v'): Fq[c + '_sh'] = 100 * Fq[c] / Fq.f_sh
for st in ['S+ (gap>=4)', 'S0 (|gap|<4)', 'S- (gap<=-4)']:
    g = Fq[(Fq.state == st) & Fq.dm.between(0, 15)]
    out = []
    for c, nm in [('f_mm_sh', 'mid-mk'), ('f_o_sh', 'outcome'), ('f_v_sh', 'v30')]:
        b, N, G = wls_cl(g.drop(columns=['size']).rename(columns={'f_sh': 'size'}), c, ['dm'], w='size', cl='win'); out.append(f'{nm}: {b["const"][0]:5.1f} + {b["dm"][0]:5.2f}*dm (t {b["dm"][2]:4.1f})')
    print(f'  {st:13s} n fills {len(g):4d} sh {g.f_sh.sum():5.0f} | ' + ' | '.join(out))
I.to_pickle('r2_intervals_hon.pkl')
print('\n=== 5. EPISODES: (unit, window, side) with at least one quote placed in S+ (gap>=4). Ceiling for a gap-aware depth rule is bounded by the number of episodes, not by rest-hours')
hrs_run = {'maker-v2h': 25.2, 'maker-v3h': 25.2, 'maker-v7': 25.2, 'maker-v7e': 8.7, 'maker-v7f': 8.7}
P = I[I.state.str.startswith('S+')]
E = P.groupby(['unit', 'key', 'side']).agg(hrs=('hr', 'sum'), sh=('f_sh', 'sum'), mm=('f_mm', 'sum'), out=('f_o', 'sum'), v30=('f_v', 'sum'), dmin=('dm', 'min'), win=('win', 'first'), day=('day', 'first')).reset_index()
E['filled'] = E.sh > 0.01
for u, g in E.groupby('unit'):
    h = hrs_run[u]; print(f'  {u:11s} S+ episodes/unit-day {len(g)*24/h:6.1f} | share with a fill {100*g.filled.mean():4.1f}% | shares/episode {g.sh.mean():5.2f} | mm $ per episode {g.mm.mean():6.3f} out {g.out.mean():6.3f} v30 {g.v30.mean():6.3f} | $/unit-day mm {g.mm.sum()*24/h:6.2f} out {g.out.sum()*24/h:6.2f} v30 {g.v30.sum()*24/h:6.2f}')
E['tight'] = E.dmin < 4
for u, g in E.groupby('unit'):
    for lab, x in [('episodes with a quote at dm<4', g[g.tight]), ('episodes never nearer than dm 4', g[~g.tight])]:
        if len(x) > 3: print(f'     {u:11s} {lab:34s} n {len(x):4d} filled {100*x.filled.mean():4.1f}% sh/ep {x.sh.mean():5.2f} mm $/ep {x.mm.mean():6.3f} out $/ep {x.out.mean():6.3f}')

