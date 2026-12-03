"""Live place / cancel latency by the Binance spot move over the 2 s BEFORE the request (what the bot knows when it sends). Ticks, 1-2 Dec."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import pickle, numpy as np, sys
from ticks import load, at
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
ts, ps = load('spot')
T0, T1 = ts[0] + 60000, ts[-1] - 60000
P, C = [], []
for o in orders.values():
    if T0 < o['t_send'] * 1000 < T1: P.append((o['t_send'] * 1000, o['place_ms']))
    if o.get('t_cancel_send') and T0 < o['t_cancel_send'] * 1000 < T1: C.append((o['t_cancel_send'] * 1000, o['cancel_ms']))
QS = (0.05, 0.25, 0.5, 0.75, 0.9, 0.97, 0.995)
for name, X in (('place', P), ('cancel', C)):
    x = np.array([a for a, b in X]); l = np.array([b for a, b in X])
    m = np.abs(np.log(at(ts, ps, x) / at(ts, ps, x - 2000))) * 1e4
    print(name, 'n', len(x))
    for lo, hi in ((0, 0.25), (0.25, 0.6), (0.6, 1.2), (1.2, 2.5), (2.5, 99)):
        s = l[(m >= lo) & (m < hi)]
        print('   (%.2f, %s): n %5d  quantiles %s -> %s' % (lo, hi, len(s), QS, [int(round(v)) for v in np.quantile(s, QS)]))
# fill-knowledge delay: t_known - match second is in (true - 1, true]; report quantiles of (t_known - match_ts - 0.5)
d = np.array([f['t_known'] - f['match_ts'] - 0.5 for f in fills if f['match_ts']])
print('fill known after the match (s, centred): quantiles', QS, [round(float(v), 2) for v in np.quantile(d, QS)])
