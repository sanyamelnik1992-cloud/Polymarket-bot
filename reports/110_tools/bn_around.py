"""Binance 1 s closes around each LIVE fill (match second from the exchange): did Binance move BEFORE the match (we were slow) or AFTER it (the taker knew more)?"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r110 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import pickle, numpy as np, math, collections
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
B = np.load(W + '/bn1s.npz'); px = B['BTCUSDT'].astype(float); t0 = int(B['t0'])
def bn(t):          # close of second t (price at t+1 boundary); use close of the second before t for "price at time t"
    i = int(t) - t0 - 1
    return px[i] if 0 <= i < len(px) and not np.isnan(px[i]) else None
rows = []
for f in fills:
    o = orders.get(f['oid'])
    if not o or not f['match_ts'] or o.get('p') is None: continue
    m = f['match_ts']          # whole second of the match
    if bn(m - 10) is None or bn(m + 61) is None: continue
    sgn = 1.0 if f['side'] == 'U' else -1.0
    r = lambda a, b: sgn * math.log(bn(m + b) / bn(m + a)) * 1e4      # bp toward our side between m+a and m+b (prices at those instants)
    s = settles.get(f['key'])
    win = s and ((s['winner'] == 'Up') == (f['side'] == 'U'))
    sent = o.get('t_cancel_send')
    if sent is None: cls = 'no cancel sent'
    elif m + 1 <= sent: cls = 'matched BEFORE our cancel was sent'
    elif m >= sent: cls = 'matched AFTER our cancel was sent (lost race)'
    else: cls = 'same second (unclear)'
    rows.append(dict(sz=f['size'], pre5=r(-5, 0), pre2=r(-2, 0), pre1=r(-1, 0), at=r(0, 1), p2=r(1, 3), post5=r(1, 6), post30=r(1, 31), post60=r(1, 61), all30=r(0, 31),
                     cls=cls, age=m - o['t_ack'], lag=f['t_known'] - m, win=win, price=f['price'], edge=f.get('edge'), mo30=f.get('mo30'), key=f['key'],
                     pnl=((1.0 if win else 0.0) - f['price']) if s else None))
print('live fills with Binance data:', len(rows), 'shares', round(sum(r['sz'] for r in rows)))
def line(name, rs):
    sh = sum(r['sz'] for r in rs)
    if not sh: print('  %-46s -' % name); return
    w = lambda k: sum(r[k] * r['sz'] for r in rs if r[k] is not None) / max(1e-9, sum(r['sz'] for r in rs if r[k] is not None))
    print('  %-46s fills %3d sh %5.0f | Binance toward us, bp: 5s before %5.2f | 2s before %5.2f | 1s before %5.2f | match second %5.2f | next 2s %5.2f | next 5s %5.2f | next 30s %5.2f || outcome %6.2f c/sh' % (
        name, len(rs), sh, w('pre5'), w('pre2'), w('pre1'), w('at'), w('p2'), w('post5'), w('post30'), 100 * w('pnl')))
line('ALL', rows)
for c in sorted(set(r['cls'] for r in rows)):
    line(c, [r for r in rows if r['cls'] == c])
lags = sorted(r['lag'] for r in rows)
print('we learn of a fill after the match second by (s, the match time is a whole second so +-1 s): med %.2f p25 %.2f p75 %.2f p90 %.2f max %.1f' % (
    lags[len(lags) // 2], lags[len(lags) // 4], lags[3 * len(lags) // 4], lags[int(.9 * len(lags))], lags[-1]))
ages = sorted(r['age'] for r in rows)
print('age of the order at the match second (s): med %.2f p25 %.2f p75 %.2f p90 %.2f' % (ages[len(ages) // 2], ages[len(ages) // 4], ages[3 * len(ages) // 4], ages[int(.9 * len(ages))]))
pickle.dump(rows, open(W + '/live_bn_rows.pkl', 'wb'))
