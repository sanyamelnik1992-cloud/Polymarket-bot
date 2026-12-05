import sys; sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import *
from scipy.stats import rankdata
df = load()
base = df[df['v30'].notna()].copy()
base['hon'] = base['unit'].isin(HON)
base['adist'] = (base['p']-0.5).abs(); base['pdist'] = (base['price']-0.5).abs()
base['inv'] = np.select([(base['hist_same']<=0.011)&(base['hist_opp']<=0.011), (base['hist_same']>0.011)&(base['hist_opp']<=0.011), (base['hist_same']<=0.011)&(base['hist_opp']>0.011)], [1, 2, 3], 4)
base['i_add'] = (base['inv']==2)*1.0; base['i_opp'] = (base['inv']==3)*1.0; base['i_both'] = (base['inv']==4)*1.0
base['lq'] = np.log1p(base['q']); base['spr'] = (base['ba']-base['bb']).clip(0, 0.2)
base['sp60'] = base['since_pull'].clip(upper=60).fillna(60)
base['pl30'] = (base['pulls30']>=1)*1.0
base['cush'] = (base['qp']-base['price'])*100        # fair - our price at quote time (c)  [ex-ante]
base['stale'] = (base['edge']<0)*1.0
base['v30c'] = base['v30']*100; base['outc'] = base['pnl_out_ps']*100; base['mo30c'] = base['mo30']*100
base['hr'] = base['t_utc'].dt.hour
base['sigma_f'] = base['sigma']
DS = {'HON': base[base['hon']], 'V2calm': base[(base['unit']=='maker-v2') & (~base['hot'])], 'LIVE': base[base['unit']=='maker-live'], 'V2hot': base[(base['unit']=='maker-v2') & (base['hot'])]}
def auc(x, y):
    m = x.notna() & y.notna(); x = x[m]; y = y[m]
    n1 = (y==1).sum(); n0 = (y==0).sum()
    if n1<10 or n0<10: return np.nan
    r = rankdata(x); return (r[y.values==1].sum() - n1*(n1+1)/2)/(n1*n0)
feats = ['rel','price','adist','q','qage','spr','cush','hist_same','hist_opp','sp60','pulls30','sigma_f','depth','rung']
print('=== (i) univariate AUC for STALE (edge<0 at fill) and for TOXIC (v30 < -3c) from EX-ANTE features (0.5 = no information); 0.5 +- ~0.05 is noise at these n')
print('%-8s' % 'dataset' + ''.join('%9s' % f for f in feats))
for tgt in ['stale', 'toxic']:
    print('target', tgt)
    for n, d in DS.items():
        d = d.copy(); d['toxic'] = (d['v30c'] < -3)*1.0
        print('%-8s' % n + ''.join('%9.3f' % auc(d[f], d[tgt]) if d[f].notna().sum()>30 else '%9s' % '-' for f in feats))
print('   (bn2 / gap / dps10 are FILL-TIME, for reference:)')
for n, d in DS.items():
    d = d.copy(); d['toxic'] = (d['v30c'] < -3)*1.0
    print('%-8s stale: AUC(bn2)=%.3f AUC(gap)=%.3f AUC(lag_ms)=%.3f | toxic: AUC(bn2)=%.3f AUC(gap)=%.3f AUC(lag_ms)=%.3f' % (n, auc(d['bn2'], d['stale']), auc(d['gap'], d['stale']), auc(d['lag_ms'], d['stale']), auc(d['bn2'], d['toxic']), auc(d['gap'], d['toxic']), auc(d['lag_ms'], d['toxic'])))
print('\nstale share of shares: ' + ' | '.join('%s %.1f%%' % (n, 100*d.loc[d['stale']==1,'size'].sum()/d['size'].sum()) for n, d in DS.items()))
print('stale / non-stale v30: ' + ' | '.join('%s %.1f / %.1f' % (n, cl_mean(d[d['stale']==1],'v30c')[0], cl_mean(d[d['stale']==0],'v30c')[0]) for n, d in DS.items()))

# ---- OOS linear model
X = ['rel','price','adist','lq','qage','spr','cush','i_add','i_opp','i_both','sp60','pl30']
def prep(d):
    d = d.copy()
    for c in ['qage','spr','cush','lq']: d[c] = d[c].fillna(d[c].median() if d[c].notna().any() else 0)
    return d
