"""Would a gate on Binance FUTURES have stopped the orders that were filled at once (the worst fills)?  Tick data, live orders of 1-2 Dec."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import pickle, numpy as np, math, collections, sys
from ticks import load, at
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
ts, ps = load('spot'); tf, pf = load('fut')
T0, T1 = ts[0] + 60000, ts[-1] - 60000
O = [o for o in orders.values() if T0 < o['t_send'] * 1000 < T1 and o.get('p') is not None]
x = np.array([o['t_send'] * 1000 for o in O]); sg = np.array([1.0 if o['side'] == 'U' else -1.0 for o in O])
def mv(t, p, a, b):
    return (np.log(at(t, p, x + b)) - np.log(at(t, p, x + a))) * 1e4 * sg
inst = np.array([bool(o['fills']) and (o['fills'][0]['t_known'] - o['t_ack'] < 1.0) for o in O])
filled = np.array([bool(o['fills']) for o in O])
fav = np.array([bool(o.get('fav')) for o in O])
# value of each filled order: 30 s later (futures-based move after ack as a proxy is not the fair value; use the journal markout)
v30 = np.array([np.nan if not o['fills'] or o['fills'][0].get('edge') is None or o['fills'][0].get('mo30') is None else (o['fills'][0]['edge'] + o['fills'][0]['mo30']) for o in O])
sz = np.array([sum(f['size'] for f in o['fills']) for o in O])
print('orders', len(O), 'filled', int(filled.sum()), 'filled within 1 s of the ack', int(inst.sum()))
print('value (30 s later - price) of instant fills: %.2f c/sh on %d shares; of the other fills: %.2f c/sh on %d shares' % (
    100 * np.nansum(v30[inst] * sz[inst]) / np.nansum(sz[inst] * ~np.isnan(v30[inst])), sz[inst].sum(),
    100 * np.nansum(v30[filled & ~inst] * sz[filled & ~inst]) / np.nansum(sz[filled & ~inst] * ~np.isnan(v30[filled & ~inst])), sz[filled & ~inst].sum()))
for name, t, p in (('FUTURES', tf, pf), ('spot', ts, ps)):
    for win in (300, 500, 1000, 2000):
        m = mv(t, p, -win, 0)
        print('%s move over the last %4d ms before we sent the order (bp toward our side):' % (name, win))
        for thr in (-0.1, -0.2, -0.3, -0.5, -0.8):
            flag = m < thr
            a = flag[inst].mean(); b = flag[filled & ~inst].mean(); c = flag[~filled].mean()
            # value of what the gate would stop / keep among fills
            stop = flag & filled & ~np.isnan(v30); keep = ~flag & filled & ~np.isnan(v30)
            vs = 100 * (v30[stop] * sz[stop]).sum() / max(1e-9, sz[stop].sum()); vk = 100 * (v30[keep] * sz[keep]).sum() / max(1e-9, sz[keep].sum())
            print('   gate "moved against by more than %.1f bp": stops %4.1f%% of the instant fills, %4.1f%% of the other fills, %4.1f%% of never-filled orders | stopped fills %6.2f c/sh (%4.0f sh), kept fills %6.2f c/sh (%4.0f sh)' % (
                -thr, 100 * a, 100 * b, 100 * c, vs, sz[stop].sum(), vk, sz[keep].sum()))
