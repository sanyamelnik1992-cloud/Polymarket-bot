import sys; sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import *
df = load()
print('rows', len(df), df['unit'].value_counts().to_dict())
base = df[df['v30'].notna()].copy()
print('=== baseline per unit (fills with mo30), by regime')
for u in ['maker-live', 'maker-v2', 'maker-v2h', 'maker-v3h', 'maker-v7', 'maker-v7e', 'maker-v7f']:
    g = base[base['unit'] == u]
    print(fmt(g, u + ' all'))
    for nm, m in (('calm', ~g['hot']), ('hot', g['hot'])):
        if m.sum() > 0: print('   ' + fmt(g[m], u + ' ' + nm))
H = base[base['unit'].isin(HON)]
print(fmt(H, 'HONEST pool'))
print('=== sigma at fill by unit-days'); print(base.groupby(['unit', 'day'])['sigma'].agg(['count', 'median', 'min', 'max']).round(2).to_string())

print('\n=== bn2 sign check: corr of bn2 with edge, mo30, dpu10 (up fair change over last 10 s) by side')
for u in ['maker-v2', 'maker-v7', 'maker-live']:
    for s in 'UD':
        g = base[(base['unit'] == u) & (base['side'] == s)]
        print(u, s, len(g), 'corr(bn2,edge)=%.3f' % g['bn2'].corr(g['edge']), 'corr(bn2,dpu5)=%.3f' % g['bn2'].corr(g['dpu5']),
              'corr(bn2,dpu10)=%.3f' % g['bn2'].corr(g['dpu10']), 'corr(bn2,mo30)=%.3f' % g['bn2'].corr(g['mo30']), 'mean bn2 %.2f' % g['bn2'].mean())
print('=== p vs mid: our p for side token vs mid-side: mean gap by unit')
print(base.groupby('unit')['gap'].agg(['mean', 'std', 'count']).round(4))
print('=== fill fraction with lag<0 / lag distribution'); print(base.groupby('unit')['lag_ms'].describe().round(0))
print('=== rel distribution'); print(base.groupby('unit')['rel'].describe().round(0))
print('=== price distribution'); print(base.groupby('unit')['price'].describe().round(3))
print('=== duplicates check: same key,side,t,size across sessions per unit')
dup = base.duplicated(['unit', 'key', 'side', 'price', 'size', 't'], keep=False).sum(); print('dup rows', dup)