def fit(d, y):
    d = prep(d); mu = d[X].mean(); sd = d[X].std().replace(0,1)
    Z = ((d[X]-mu)/sd).values; Z = np.column_stack([np.ones(len(Z)), Z]); w = d['size'].values
    b = np.linalg.solve(Z.T @ (Z*w[:,None]) + 1e-3*np.eye(Z.shape[1]), Z.T @ (w*d[y].values)); return b, mu, sd
def predict(m, d):
    b, mu, sd = m; d = prep(d); Z = ((d[X]-mu)/sd).values; Z = np.column_stack([np.ones(len(Z)), Z]); return Z @ b
def oos(train, test, y):
    m = fit(train, y); t = prep(test).copy(); t['pred'] = predict(m, test)
    # calibration slope of realised on predicted, cluster-robust
    r, N, G = wls_cl(t, y, ['pred'])
    w = t['size']; mu = (w*t[y]).sum()/w.sum()
    sse = (w*(t[y]-t['pred'])**2).sum(); sst = (w*(t[y]-(w*t[y]).sum()/w.sum())**2).sum()
    return r['pred'], 1 - sse/sst
print('\n=== (ii) multi-feature EX-ANTE linear model, trained on one set, tested on another. slope = realised on predicted (1 = calibrated, 0 = no info); t cluster-robust by window')
hon = DS['HON']
combos = [('HON even -> HON odd', hon[hon['wpar']==0], hon[hon['wpar']==1]), ('HON odd -> HON even', hon[hon['wpar']==1], hon[hon['wpar']==0]),
          ('HON -> V2calm', hon, DS['V2calm']), ('HON -> LIVE', hon, DS['LIVE']), ('V2calm -> HON', DS['V2calm'], hon), ('V2calm -> LIVE', DS['V2calm'], DS['LIVE']),
          ('V2calm even -> odd', DS['V2calm'][DS['V2calm']['wpar']==0], DS['V2calm'][DS['V2calm']['wpar']==1]),
          ('HON 3Dec -> 4Dec', hon[hon['day']=='12-03'], hon[hon['day']=='12-04'])]
for y in ['v30c', 'stale']:
    print('target', y)
    for nm, a, b in combos:
        (s, se, t), r2 = oos(a, b, y)
        print(f'   {nm:22s} slope {s:6.2f} (se {se:5.2f}, t {t:5.2f})  OOS R2 {r2:6.3f}')
# ---- coefficient table on HON (standardised) for reference
d = prep(hon); mu = d[X].mean(); sd = d[X].std().replace(0,1); d2 = d.copy(); d2[X] = (d[X]-mu)/sd
r, N, G = wls_cl(d2, 'v30c', X)
print('\nHON v30c ~ standardised ex-ante features: ' + ', '.join(f'{k} {v[0]:.2f} (t {v[2]:.1f})' for k, v in r.items()))
d = prep(DS['V2calm']); mu = d[X].mean(); sd = d[X].std().replace(0,1); d2 = d.copy(); d2[X] = (d[X]-mu)/sd
r, N, G = wls_cl(d2, 'v30c', X)
print('V2calm v30c ~ standardised ex-ante features: ' + ', '.join(f'{k} {v[0]:.2f} (t {v[2]:.1f})' for k, v in r.items()))

print('\n=== (iii) ladder units by rung and by quote-time cushion (fair - our price at placement)')
lad = base[base['unit'].isin(['maker-v7','maker-v7e','maker-v7f'])]
for u in ['maker-v7','maker-v7e','maker-v7f']:
    g = lad[lad['unit']==u]
    print(u)
    for r_, x in g.groupby('rung'): 
        nw, sh, out = line(x)
        print(f'    rung {int(r_)}: win {nw:3d} sh {sh:6.0f} | v30 {out["v30"][0]:6.2f} (se {out["v30"][1]:4.2f}) | out {out["pnl_out_ps"][0]:6.2f} (se {out["pnl_out_ps"][1]:5.2f}) | stale {100*x.loc[x["stale"]==1,"size"].sum()/x["size"].sum():4.1f}% | edge {out["edge"][0]:5.2f}')
print('ladder pooled by cushion at placement (c):')
lad2 = lad.copy(); lad2['cb'] = pd.cut(lad2['cush'], [-5, 3, 4, 5, 6, 8, 10, 40], right=False)
for b, x in lad2.groupby('cb', observed=True):
    nw, sh, out = line(x); print(f'    {str(b):12s} win {nw:3d} sh {sh:6.0f} | v30 {out["v30"][0]:6.2f} (se {out["v30"][1]:4.2f}) | out {out["pnl_out_ps"][0]:6.2f} | stale {100*x.loc[x["stale"]==1,"size"].sum()/x["size"].sum():4.1f}%')

