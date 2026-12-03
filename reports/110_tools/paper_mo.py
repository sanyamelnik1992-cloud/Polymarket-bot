"""Every maker journal (live + paper): fills, result by outcome, and the low-noise estimate: fair value 30 s after the fill minus price paid."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r110 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import json, glob, collections, math, sys
D = DATA
def load(name):
    fills, settles = [], {}
    for d in sorted(glob.glob(f'{D}/{name}/*/events.jsonl')):
        pend = []
        for line in open(d):
            try: r = json.loads(line)
            except Exception: continue
            t = r.get('type')
            if t == 'mm_fill':
                f = dict(key=r['key'], side=r['side'], price=r['price'], size=r['size'], p=r.get('p'), edge=r.get('edge'), rel=r.get('rel'),
                         bn2=r.get('bn2'), t=r['t'], lag=r.get('lag_ms'))
                fills.append(f); pend.append(f)
            elif t == 'mm_markout':
                for f in reversed(pend):
                    if f['key'] == r['key'] and f['side'] == r['side'] and abs(f['price'] - r['price']) < 1e-9 and abs(f['size'] - r['size']) < 1e-6 and ('mo%d' % r['h']) not in f and r['t'] - f['t'] < r['h'] + 3:
                        f['mo%d' % r['h']] = r['d']; break
            elif t == 'settle':
                settles[r['key']] = r
    return fills, settles
def stats(name, fills, settles, t0=None, t1=None, keys=None):
    rs = [f for f in fills if f['key'] in settles and (t0 is None or f['t'] >= t0) and (t1 is None or f['t'] < t1) and (keys is None or f['key'] in keys)]
    sh = sum(f['size'] for f in rs)
    if not sh:
        print('%-22s no fills' % name); return
    pnl = sum(((1.0 if (settles[f['key']]['winner'] == 'Up') == (f['side'] == 'U') else 0.0) - f['price']) * f['size'] for f in rs)
    def w(k):
        xs = [(f[k], f['size']) for f in rs if f.get(k) is not None]
        return 100 * sum(a * b for a, b in xs) / max(1e-9, sum(b for _, b in xs))
    ev30 = [(f['edge'] + f['mo30'], f['size'], f['key']) for f in rs if f.get('edge') is not None and f.get('mo30') is not None]
    m = sum(a * b for a, b, _ in ev30) / max(1e-9, sum(b for _, b, _ in ev30))
    # t-stat of the per-window sums of (edge+mo30)*size
    byw = collections.defaultdict(float); shw = collections.defaultdict(float)
    for a, b, k in ev30:
        byw[k] += a * b; shw[k] += b
    xs = list(byw.values()); n = len(xs)
    mu = sum(xs) / n; sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / max(1, n - 1)); tt = mu / (sd / math.sqrt(n)) if sd > 0 else 0
    wins = collections.defaultdict(float)
    for f in rs:
        wins[f['key']] += ((1.0 if (settles[f['key']]['winner'] == 'Up') == (f['side'] == 'U') else 0.0) - f['price']) * f['size']
    xs2 = list(wins.values()); n2 = len(xs2); mu2 = sum(xs2) / n2; sd2 = math.sqrt(sum((x - mu2) ** 2 for x in xs2) / max(1, n2 - 1)); t2 = mu2 / (sd2 / math.sqrt(n2)) if sd2 > 0 else 0
    print('%-22s windows %4d fills %5d shares %7.0f | by outcome $%8.2f = %6.2f c/sh (t %5.2f) | edge at fill %5.2f c, +5s %6.2f, +30s %6.2f -> value 30 s later minus price: %6.2f c/sh (t %5.2f) = $%7.2f' % (
        name, n2, len(rs), sh, pnl, 100 * pnl / sh, t2, w('edge'), w('mo5'), w('mo30'), 100 * m, tt, m * sh))
    return rs
if __name__ == '__main__':
    allf = {}
    for name in ('journal-maker-live', 'journal-maker-v2h', 'journal-maker-v3h', 'journal-maker-v7', 'journal-maker-v2', 'journal-maker-v2f', 'journal-maker-v3',
                 'journal-maker-v4', 'journal-maker-v5', 'journal-maker-v6', 'journal-maker', 'journal-maker-safe'):
        fills, settles = load(name)
        allf[name] = (fills, settles)
        if not fills:
            print('%-22s no fills yet' % name.replace('journal-', ''))
            continue
        stats(name.replace('journal-', ''), fills, settles)
    # common windows live vs v2
    lf, ls = allf['journal-maker-live']; pf, ps = allf['journal-maker-v2']
    common = set(f['key'] for f in lf) & set(f['key'] for f in pf)
    print('--- common windows live & paper v2:', len(common))
    stats('live (common)', lf, ls, keys=common); stats('paper v2 (common)', pf, ps, keys=common)
    import pickle
    pickle.dump(allf, open(W + '/allfills.pkl', 'wb'))
