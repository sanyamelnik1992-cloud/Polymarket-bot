import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)
import pickle, statistics as st, collections, math
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
def q(xs, p):
    xs = sorted(xs); 
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None
O = [o for o in orders.values() if o.get('p') is not None]
print('orders with quote info', len(O), 'of', len(orders))
# 1. lifetime
life = [o['t_cancel_send'] - o['t_ack'] for o in O if o.get('t_cancel_send')]
print('resting time until our cancel was SENT (s): n=%d med=%.2f p25=%.2f p75=%.2f p90=%.2f mean=%.2f' % (len(life), q(life, .5), q(life, .25), q(life, .75), q(life, .9), st.mean(life)))
for lo, hi in ((0, .5), (.5, 1), (1, 2), (2, 5), (5, 10), (10, 30), (30, 999)):
    n = sum(1 for x in life if lo <= x < hi)
    print('   %5.1f-%5.1f s: %5d  %4.1f%%' % (lo, hi, n, 100 * n / len(life)))
why = collections.Counter(o.get('why') for o in O if o.get('t_cancel_send'))
print('cancel reasons', dict(why))
tot_rest = sum(life)
print('total resting time %.0f s = %.1f h; fills %d -> one fill per %.0f s of resting' % (tot_rest, tot_rest / 3600, len(fills), tot_rest / max(1, len(fills))))
# 2. where the bid stood at placement
c = collections.Counter()
qs = collections.defaultdict(list)
for o in O:
    bb, ba, pr = o['bb'], o['ba'], o['price']
    if bb is None: k = 'no_bb'
    elif pr > bb + 1e-9: k = 'above best bid (new best)'
    elif abs(pr - bb) < 1e-9: k = 'at best bid (join)'
    elif pr >= bb - 0.011: k = '1c below best'
    elif pr >= bb - 0.031: k = '2-3c below'
    else: k = '>=4c below'
    o['pos'] = k
    c[k] += 1
    qs[k].append(o['q'])
print()
print('WHERE OUR BID STOOD AT PLACEMENT (fav and dog together)')
for k, n in c.most_common():
    f = [o for o in O if o['pos'] == k]
    nf = sum(1 for o in f if o['fills'])
    sh = sum(x['size'] for o in f for x in o['fills'])
    print('  %-28s orders %5d (%4.1f%%)  queue ahead med %6.0f sh  filled orders %3d (%.1f%%) shares %.0f' % (k, n, 100 * n / len(O), q(qs[k], .5), nf, 100 * nf / n, sh))
for fav in (True, False):
    f = [o for o in O if bool(o.get('fav')) == fav]
    print(' fav' if fav else ' dog', len(f), 'orders; queue ahead med', q([o['q'] for o in f], .5), '; filled', sum(1 for o in f if o['fills']))
    cc = collections.Counter(o['pos'] for o in f)
    print('     ', dict(cc))
