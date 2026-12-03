"""Is our order / cancel latency worse right when Binance moves (a burst at the exchange)?"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r110 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import pickle, numpy as np, math, collections
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
B = np.load(W + '/bn1s.npz'); px = B['BTCUSDT'].astype(float); t0 = int(B['t0'])
def mv(t):      # |Binance move| over the second before and the second of the request, bp
    i = int(t) - t0
    if i < 3 or i + 1 >= len(px) or np.isnan(px[i - 2]) or np.isnan(px[i]): return None
    return abs(math.log(px[i] / px[i - 2])) * 1e4
def q(xs, p):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(p * len(xs)))]
P = []; C = []
for o in orders.values():
    m = mv(o['t_send'])
    if m is not None: P.append((m, o['place_ms']))
    if o.get('t_cancel_send'):
        m = mv(o['t_cancel_send'])
        if m is not None: C.append((m, o['cancel_ms']))
for name, X in (('place', P), ('cancel', C)):
    print(name, 'n', len(X))
    for lo, hi in ((0, .3), (.3, .7), (.7, 1.5), (1.5, 3), (3, 99)):
        xs = [l for m, l in X if lo <= m < hi]
        if xs: print('   Binance moved %3.1f-%4.1f bp in the 2 s around: n %5d | latency med %4.0f  p75 %4.0f  p90 %5.0f ms | >250 ms %4.1f%%' % (lo, hi, len(xs), q(xs, .5), q(xs, .75), q(xs, .9), 100 * sum(1 for x in xs if x > 250) / len(xs)))
# hour of day
H = collections.defaultdict(list)
import time
for o in orders.values():
    if o.get('cancel_ms') is not None: H[time.gmtime(o['t_cancel_send']).tm_hour].append(o['cancel_ms'])
print('cancel latency by UTC hour: ' + ' | '.join('%02d: %3.0f/%4.0f (n%d)' % (h, q(H[h], .5), q(H[h], .9), len(H[h])) for h in sorted(H)))
# concurrency: was another of OUR requests in flight when this one was sent?
ev = []
for o in orders.values():
    ev.append((o['t_send'], o['t_ack'], 'p', o['place_ms']))
    if o.get('t_cancel_send'): ev.append((o['t_cancel_send'], o['t_cancel_ack'], 'c', o['cancel_ms']))
ev.sort()
alone = []; overl = []
for i, (a, b, k, l) in enumerate(ev):
    busy = any(ev[j][0] < a < ev[j][1] for j in range(max(0, i - 6), i))
    (overl if busy else alone).append(l)
print('our request sent while another of ours was still in flight: n %d latency med %4.0f p75 %4.0f p90 %5.0f | sent alone: n %d med %4.0f p75 %4.0f p90 %5.0f' % (
    len(overl), q(overl, .5), q(overl, .75), q(overl, .9), len(alone), q(alone, .5), q(alone, .75), q(alone, .9)))
