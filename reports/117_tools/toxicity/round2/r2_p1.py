"""ROUND 2 / task 4: P1 (pull at z2 <= -x sigma) versus the lost-race finding. For every HON fill (ms ticks) compute how long each trigger had been active before the MATCH,
and combine with the measured trigger->exchange-answer time R (Execution a10_out.pkl) to get P(a cancel would have landed before the match)."""
import sys, pickle, numpy as np, pandas as pd
from scipy.stats import norm
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
exec(open('r2_ticks.py').read().split("F = pd.read_pickle")[0])        # ticks, S_at, EV, covered, paths
F = pd.read_pickle('r2_fills2.pkl')
A = pickle.load(open(f'{EXE}/a10_out.pkl', 'rb')); Rall = np.sort(np.concatenate([A[u][1] for u in A])); print('R samples', len(Rall), 'quantiles .1/.25/.5/.75/.9', np.round(np.quantile(Rall, [.1, .25, .5, .75, .9]), 2))
def G(l, scale=1.0): return np.searchsorted(Rall * scale, l, side='right') / len(Rall)
X0 = {'maker-v7': 0.5, 'maker-v7e': 0.7, 'maker-v7f': 0.85}; d = 0.15; step = 0.02
grid_rel = np.arange(-12.0, 1e-9, step); n = len(grid_rel)
def lead(mask):
    if not mask[-1]: return 0.0
    j = n - 1
    while j > 0 and mask[j - 1]: j -= 1
    return (n - 1 - j + 1) * step
rows = []
for r in F.itertuples():
    tg = r.ts_s + grid_rel; sgn = 1.0 if r.side == 'U' else -1.0
    sg_t = EV[r.unit]['sigma']; i = np.clip(np.searchsorted(sg_t.t.values, tg, side='right') - 1, 0, len(sg_t) - 1); sig = sg_t.sg.values[i]
    S0 = S_at(tg - d); S1 = S_at(tg - d - 1.0); S2 = S_at(tg - d - 2.0); S3 = S_at(tg - d - 3.0)
    mv2 = sgn * 1e4 * np.log(S0 / S2); z2 = mv2 / (sig * np.sqrt(2))
    out = dict(idx=r.Index)
    for x in (1.0, 1.5, 2.5): out[f'Lz{x}'] = lead(z2 <= -x)
    # existing triggers
    pullc = np.abs(1e4 * np.log(S0 / S2)) >= np.maximum(1.5, 2.5 * sig * np.sqrt(2.0)); k2 = int(2.0 / step)
    pull_act = pd.Series(pullc).rolling(k2, min_periods=1).max().values > 0           # pause_s = 2 s after the last jump
    out['Lpull'] = lead(pull_act)
    gate = (sgn * 1e4 * np.log(S0 / S3)) < -0.5; out['Lgate'] = lead(gate) if r.unit in ('maker-v2h', 'maker-v3h') else 0.0
    if r.unit in X0 and np.isfinite(r.depth):
        w = r.w; tau = np.maximum(w + 238 - tg, 0.0); z = np.log(S0 / r.K) / (sig * 1e-4 * np.sqrt(tau + 19.5)); pu = norm.cdf(z); ps = pu if sgn > 0 else 1 - pu
        mv = sgn * 1e4 * np.log(S0 / S1); dp = np.exp(-0.5 * z ** 2) / np.sqrt(2 * np.pi) / np.sqrt(tau + 19.5) / (sig * 1e-4 * 1e4)
        eff = ps - dp * np.maximum(0.0, -mv); out['Lnear'] = lead((eff - r.price) < X0[r.unit] * r.depth)
    else: out['Lnear'] = 0.0
    out['z2m'] = z2[-1]
    rows.append(out)
