"""Build quote and fill tables from the maker journals (d5/j/<unit>/*/events.jsonl).
Quote = one accepted placement (mm_quote). Its life ends at: its own cancel (same key, side, rung), a replacement on the same rung,
or a fill whose price equals the quote price (real fill time = log time - lag_ms). Late fills (the fill's real time is before
the cancel's log time) are attached to the already-closed quote and flagged late=True.
Writes work/quotes.pkl and work/fills.pkl (pandas)."""
import json, glob, collections, sys, os
import numpy as np
import pandas as pd

D = '/private/tmp/claude-501/s/439239089489/scratchpad/d5/j'
OUT = '/private/tmp/claude-501/s/439239089489/scratchpad/debate/markets/work'
OUTC = json.load(open('/private/tmp/claude-501/s/439239089489/scratchpad/d5/outcomes.json'))
UNITS = ['maker-v7', 'maker-v7e', 'maker-v7f', 'maker-v2h', 'maker-v3h', 'maker-v2']


def load(name):
    recs = []
    marks = []
    settles = {}
    for fn in sorted(glob.glob(f'{D}/{name}/*/events.jsonl')):
        sess = fn.split('/')[-2]
        for line in open(fn):
            if '"mm_quote"' in line or '"mm_cancel"' in line or '"mm_fill"' in line or '"mm_markout"' in line or '"settle"' in line:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                t = r.get('type')
                r['sess'] = sess
                if t in ('mm_quote', 'mm_cancel', 'mm_fill'):
                    recs.append(r)
                elif t == 'mm_markout':
                    marks.append(r)
                elif t == 'settle':
                    settles[r['key']] = r
    return recs, marks, settles


def build(name):
    recs, marks, settles = load(name)
    by = collections.defaultdict(list)
    for r in recs:
        by[(r['key'], r['side'])].append(r)
    quotes, fills = [], []
    for (key, side), evs in by.items():
        evs.sort(key=lambda r: r['t'])
        active = {}      # rung -> quote
        closed = []      # recently closed quotes
        for r in evs:
            t = r['t']
            ty = r['type']
            if ty == 'mm_quote':
                rk = r.get('rung', 0) or 0
                if rk in active:
                    q = active.pop(rk)
                    q['end'] = t
                    q['why'] = 'replaced'
                    closed.append(q)
                q = dict(unit=name, key=key, side=side, rung=rk, t_q=t, price=r['price'], depth=r.get('depth'), p_q=r['p'], eff=r.get('eff'),
                         bb=r.get('bb'), ba=r.get('ba'), rel_q=r.get('rel'), q_ahead=r.get('q'), size=r['size'], end=None, why=None, nfill=0,
                         shares=0.0, re=r.get('re'), sess=r['sess'])
                active[rk] = q
                quotes.append(q)
            elif ty == 'mm_cancel':
                rk = r.get('rung', 0) or 0
                q = active.pop(rk, None)
                if q is not None:
                    q['end'] = t
                    q['why'] = r.get('why')
                    closed.append(q)
            elif ty == 'mm_fill':
                lag = (r.get('lag_ms') or 0) / 1000.0
                rt = t - lag
                hit = None
                for rk, q in active.items():
                    if abs(q['price'] - r['price']) < 1e-9 and q['t_q'] <= rt + 0.05:
                        hit = q
                        break
                late = False
                if hit is None:
                    for q in reversed(closed):
                        if abs(q['price'] - r['price']) < 1e-9 and q['t_q'] <= rt + 0.05 and q['end'] is not None and q['end'] >= rt - 0.05 and t - q['end'] < 6:
                            hit = q
                            late = True
                            break
                f = dict(unit=name, key=key, side=side, price=r['price'], size=r['size'], p=r.get('p'), edge=r.get('edge'), rel=r.get('rel'),
                         bn2=r.get('bn2'), t=t, rt=rt, lag=lag, late=late, sess=r['sess'])
                if hit is not None:
                    f.update(rung=hit['rung'], depth=hit['depth'], p_q=hit['p_q'], bb=hit['bb'], ba=hit['ba'], t_q=hit['t_q'], rel_q=hit['rel_q'],
                             q_ahead=hit['q_ahead'], age=rt - hit['t_q'], linked=True)
                    hit['nfill'] += 1
                    hit['shares'] += r['size']
                    if not late:
                        hit['fill_t'] = rt
                        if hit['shares'] >= hit['size'] - 1e-6:
                            active = {k: v for k, v in active.items() if v is not hit}
                            hit['end'] = rt
                            hit['why'] = 'filled'
                            closed.append(hit)
                else:
                    f['linked'] = False
                fills.append(f)
    # markouts
    mk = collections.defaultdict(list)
    for m in marks:
        mk[(m['key'], m['side'], round(m['price'], 4), m['h'])].append(m)
    F = pd.DataFrame(fills)
    Q = pd.DataFrame(quotes)
    if F.empty:
        return Q, F, settles
    for h in (5, 30):
        col = []
        used = set()
        for _, f in F.iterrows():
            lst = mk.get((f['key'], f['side'], round(f['price'], 4), h), [])
            val = np.nan
            for i, m in enumerate(lst):
                if (id(m) not in used) and abs(m['size'] - f['size']) < 1e-6 and 0 <= m['t'] - f['t'] < h + 4:
                    val = m['d']
                    used.add(id(m))
                    break
            col.append(val)
        F[f'mo{h}'] = col
    F['v30'] = F['edge'] + F['mo30']
    F['v5'] = F['edge'] + F['mo5']
    o = F['key'].map(lambda k: OUTC.get(k))
    F['up_won'] = o
    F['win'] = np.where(F['up_won'].isna(), np.nan, ((F['side'] == 'U') == (F['up_won'] == 1.0)).astype(float))
    F['out'] = F['win'] - F['price']
    F['bbd'] = F['bb'] - F['price']          # below the best bid at placement
    F['fq'] = F['p_q'] - F['price']          # below the fair value at placement
    return Q, F, settles


if __name__ == '__main__':
    allq, allf = [], []
    for u in UNITS:
        if u == 'maker-v2' and '--v2' not in sys.argv:
            continue
        Q, F, S = build(u)
        print(u, 'quotes', len(Q), 'fills', len(F), 'linked', int(F['linked'].sum()) if len(F) else 0, 'late', int(F['late'].sum()) if len(F) else 0, flush=True)
        allq.append(Q)
        allf.append(F)
    pd.concat(allq).to_pickle(f'{OUT}/quotes.pkl')
    pd.concat(allf).to_pickle(f'{OUT}/fills.pkl')
