"""ROUND 2 / task 1: per-fill tick validation of the bot's Binance price (read-only on Execution's ticks).
Builds r2_fills.pkl: HON fills inside tick coverage with tick-based gap, bn2, edge, value30 and consistency flags."""
import sys, glob, pickle, math, os, numpy as np, pandas as pd
from scipy.stats import norm
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
EXE = '/private/tmp/claude-501/s/439239089489/scratchpad/debate/execution'; TOX = '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity'
EV = pickle.load(open(f'{EXE}/ev.pkl', 'rb'))
T = []; P = []; cov = []
for f in sorted(glob.glob(f'{EXE}/ticks/*.npz')):
    z = np.load(f); t = z['t']; p = z['p']
    if len(t) == 0: continue
    T.append(t); P.append(p); b = os.path.basename(f)
    if b == 'd3.npz': cov.append((1796256000.0, 1796342400.0))
    else:
        h = int(b.split('_')[1][:2]); lo = 1796342400.0 + h * 3600; cov.append((lo, lo + 3600.0))
t = np.concatenate(T); o = np.argsort(t, kind='stable'); tt = t[o] / 1000.0; pp = np.concatenate(P)[o]
print('ticks', len(tt), 'coverage hours', len(cov))
def S_at(x): return pp[np.clip(np.searchsorted(tt, x, side='right') - 1, 0, len(pp) - 1)]
def covered(a, b): return any(lo <= a and b <= hi for lo, hi in cov)
HONU = ['maker-v2h', 'maker-v3h', 'maker-v7', 'maker-v7e', 'maker-v7f']
F = pd.read_pickle(f'{TOX}/tox_fills.pkl'); F = F[(F.coin == 'btc') & F.unit.isin(HONU)].copy()
M = pd.concat([EV[u]['mm_fill'][['t', 'key', 'side', 'price', 'size', 'ts']].assign(unit=u) for u in HONU])
F = F.merge(M, on=['unit', 'key', 'side', 'price', 'size', 't'], how='left'); print('fills', len(F), 'with ts', F.ts.notna().sum())
Kmap = {u: dict(zip(EV[u]['bn_strike'].key, EV[u]['bn_strike'].K)) for u in HONU}
def sig_at(u, x):
    s = EV[u]['sigma']; i = np.clip(np.searchsorted(s.t.values, x, side='right') - 1, 0, len(s) - 1); return s.sg.values[i]
F['w'] = F.key.str.split('-').str[1].astype(int); F['K'] = [Kmap[u].get(k, np.nan) for u, k in zip(F.unit, F.key)]
F['tq'] = F.t - F.qage; F['ts_s'] = np.where(F.ts.notna(), F.ts / 1000.0, F.t - F.lag_ms / 1000.0)
F['sig_q'] = np.nan; F['sig_f'] = np.nan
for u in HONU:
    m = F.unit == u; F.loc[m, 'sig_q'] = sig_at(u, F.loc[m, 'tq'].values); F.loc[m, 'sig_f'] = sig_at(u, F.loc[m, 't'].values)