L = pd.DataFrame(rows).set_index('idx'); F = F.join(L)
F['Lex'] = F[['Lpull', 'Lgate', 'Lnear']].max(axis=1)
F.to_pickle('r2_p1_fills.pkl')
H = F[F.v30.notna()].copy(); H['sh'] = H['size']
hrs = {'maker-v2h': 25.2, 'maker-v3h': 25.2, 'maker-v7': 25.2, 'maker-v7e': 8.7, 'maker-v7f': 8.7}
print('\n=== A. of the fills the journal flags as adverse flow (journal z2 <= -x at the NOTIFICATION): was the trigger active at the MATCH, and for how long?  (HON, shares)')
for x in (1.0, 1.5, 2.5):
    m = H.z2j <= -x; a = H[m]; act = a[f'Lz{x}'] > 0; s = a.sh
    q = np.quantile(a.loc[act, f'Lz{x}'], [.25, .5, .75]) if act.sum() else [np.nan] * 3
    print(f'  x={x}: journal-flagged fills {len(a):4d} ({a.sh.sum():5.0f} sh = {100*a.sh.sum()/H.sh.sum():4.1f}% of shares) | trigger active at match in {100*(s*act).sum()/s.sum():4.1f}% of those shares | lead q25/50/75 {q[0]:.2f}/{q[1]:.2f}/{q[2]:.2f} s | existing trigger (pull/gate/near) already active at match {100*(s*(a.Lex>0)).sum()/s.sum():4.1f}% , median lead {a.loc[a.Lex>0,"Lex"].median():.2f}s')
print('\n=== B. P(avoid): cancel sent at the trigger, answered after R (measured), must land before the match.  R x1 = Execution measured; x1.5 slower; x0.7 faster')
def evalx(Hh, x, scale, label, journal_flag=True):
    m = (Hh.z2j <= -x) if journal_flag else (Hh.z2t <= -x)
    a = Hh[m].copy(); 
    if len(a) == 0: return
    gp1 = G(a[f'Lz{x}'].values, scale); gex = G(a['Lex'].values, scale); pa_total = gp1; pa_marg = np.clip(gp1 - gex, 0, 1) / np.maximum(1e-9, 1 - gex)
    s = a.sh.values; out = f'  {label:26s} x={x} R x{scale:3.1f}: avoid P (total) {100*(s*pa_total).sum()/s.sum():4.1f}% | marginal over existing triggers {100*(s*pa_marg).sum()/s.sum():4.1f}%'
    for c, nm in (('v30tc', 'value30(tick)'), ('mm30c', 'mid-mk'), ('pnl_out_psc', 'outcome')):
        v = a[c].values; ok = np.isfinite(v); bound = -(s[ok] * v[ok]).sum() / 100; real = -(s[ok] * pa_marg[ok] * v[ok]).sum() / 100
        out += f' | {nm}: hindsight ${bound:6.2f} -> realistic ${real:6.2f}'
    print(out)
for scale in (0.7, 1.0, 1.5):
    for x in (1.0, 1.5):
        evalx(H, x, scale, 'HON all (journal flag)')
print('\n  per unit (R x1), $ for the sample period of each unit (v2h/v3h/v7 25.2 h; v7e/v7f 8.7 h):')
for u in hrs:
    for x in (1.0, 1.5):
        evalx(H[H.unit == u], x, 1.0, u)
print('\n=== C. by tick z2 at the match (what the trigger would really have seen), HON')
for x in (1.0, 1.5):
    evalx(H, x, 1.0, 'HON all (TICK flag)', journal_flag=False)
print('\n=== D. $ per unit-day, pooled v2h+v3h+v7 (25.2 h each, same sample as before): hindsight bound vs realistic (x=1, R x1)')
Z = H[H.unit.isin(['maker-v2h', 'maker-v3h', 'maker-v7'])]; nu = 3
for x in (1.0, 1.5):
    a = Z[Z.z2j <= -x]; gp1 = G(a[f'Lz{x}'].values); gex = G(a['Lex'].values); pm = np.clip(gp1 - gex, 0, 1) / np.maximum(1e-9, 1 - gex)
    for c, nm in (('v30tc', 'value30(tick)'), ('mm30c', 'mid-mk'), ('pnl_out_psc', 'outcome')):
        v = a[c].values; ok = np.isfinite(v); s = a.sh.values
        print(f'  x={x} {nm:14s}: hindsight +${-(s[ok]*v[ok]).sum()/100/nu*24/25.2:6.2f}/unit-day | realistic (marginal over own triggers) +${-(s[ok]*pm[ok]*v[ok]).sum()/100/nu*24/25.2:6.2f}/unit-day | shares avoided {100*(s*pm).sum()/Z.sh.sum():4.1f}% of all shares')
