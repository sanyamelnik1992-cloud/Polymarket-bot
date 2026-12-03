"""LIVE maker: Binance spot / futures path (ticks) around (a) the whole second of each fill's match, (b) the moment we SENT an order that was filled within ~1 s."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import pickle, numpy as np, math, collections, sys
from ticks import load, at
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
ts, ps = load('spot'); tf, pf = load('fut')
T0, T1 = ts[0] + 60000, ts[-1] - 60000
def study(x, sg, w, offs, label, ref):
    x = np.array(x); sg = np.array(sg); w = np.array(w)
    print(label, 'n', len(x), 'shares', round(w.sum()))
    print('   offset ms :' + ''.join('%7d' % o for o in offs))
    for nm, t, p in (('spot', ts, ps), ('futures', tf, pf)):
        b = np.log(at(t, p, x + ref))
        row = [np.nansum((np.log(at(t, p, x + o)) - b) * 1e4 * sg * w) / np.nansum(w) for o in offs]
        print('   %-8s  :' % nm + ''.join('%7.2f' % v for v in row))
# (a) around the match second m (true match time is in [m, m+1) s)
F = [f for f in fills if f['match_ts'] and T0 < f['match_ts'] * 1000 < T1]
offs = [-5000, -3000, -2000, -1000, -500, 0, 250, 500, 750, 1000, 1500, 2000, 3000, 5000, 10000, 30000]
study([f['match_ts'] * 1000 for f in F], [1.0 if f['side'] == 'U' else -1.0 for f in F], [f['size'] for f in F], offs,
      'LIVE fills, relative to the START of the match second (the match is somewhere in 0..1000 ms); bp toward our side since -5 s', -5000)
# (b) orders filled right after placement: relative to the moment we sent the order
inst = []; rest = []; nof = []
for o in orders.values():
    if not (T0 < o['t_send'] * 1000 < T1) or o.get('p') is None: continue
    if o['fills']:
        f = o['fills'][0]
        if f['t_known'] - o['t_ack'] < 1.0: inst.append((o, f))
        else: rest.append((o, f))
    else:
        nof.append(o)
offs2 = [-3000, -2000, -1000, -500, -300, -200, -100, 0, 100, 200, 300, 500, 750, 1000, 1500, 2000, 3000, 5000, 10000, 30000]
study([o['t_send'] * 1000 for o, f in inst], [1.0 if o['side'] == 'U' else -1.0 for o, f in inst], [f['size'] for o, f in inst], offs2,
      'LIVE orders FILLED WITHIN 1 s OF THEIR ACK; relative to the moment we SENT the order; bp toward our side since -3 s', -3000)
pl = sorted(o['place_ms'] for o, f in inst)
print('   their place latency: med %d p75 %d p90 %d ms; these orders: %d, fav %d; replaced a previous bid (requote) %d' % (
    pl[len(pl) // 2], pl[3 * len(pl) // 4], pl[int(.9 * len(pl))], len(inst), sum(1 for o, f in inst if o.get('fav')), sum(1 for o, f in inst if o.get('re'))))
study([o['t_send'] * 1000 for o, f in rest], [1.0 if o['side'] == 'U' else -1.0 for o, f in rest], [f['size'] for o, f in rest], offs2,
      'LIVE orders filled LATER (rested >= 1 s); relative to the moment we SENT the order', -3000)
study([o['t_send'] * 1000 for o in nof], [1.0 if o['side'] == 'U' else -1.0 for o in nof], [1.0 for o in nof], offs2,
      'LIVE orders NEVER filled; relative to the moment we SENT the order', -3000)
# was the instantly filled order a RAISED bid?  compare with the previous order on the same window side
prev = {}
up = dn = same = first = 0
allo = sorted(orders.values(), key=lambda o: o['t_send'])
instset = set(o['oid'] for o, f in inst)
for o in allo:
    k = (o['key'], o['side'])
    if o['oid'] in instset:
        if k not in prev: first += 1
        elif o['price'] > prev[k] + 1e-9: up += 1
        elif o['price'] < prev[k] - 1e-9: dn += 1
        else: same += 1
    prev[k] = o['price']
print('instantly filled orders vs the previous bid on that side: raised %d, lowered %d, same price %d, first bid of the side %d' % (up, dn, same, first))