F['cov'] = [covered(a - 2.6, b + 31.0) for a, b in zip(F.tq, F.t)]
F = F[F['cov'] & F.K.notna()].copy(); print('fills in tick coverage', len(F), 'shares', F['size'].sum())
d = 0.15; sgn = np.where(F.side == 'U', 1.0, -1.0)
def pup(S, K, sg, tau): return norm.cdf(np.log(S / K) / (sg * 1e-4 * np.sqrt(np.maximum(tau, 0) + 19.5)))
def Sfrom(pu, K, sg, tau): return K * np.exp(norm.ppf(np.clip(pu, 1e-4, 1 - 1e-4)) * sg * 1e-4 * np.sqrt(np.maximum(tau, 0) + 19.5))
def side(pu): return np.where(F.side == 'U', pu, 1 - pu)
def pu_of(pside): return np.where(F.side == 'U', pside, 1 - pside)
# quote time
Sq = S_at(F.tq.values - d); tq_tau = F.w.values + 238 - F.tq.values
F['dSq'] = 1e4 * np.log(Sfrom(pu_of(F.qp.values), F.K.values, F.sig_q.values, tq_tau) / Sq)
F['p_tick_q'] = side(pup(Sq, F.K.values, F.sig_q.values, tq_tau)); F['qmid'] = (F.bb + F.ba) / 2
F['gap_j'] = (F.qp - F.qmid) * 100; F['gap_t'] = (F.p_tick_q - F.qmid) * 100
# fill (notification) time
Sf = S_at(F.t.values - d); tf_tau = F.w.values + 238 - F.t.values
F['dSf'] = 1e4 * np.log(Sfrom(pu_of(F.p.values), F.K.values, F.sig_f.values, tf_tau) / Sf)
# match time edge and +30 s value with the true price
Sm = S_at(F.ts_s.values - d); F['edge_m'] = side(pup(Sm, F.K.values, F.sig_f.values, F.w.values + 238 - F.ts_s.values)) - F.price
S30 = S_at(F.t.values + 30 - d); F['v30t'] = side(pup(S30, F.K.values, F.sig_f.values, F.w.values + 238 - F.t.values - 30)) - F.price
F['edge_t'] = side(pup(Sf, F.K.values, F.sig_f.values, tf_tau)) - F.price
for dd in (0.0, 0.15, 0.3, 0.5, 0.8): F[f'bn2t_{dd}'] = sgn * 1e4 * np.log(S_at(F.t.values - dd) / S_at(F.t.values - dd - 2.0))
F.to_pickle('r2_fills.pkl')
pd.set_option('display.width', 220)
print('\n=== validation of the p -> price inversion: |dSq| (bp) at quote time by unit (0 = bot price equals the tick price)')
for u, g in F.groupby('unit'):
    a = g.dSq.abs(); print(f'  {u:11s} n={len(g):4d} median {a.median():5.2f}  q75 {a.quantile(.75):5.2f}  q90 {a.quantile(.9):5.2f}  share>0.5bp {100*(a>0.5).mean():4.1f}%  (shares {100*(g["size"]*(a>0.5)).sum()/g["size"].sum():4.1f}%)  mean dSq {g.dSq.mean():5.2f}')
print('\n=== bn2: journal vs tick (side-signed bp) for different feed delays d; |diff|>1bp share')
for dd in (0.0, 0.15, 0.3, 0.5, 0.8):
    x = F[f'bn2t_{dd}']; df_ = (F.bn2 - x).abs()
    print(f'  d={dd:3.2f}s median|diff| {df_.median():5.2f}  share>1bp {100*(df_>1).mean():4.1f}%  corr {F.bn2.corr(x):5.3f}')
print('\n=== flags by unit / day (share of shares)')
F['f_gap'] = F.dSq.abs() > 0.5; F['f_gap1c'] = (F.gap_j - F.gap_t).abs() > 1.0; F['f_fill'] = F.dSf.abs() > 0.5; F['f_bn2'] = (F.bn2 - F['bn2t_0.15']).abs() > 1.0
for (u), g in F.groupby('unit'):
    s = g['size']; print(f'  {u:11s} sh {s.sum():6.0f} | dSq>0.5: {100*(s*g.f_gap).sum()/s.sum():4.1f}% | |gap_j-gap_t|>1c: {100*(s*g.f_gap1c).sum()/s.sum():4.1f}% | dSf>0.5: {100*(s*g.f_fill).sum()/s.sum():4.1f}% | |bn2 diff|>1bp: {100*(s*g.f_bn2).sum()/s.sum():4.1f}%')
for dy, g in F.groupby('day'):
    s = g['size']; print(f'  day {dy} sh {s.sum():6.0f} | dSq>0.5: {100*(s*g.f_gap).sum()/s.sum():4.1f}% | gap1c: {100*(s*g.f_gap1c).sum()/s.sum():4.1f}% | dSf>0.5: {100*(s*g.f_fill).sum()/s.sum():4.1f}% | bn2: {100*(s*g.f_bn2).sum()/s.sum():4.1f}%')
