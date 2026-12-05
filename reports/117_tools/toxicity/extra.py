import sys; sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import *
df = load()
base = df[df['v30'].notna()].copy()
base['hon'] = base['unit'].isin(HON)
for c in ['v30','mo30','pnl_out_ps','mm30','edge']: base[c+'c'] = base[c]*100
base['stale'] = (base['edge']<0)*1.0
base['cush'] = (base['qp']-base['price'])*100
base['mid_side'] = base['p_side_mid']
base['vcal'] = ((base['mid_side']-base['price']) + 0.24*base['gap'])*100       # report-115 calibration: outcome - mid = 0.24 (fair - mid), evaluated at the fill
base['qmid'] = (base['bb']+base['ba'])/2
base['qgap'] = (base['qp']-base['qmid'])*100
base['z2'] = base['bn2']/(base['sigma']*np.sqrt(2))
base['dps30c'] = base['dps30']*100; base['dps60c'] = base['dps60']*100
DS = {'HON': base[base['hon']], 'V2calm': base[(base['unit']=='maker-v2') & (~base['hot'])], 'LIVE': base[base['unit']=='maker-live'], 'V2hot': base[(base['unit']=='maker-v2') & (base['hot'])]}
def row(x, tag, cols=('edgec','mo30c','v30c','mm30c','vcal','pnl_out_psc')):
    nw = x['win'].nunique(); sh = x['size'].sum(); s = f'{tag:16s} win {nw:4d} sh {sh:6.0f} |'
    for c in cols:
        m, se, _, _ = cl_mean(x, c); s += f' {c[:-1] if c.endswith("c") else c} {m:6.2f}({se:4.2f})'
    return s
print('=== A. model-free vs model-based value per dataset (c/share, se in brackets, clustered by window)')
for n, d in DS.items(): print(row(d, n))
print('   vcal = (mid - price) + 0.24*(fair - mid) at the fill (report-115 calibration of the fair value)')
print('\n=== B. quote-time gap qgap = our fair - mid of the token book at placement (c)  [EX-ANTE]')
for n, d in DS.items():
    d = d.copy(); d['b'] = pd.cut(d['qgap'], [-50, -4, -2, -1, 0, 1, 2, 4, 50], right=False)
    print(' [%s]' % n)
    for b, x in d.groupby('b', observed=True):
        if x['size'].sum() >= 40: print('   ' + row(x, str(b), cols=('v30c','mm30c','pnl_out_psc')))
print('\n=== C. trend of OUR token fair over the last 30 / 60 s (c, negative = falling)  [known before the fill]')
for col in ['dps30c', 'dps60c']:
    for n, d in DS.items():
        d = d.copy(); d['b'] = pd.cut(d[col], [-100, -8, -4, -2, 0, 2, 4, 8, 100], right=False)
        print(' [%s %s]' % (n, col))
        for b, x in d.groupby('b', observed=True):
            if x['size'].sum() >= 40: print('   ' + row(x, str(b), cols=('v30c','mm30c','pnl_out_psc')))
print('\n=== D. adverse flow in sigma units z2 = bn2 / (sigma*sqrt(2)); bn2 is side-signed (negative = against our side)')
for n, d in DS.items():
    d = d.copy(); d['b'] = pd.cut(d['z2'], [-99, -2, -1, -0.4, 0.4, 1, 2, 99], right=False)
    print(' [%s]' % n)
    for b, x in d.groupby('b', observed=True):
        if x['size'].sum() >= 40: print('   ' + row(x, str(b), cols=('v30c','mm30c','pnl_out_psc')) + ' stale %4.1f%%' % (100*x.loc[x['stale']==1,'size'].sum()/x['size'].sum()))
print('\n=== E. stale share and v30 by QUOTE AGE at fill (time the resting quote at this price had been in the book)')
for n, d in DS.items():
    d = d.copy(); d['b'] = pd.cut(d['qage'], [0, 1, 2, 4, 8, 16, 1000], right=False)
    print(' [%s]' % n)
    for b, x in d.groupby('b', observed=True):
        if x['size'].sum() >= 40: print('   ' + row(x, str(b), cols=('edgec','v30c','mm30c')) + ' stale %4.1f%%' % (100*x.loc[x['stale']==1,'size'].sum()/x['size'].sum()))
print('\n=== F. stale vs non-stale by cushion at placement (c), HON + LIVE-like ladder-free units (v2h/v3h/live)')
for n, d in [('HON', DS['HON']), ('LIVE', DS['LIVE'])]:
    d = d.copy(); d['b'] = pd.cut(d['cush'], [-5, 2, 3, 4, 6, 9, 14, 60], right=False)
    print(' [%s]' % n)
    for b, x in d.groupby('b', observed=True):
        if x['size'].sum() >= 40: print('   ' + row(x, str(b), cols=('edgec','v30c','pnl_out_psc')) + ' stale %4.1f%%' % (100*x.loc[x['stale']==1,'size'].sum()/x['size'].sum()))
print('\n=== G. mo30 persistence: HON fills, p path AFTER the 30 s mark (does the drift continue?) fpu60-fpu30 in c, by stale')
h = DS['HON'].copy(); h['dr'] = (h['fpu60']-h['fpu30'])*100
for nm, x in [('all', h), ('stale', h[h['stale']==1]), ('non-stale', h[h['stale']==0])]:
    m, se, _, _ = cl_mean(x, 'dr'); print(f'   {nm:10s} n={x["dr"].notna().sum():5d} mean drift 30->60 s {m:5.2f} c (se {se:4.2f})')
