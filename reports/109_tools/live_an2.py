import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)
import pickle, statistics as st, collections, math
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else float('nan')
rows = []
for f in fills:
    o = orders.get(f['oid'])
    s = settles.get(f['key'])
    if not o or o.get('p') is None or not s:
        continue
    win = (s['winner'] == 'Up') == (f['side'] == 'U')
    bb, pr = o['bb'], o['price']
    if bb is None: pos = 'no_bb'
    elif pr > bb + 1e-9: pos = '0 above/at best'
    elif abs(pr - bb) < 1e-9: pos = '0 above/at best'
    elif pr >= bb - 0.011: pos = '1 1c below'
    elif pr >= bb - 0.031: pos = '2 2-3c below'
    else: pos = '3 >=4c below'
    tm = f['match_ts'] if f['match_ts'] else f['t_known']
    age = f['t_known'] - o['t_ack']           # how long the order had rested when we learned of the fill
    # cancel in flight: our cancel was sent before we learned of the fill and it came back "not cancelled"
    inflight = bool(o.get('end_late')) and o.get('t_cancel_send') is not None and o['t_cancel_send'] <= f['t_known'] + 0.5
    rows.append(dict(f=f, o=o, win=win, pos=pos, age=age, inflight=inflight, pnl=(1.0 if win else 0.0) - f['price'], sz=f['size'],
                     edge=f.get('edge'), mo5=f.get('mo5'), mo30=f.get('mo30'), bn2=f.get('bn2'), fav=bool(o.get('fav')), price=f['price'],
                     q=o.get('q'), why=o.get('why')))
print('fills matched to orders+settles', len(rows), 'shares', round(sum(r['sz'] for r in rows), 1))
def summ(name, rs):
    sh = sum(r['sz'] for r in rs)
    if sh <= 0:
        print('  %-34s -' % name); return
    w = lambda k: sum(r[k] * r['sz'] for r in rs if r[k] is not None) / max(1e-9, sum(r['sz'] for r in rs if r[k] is not None))
    pnl = sum(r['pnl'] * r['sz'] for r in rs)
    print('  %-34s fills %3d shares %6.0f | $ %7.2f | c/share %6.2f | edge at fill %5.2f c | 5s %6.2f c | 30s %6.2f c | win %2.0f%% avg px %.2f' % (
        name, len(rs), sh, pnl, 100 * pnl / sh, 100 * w('edge'), 100 * w('mo5'), 100 * w('mo30'), 100 * sum(r['sz'] for r in rs if r['win']) / sh, w('price')))
summ('ALL', rows)
print('BY WHERE THE BID STOOD WHEN PLACED')
for k in sorted(set(r['pos'] for r in rows)):
    summ(k, [r for r in rows if r['pos'] == k])
print('BY CANCEL IN FLIGHT (we were already trying to pull it)')
summ('cancel in flight', [r for r in rows if r['inflight']])
summ('resting, no cancel sent', [r for r in rows if not r['inflight']])
print('BY AGE OF THE ORDER WHEN FILLED')
for lo, hi in ((-9, .3), (.3, 1), (1, 3), (3, 10), (10, 999)):
    summ('age %.1f-%.1f s' % (lo, hi), [r for r in rows if lo <= r['age'] < hi])
print('BY BINANCE MOVE IN THE 2 s BEFORE (toward our side, bp)')
for lo, hi in ((-99, -1.5), (-1.5, -0.5), (-0.5, 0.5), (0.5, 1.5), (1.5, 99)):
    summ('bn2 %.1f..%.1f' % (lo, hi), [r for r in rows if r['bn2'] is not None and lo <= r['bn2'] < hi])
print('FAV / DOG')
summ('favourite', [r for r in rows if r['fav']]); summ('underdog', [r for r in rows if not r['fav']])
print('PRICE BAND')
for lo, hi in ((0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1)):
    summ('%.1f-%.1f' % (lo, hi), [r for r in rows if lo <= r['price'] < hi])
print('TWO-WAY: position x inflight')
for k in sorted(set(r['pos'] for r in rows)):
    for fl in (True, False):
        summ(k + (' inflight' if fl else ' resting'), [r for r in rows if r['pos'] == k and r['inflight'] == fl])
pickle.dump(rows, open(W + '/live_rows.pkl', 'wb'))
