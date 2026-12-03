"""Binance spot / futures path around the exact match time (ms) of the public trades that filled the PAPER makers' bids (real taker trades)."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import json, glob, numpy as np, math, collections, sys
from ticks import load, at
D = DATA
ts, ps = load('spot'); tf, pf = load('fut')
T0, T1 = ts[0] + 60000, ts[-1] - 60000
F = []
for name in ('journal-maker-v2', 'journal-maker-v4', 'journal-maker-v5', 'journal-maker-v6', 'journal-maker-v2f', 'journal-maker-v3'):
    for d in sorted(glob.glob(f'{D}/{name}/*/events.jsonl')):
        last = None
        for line in open(d):
            if '"fill"' not in line and '"mm_fill"' not in line and '"mm_markout"' not in line: continue
            r = json.loads(line)
            if r['type'] == 'fill' and T0 < r['ts'] < T1:
                last = dict(bot=name[14:], ts=float(r['ts']), side=r['side'], price=r['price'], size=r['size'], key=r['key'])
                F.append(last)
            elif r['type'] == 'mm_fill' and last is not None and last['key'] == r['key'] and abs(r['t'] * 1000 - last['ts']) < 3000:
                last.update(edge=r.get('edge'), rel=r.get('rel'), p=r.get('p'))
            elif r['type'] == 'mm_markout' and r['h'] == 30:
                for f in reversed(F[-12:]):
                    if f['key'] == r['key'] and f['side'] == r['side'] and abs(f['price'] - r['price']) < 1e-9 and 'mo30' not in f:
                        f['mo30'] = r['d']; break
print('paper fills on 1-2 Dec with ms match time:', len(F), dict(collections.Counter(f['bot'] for f in F)))
# de-duplicate the same public trade hitting several paper twins (same ms, side, price)
seen = {}
for f in F:
    seen.setdefault((round(f['ts']), f['side'], f['price']), f)
U = list(seen.values())
print('unique taker trades (by ms, side, price):', len(U))
offs = [-5000, -3000, -2000, -1500, -1000, -750, -500, -400, -300, -250, -200, -150, -100, -50, 0, 50, 100, 250, 500, 1000, 2000, 5000, 10000, 30000]
def study(rs, label):
    x = np.array([f['ts'] for f in rs]); sg = np.array([1.0 if f['side'] == 'U' else -1.0 for f in rs]); w = np.array([f['size'] for f in rs])
    base_s = np.log(at(ts, ps, x - 5000)); base_f = np.log(at(tf, pf, x - 5000))
    print(label, 'n', len(rs))
    print('   offset ms :' + ''.join('%7d' % o for o in offs))
    for nm, t, p, b in (('spot', ts, ps, base_s), ('futures', tf, pf, base_f)):
        row = []
        for o in offs:
            v = (np.log(at(t, p, x + o)) - b) * 1e4 * sg
            row.append(np.nansum(v * w) / np.nansum(w))
        print('   %-8s  :' % nm + ''.join('%7.2f' % v for v in row))
    return
study(U, 'ALL paper-bid fills: Binance move toward the maker side since 5 s before the match, bp (negative = against the maker)')
tox = [f for f in U if f.get('mo30') is not None and f['mo30'] <= -0.03]
ok = [f for f in U if f.get('mo30') is not None and f['mo30'] > -0.03]
study(tox, 'TOXIC fills (fair value 30 s later at least 3 c lower)')
study(ok, 'the other fills')
import pickle; pickle.dump(U, open(W + '/paper_ms_fills.pkl', 'wb'))
