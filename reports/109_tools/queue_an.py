"""Where in the book / queue do maker fills earn?  Public tape, makers in match order. Tape time = on-chain time, ~2.5 s after the match."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import sys, pickle, collections, math
from tape_lib import *
LAG = 2          # tape timestamp - LAG = the match second (measured on our own fills: 2-3 s)
F = Fair()
us = pickle.load(open(W + '/us_wallet.pkl', 'rb'))
rows = []        # one per maker fill
nw = 0
for d in windows():
    st, win = d['start'], d['win']
    K = F.K(st)
    if K is None or not (K == K): continue
    nw += 1
    for ts, t, mk in txs(d):
        tm = ts - LAG
        rel = tm - st
        if rel < 5 or rel > 232: continue           # inside the window, before the closing TWAP
        fu0 = F.up(st, tm, K=K); fu30 = F.up(st, tm + 30, K=K) if rel + 30 <= 236 else None
        fu5 = F.up(st, tm + 5, K=K)
        if fu0 is None: continue
        tup = taker_up(t)
        levels = []
        for m in mk:
            side, q = maker_view(m); upx = q if side == 'U' else 1 - q
            if not levels or abs(levels[-1] - upx) > 1e-6: levels.append(upx)
        nl = len(levels); tsz = sum(m[4] for m in mk)
        pre2 = F.ret_bp(tm, -2, 0); post = F.ret_bp(tm, 0, 30)
        li = -1; last = None; rank = 0; ahead = 0.0
        for m in mk:
            side, q = maker_view(m); upx = q if side == 'U' else 1 - q
            if last is None or abs(last - upx) > 1e-6:
                li += 1; last = upx; rank = 0; ahead = 0.0
            f0 = fu0 if side == 'U' else 1 - fu0
            f30 = None if fu30 is None else (fu30 if side == 'U' else 1 - fu30)
            f5 = None if fu5 is None else (fu5 if side == 'U' else 1 - fu5)
            won = (win == side)
            sg = 1.0 if side == 'U' else -1.0
            rows.append(dict(w=m[1], sz=m[4], q=q, side=side, edge=f0 - q, v30=None if f30 is None else f30 - q, v5=None if f5 is None else f5 - q,
                             pnl=(1.0 if won else 0.0) - q, nl=nl, li=li, lastlvl=(li == nl - 1), rank=rank, ahead=ahead, tsz=tsz,
                             depth=abs(upx - levels[0]), rel=rel, pre2=None if pre2 is None else sg * pre2, post=None if post is None else sg * post, st=st, f0=f0))
            rank += 1; ahead += m[4]
print('windows', nw, 'maker fills', len(rows), 'shares', round(sum(r['sz'] for r in rows)))
pickle.dump(rows, open(W + '/tape_rows.pkl', 'wb'))
def line(name, rs):
    sh = sum(r['sz'] for r in rs)
    if sh <= 0: print('  %-44s -' % name); return
    w = lambda k: 100 * sum(r[k] * r['sz'] for r in rs if r[k] is not None) / max(1e-9, sum(r['sz'] for r in rs if r[k] is not None))
    wb = lambda k: sum(r[k] * r['sz'] for r in rs if r[k] is not None) / max(1e-9, sum(r['sz'] for r in rs if r[k] is not None))
    print('  %-44s fills %7d shares %9.0f (%4.1f%%) | below model at fill %5.2f c | value 30 s later - price %5.2f c | by outcome %6.2f c | Binance next 30 s toward maker %5.2f bp' % (
        name, len(rs), sh, 100 * sh / TOT, w('edge'), w('v30'), w('pnl'), wb('post')))
TOT = sum(r['sz'] for r in rows)
R = [r for r in rows if 0.10 <= r['q'] <= 0.90]
print('--- all maker fills, price 0.10-0.90, window seconds 5-232')
line('ALL', R)
print('--- by the taker order that caused the fill')
line('one price level (touch)', [r for r in R if r['nl'] == 1])
line('several levels: level swept completely', [r for r in R if r['nl'] > 1 and not r['lastlvl']])
line('several levels: the last (deepest) level', [r for r in R if r['nl'] > 1 and r['lastlvl']])
print('--- by depth from the first level of the taker order')
for lo, hi in ((0, .005), (.005, .015), (.015, .025), (.025, .045), (.045, 1)):
    line('depth %.0f-%.0f c' % (100 * lo, 100 * hi), [r for r in R if lo <= r['depth'] < hi])
print('--- by the size of the taker order')
for lo, hi in ((0, 20), (20, 100), (100, 500), (500, 2000), (2000, 1e9)):
    line('taker order %d-%d shares' % (lo, hi), [r for r in R if lo <= r['tsz'] < hi])
print('--- by place in the queue at the price level (shares filled before this maker at the same price in the same taker order)')
for lo, hi in ((0, 1e-9), (1e-9, 50), (50, 200), (200, 1000), (1000, 1e9)):
    line('ahead %d-%d shares' % (lo, hi), [r for r in R if lo <= r['ahead'] < hi])
print('--- OUR wallet in these windows')
line('us', [r for r in R if r['w'] == us])