print('\n=== (iv) window class (HON units separately): both sides filled vs one side only; outcome $ and v30 $ (sum size*v30)')
for u in HON:
    g = base[base['unit']==u].copy()
    # window-level: sides filled
    sd_ = g.groupby('win')['side'].nunique().rename('ns'); g = g.join(sd_, on='win')
    for ns, x in g.groupby('ns'):
        nw, sh, out = line(x)
        print(f'  {u:11s} {"both sides" if ns==2 else "one side  "} win {nw:3d} sh {sh:6.0f} | v30 {out["v30"][0]:6.2f} c/sh = ${x["size"].mul(x["v30"]).sum():7.2f} | outcome {out["pnl_out_ps"][0]:6.2f} c/sh = ${x["pnl_out"].sum():7.2f}')
print('\n=== (v) HON by lag_ms (honest-broker notification delay) and by sigma')
h = DS['HON'].copy()
h['lb'] = pd.cut(h['lag_ms'], [0, 300, 700, 1200, 2000, 1e5], right=False)
for b, x in h.groupby('lb', observed=True):
    nw, sh, out = line(x); print(f'    lag {str(b):14s} win {nw:3d} sh {sh:6.0f} | edge {out["edge"][0]:5.2f} mo30 {out["mo30"][0]:5.2f} v30 {out["v30"][0]:6.2f} (se {out["v30"][1]:4.2f}) | out {out["pnl_out_ps"][0]:6.2f} | stale {100*x.loc[x["stale"]==1,"size"].sum()/x["size"].sum():4.1f}%')
h['sb'] = pd.cut(h['sigma'], [0, 1.8, 2.3, 3.0, 9], right=False)
for b, x in h.groupby('sb', observed=True):
    nw, sh, out = line(x); print(f'    sigma {str(b):12s} win {nw:3d} sh {sh:6.0f} | edge {out["edge"][0]:5.2f} mo30 {out["mo30"][0]:5.2f} v30 {out["v30"][0]:6.2f} (se {out["v30"][1]:4.2f}) | out {out["pnl_out_ps"][0]:6.2f} | stale {100*x.loc[x["stale"]==1,"size"].sum()/x["size"].sum():4.1f}%')
print('\n=== (vi) V2 plain by day and by sigma (regime dependence of the SAME rule on the kind broker)')
v2 = base[base['unit']=='maker-v2'].copy()
for dday, x in v2.groupby('day'):
    nw, sh, out = line(x); print(f'    {dday} win {nw:3d} sh {sh:6.0f} | sigma med {x["sigma"].median():4.2f} | edge {out["edge"][0]:5.2f} mo30 {out["mo30"][0]:5.2f} v30 {out["v30"][0]:6.2f} (se {out["v30"][1]:4.2f}) | out {out["pnl_out_ps"][0]:6.2f} (se {out["pnl_out_ps"][1]:5.2f})')
v2['sb'] = pd.cut(v2['sigma'], [0, 0.6, 0.9, 1.3, 2.0, 3.0, 9], right=False)
for b, x in v2.groupby('sb', observed=True):
    nw, sh, out = line(x); print(f'    sigma {str(b):12s} win {nw:3d} sh {sh:6.0f} | edge {out["edge"][0]:5.2f} mo30 {out["mo30"][0]:5.2f} v30 {out["v30"][0]:6.2f} (se {out["v30"][1]:4.2f}) | stale {100*x.loc[x["stale"]==1,"size"].sum()/x["size"].sum():4.1f}%')
print('\n=== (vii) clock: V2calm and LIVE by UTC 6-hour block')
for n in ['V2calm', 'LIVE']:
    d = DS[n].copy(); d['hb'] = pd.cut(d['hr'], [0, 6, 12, 18, 24], right=False)
    for b, x in d.groupby('hb', observed=True):
        nw, sh, out = line(x); print(f'    {n:7s} {str(b):9s} win {nw:3d} sh {sh:6.0f} | v30 {out["v30"][0]:6.2f} (se {out["v30"][1]:4.2f}) | out {out["pnl_out_ps"][0]:6.2f} (se {out["pnl_out_ps"][1]:5.2f})')
