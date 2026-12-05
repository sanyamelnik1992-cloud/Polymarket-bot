import sys, json, glob, os, bisect, collections
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/debate/toxicity')
from ana import *
D5 = '/private/tmp/claude-501/s/439239089489/scratchpad/d5'
UN = ['maker-live', 'maker-v2', 'maker-v2h', 'maker-v3h', 'maker-v7', 'maker-v7e', 'maker-v7f']
def intervals(unit, sess):
    path = f'{D5}/j/{unit}/{sess}/events.jsonl'
    openq = {}; out = []; fvl = collections.defaultdict(list)
    def close(k, t, why):
        q = openq.pop(k, None)
        if q is not None:
            q['t1'] = t; q['why'] = why; out.append(q)
    last_key = None
    for line in open(path):
        try: r = json.loads(line)
        except Exception: continue
        ty = r.get('type'); t = r.get('t')
        if ty == 'fv':
            fvl[r['key']].append((t, r['mid'], r['p']))
        elif ty == 'mm_quote':
            if r['key'].split('-')[0] != 'btc': continue
            k = (r['key'], r['side'], r.get('rung', 0))
            close(k, t, 'requote')
            openq[k] = dict(unit=unit, sess=sess, key=r['key'], side=r['side'], rung=r.get('rung', 0), t0=t, price=r['price'], size=r['size'],
                            qp=r.get('p'), bb=r.get('bb'), ba=r.get('ba'), rel0=r.get('rel'), q=r.get('q'), filled=0.0)
        elif ty == 'mm_cancel':
            k = (r['key'], r['side'], r.get('rung', 0))
            if k in openq: close(k, t, 'cancel:' + str(r.get('why')))
        elif ty == 'mm_fill':
            for k, q in list(openq.items()):
                if k[0] == r['key'] and k[1] == r['side'] and abs(q['price'] - r['price']) < 1e-9:
                    q['filled'] += r['size']
                    if q['filled'] >= 0.99 * q['size']: close(k, t, 'filled')
                    break
        # window end: close everything of keys older than 330 s
        if t is not None:
            for k in list(openq):
                ws = int(k[0].split('-')[1])
                if t > ws + 330: close(k, ws + 300, 'wend')
    for k in list(openq): close(k, openq[k]['t0'] + 1, 'eof')
    return out, fvl
rows = []; chk = []
for u in UN:
    for sd in sorted(glob.glob(f'{D5}/j/{u}/*')):
        sess = os.path.basename(sd)
        if not os.path.exists(sd + '/events.jsonl'): continue
        iv, fvl = intervals(u, sess)
        # validate bb/ba token for D quotes (sample)
        for q in iv[:4000:7]:
            if q['key'] in fvl and q['bb'] is not None and q['ba'] is not None:
                ft = [x[0] for x in fvl[q['key']]]; i = bisect.bisect_right(ft, q['t0']) - 1
                if i >= 0 and q['t0'] - ft[i] < 15:
                    mid_up = fvl[q['key']][i][1]; p_up = fvl[q['key']][i][2]
                    chk.append((q['side'], abs((q['bb']+q['ba'])/2 - mid_up), abs((q['bb']+q['ba'])/2 - (1-mid_up)), abs(q['qp'] - p_up), abs(q['qp'] - (1-p_up))))
        rows += iv
I = pd.DataFrame(rows)
I['dur'] = (I['t1'] - I['t0']).clip(lower=0, upper=300)
I['qmid'] = (I['bb'] + I['ba'])/2; I['qgap'] = (I['qp'] - I['qmid'])*100
c = pd.DataFrame(chk, columns=['side','bbba_vs_midUp','bbba_vs_1-midUp','qp_vs_pUp','qp_vs_1-pUp'])
print('=== validation of bb/ba and p token for quotes (median abs diff, by side)'); print(c.groupby('side').median().round(4))
# ---- attach fills (value) to intervals
df = load(); F = df[df['v30'].notna()].copy()
F['vusd'] = F['size']*F['v30']; F['ousd'] = F['pnl_out']; F['mmusd'] = F['size']*F['mm30']
I = I.reset_index(drop=True); I['f_sh'] = 0.0; I['f_v'] = 0.0; I['f_o'] = 0.0; I['f_mm'] = 0.0
idx = collections.defaultdict(list)
for i, r in I.iterrows(): idx[(r.unit, r.sess, r.key, r.side, round(r.price, 4))].append(i)
t0s = I['t0'].values; t1s = I['t1'].values
for r in F.itertuples():
    lst = idx.get((r.unit, r.sess, r.key, r.side, round(r.price, 4)), [])
    best = None
    for i in lst:
        if t0s[i] - 1e-6 <= r.t <= t1s[i] + 2.0: best = i
    if best is not None:
        I.at[best, 'f_sh'] += r.size; I.at[best, 'f_v'] += r.vusd; I.at[best, 'f_o'] += r.ousd; I.at[best, 'f_mm'] += (r.mmusd if r.mmusd == r.mmusd else 0)
I['win'] = I['key'].str.split('-').str[1].astype(int)
I.to_pickle(f'{OUTD}/intervals.pkl')
print('intervals', len(I), ' fills matched shares', I['f_sh'].sum(), 'of', F['size'].sum())
hon = I[I['unit'].isin(HON)]
def expo(d, by, bins, tag):
    d = d.copy(); d['b'] = pd.cut(d[by], bins, right=False)
    print(f'--- {tag} by {by}  (exposure-adjusted; quote-hours, filled shares/quote-hour, value30 $/quote-hour, v30 c/sh of fills, outcome c/sh)')
    for b, x in d.groupby('b', observed=True):
        h = x['dur'].sum()/3600; sh = x['f_sh'].sum()
        if h < 0.05: continue
        print(f'   {str(b):14s} quotes {len(x):6d} hrs {h:7.2f} | sh/hr {sh/h:6.2f} | v30 $/hr {x["f_v"].sum()/h:6.3f} | mid-mk $/hr {x["f_mm"].sum()/h:6.3f} | out $/hr {x["f_o"].sum()/h:6.3f} | v30 {100*x["f_v"].sum()/max(sh,1e-9):6.2f} c/sh  out {100*x["f_o"].sum()/max(sh,1e-9):6.2f}')
for nm, d in [('HON', hon), ('V2calm(26Nov-2Dec)', I[(I['unit']=='maker-v2') & (I['t0'] < 1796256000)]), ('LIVE', I[I['unit']=='maker-live']), ('V2hot(3-4Dec)', I[(I['unit']=='maker-v2') & (I['t0'] >= 1796256000)])]:
    print('\n########', nm)
    expo(d, 'qgap', [-50, -4, -2, 0, 2, 4, 6, 50], nm)
    expo(d, 'rel0', [0, 60, 100, 130, 160, 190, 240], nm)
    expo(d, 'price', [0, 0.2, 0.35, 0.5, 0.65, 0.8, 1.0], nm)
