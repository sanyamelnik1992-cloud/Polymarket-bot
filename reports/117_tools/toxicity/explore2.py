import sys; sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import *
df = load()
base = df[df['v30'].notna()].copy()
base['hon'] = base['unit'].isin(HON)
groups = {'HON': base[base['hon']], 'LIVE(calm)': base[base['unit']=='maker-live'], 'V2 calm': base[(base['unit']=='maker-v2') & (~base['hot'])], 'V2 hot': base[(base['unit']=='maker-v2') & (base['hot'])]}
def fmt2(d, tag):
    nw, sh, out = line(d, cols=('edge','mo30','v30','mm30','pnl_out_ps'))
    return f'{tag:14s} win {nw:4d} sh {sh:6.0f} | edge {out["edge"][0]:5.2f} mo30 {out["mo30"][0]:5.2f} v30 {out["v30"][0]:5.2f}(se {out["v30"][1]:4.2f}) mm30 {out["mm30"][0]:5.2f}(se {out["mm30"][1]:4.2f}) out {out["pnl_out_ps"][0]:5.2f}(se {out["pnl_out_ps"][1]:4.2f})'
def tab2(by, bins, tags=None, minsh=40):
    print(f'\n######## by {by}  (c/share; clustered by window)')
    for gn, g in groups.items():
        print('  [%s]' % gn)
        g = g.copy(); g['_b'] = pd.cut(g[by], bins, right=False)
        for b, x in g.groupby('_b', observed=True):
            if x['size'].sum() < minsh: continue
            print('   ' + fmt2(x, str(b)))
tab2('rel', [0, 60, 100, 130, 160, 185, 215])
tab2('bn2', [-99, -3, -1.5, -0.5, 0.5, 1.5, 3, 99])
tab2('dps10', [-9, -0.05, -0.02, -0.01, 0.0, 0.01, 0.02, 9])
tab2('price', [0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 1.0])
base['inv'] = np.select([(base['hist_same']<=0.011)&(base['hist_opp']<=0.011), (base['hist_same']>0.011)&(base['hist_opp']<=0.011), (base['hist_same']<=0.011)&(base['hist_opp']>0.011)], ['1 first', '2 add-same(one side)', '3 other side held'], '4 both held, add')
groups = {k: v.assign(inv=base.loc[v.index,'inv']) for k, v in groups.items()}
print('\n######## by inventory state at fill')
for gn, g in groups.items():
    print('  [%s]' % gn)
    for b, x in g.groupby('inv'):
        print('   ' + fmt2(x, b))
print('\n######## by since_pull (s)')
tab2('since_pull', [0, 2, 5, 10, 30, 60, 1e9], minsh=30)
print('\n######## by q (queue ahead of us at quote time, shares)')
tab2('q', [0, 50, 200, 500, 1000, 2000, 1e9], minsh=30)
print('\n######## by quote age at fill (s)')
tab2('qage', [0, 2, 5, 10, 20, 40, 1e9], minsh=30)
print('\n######## by gap = fair - mid (our token)')
tab2('gap', [-1, -0.06, -0.03, -0.01, 0.01, 0.03, 0.06, 1], minsh=30)
