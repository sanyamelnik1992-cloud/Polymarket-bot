"""Order-level table of the LIVE maker: every order from placement to its end (cancelled / filled), queue, touch, lifetime."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r110 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import json, glob, sys, collections, statistics as st, pickle
D = DATA + '/journal-maker-live'
orders = {}      # oid -> dict
fills = []       # dicts
settles = {}     # key -> winner
markouts = collections.defaultdict(dict)   # (key, side, price, size-ish, order) -> ...
runs = []
for d in sorted(glob.glob(D + '/*/events.jsonl')):
    recs = [json.loads(l) for l in open(d) if l.strip()]
    run = d.split('/')[-2]
    last_placed = None
    pend_cancel_why = None
    for i, r in enumerate(recs):
        t = r['type']
        if t == 'order_placed':
            o = dict(oid=r['order_id'], key=r['key'], side=r['side'], price=r['price'], size=r['size'], t_ack=r['t'],
                     place_ms=r['latency_ms'], t_send=r['t'] - r['latency_ms'] / 1000.0, run=run, fills=[], end=None)
            orders[o['oid']] = o
            last_placed = o
        elif t == 'mm_quote':
            if last_placed and last_placed['key'] == r['key'] and last_placed['side'] == r['side'] and abs(last_placed['t_ack'] - r['t']) < 0.01:
                last_placed.update(p=r.get('p'), ref=r.get('ref'), q=r.get('q'), bb=r.get('bb'), ba=r.get('ba'), rel=r.get('rel'), re=r.get('re'), fav=r.get('fav', (r.get('p') or 0) >= 0.5))
        elif t == 'order_cancelled':
            ids = list(r['order_ids']) + list(r.get('not_canceled', {}).keys())
            for oid in r['order_ids']:
                if oid in orders:
                    orders[oid].update(end='cancelled', t_cancel_ack=r['t'], cancel_ms=r['latency_ms'],
                                       t_cancel_send=r['t'] - r['latency_ms'] / 1000.0)
            for oid in r.get('not_canceled', {}):
                if oid in orders:
                    orders[oid].update(end_late=True, t_cancel_ack=r['t'], cancel_ms=r['latency_ms'],
                                       t_cancel_send=r['t'] - r['latency_ms'] / 1000.0, nc=r['not_canceled'][oid])
            # why: the mm_cancel that follows (non-requote) or 'requote'
            why = 'requote'
            for j in range(i + 1, min(i + 4, len(recs))):
                if recs[j]['type'] == 'mm_cancel' and abs(recs[j]['t'] - r['t']) < 0.02:
                    why = recs[j]['why']; break
            for oid in ids:
                if oid in orders:
                    orders[oid]['why'] = why
        elif t == 'mm_exec':
            f = dict(oid=r['order_id'], key=r['key'], side=r['side'], price=r['price'], size=r['size'], t_known=r['t'],
                     match_ts=(r['match_ts'] or 0) / 1000.0, status=r['status'], run=run)
            fills.append(f)
            if r['order_id'] in orders:
                orders[r['order_id']]['fills'].append(f)
        elif t == 'mm_fill':
            # belongs to the last fill
            if fills and fills[-1]['key'] == r['key'] and fills[-1]['side'] == r['side'] and abs(fills[-1]['t_known'] - r['t']) < 0.05:
                fills[-1].update(p=r['p'], edge=r['edge'], rel=r['rel'], bn2=r['bn2'], lag_ms=r['lag_ms'], up=r['up'], dn=r['dn'])
        elif t == 'mm_markout':
            # attach to the most recent fill with the same key/side/price whose markout h is not set
            for f in reversed(fills):
                if f['key'] == r['key'] and f['side'] == r['side'] and abs(f['price'] - r['price']) < 1e-9 and abs(f['size'] - r['size']) < 1e-6 and ('mo%d' % r['h']) not in f:
                    if r['t'] - f['t_known'] < r['h'] + 3:
                        f['mo%d' % r['h']] = r['d']; break
        elif t == 'settle':
            settles[r['key']] = r
pickle.dump((orders, fills, settles), open(W + '/live.pkl', 'wb'))
print('orders', len(orders), 'fills', len(fills), 'shares', round(sum(f['size'] for f in fills), 1), 'settled windows', len(settles),
      'pnl', round(sum(s['pnl'] for s in settles.values()), 2))
