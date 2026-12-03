import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r110 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)
import sys, pickle, collections, math
from tape_lib import W
rows = pickle.load(open(W + '/tape_rows.pkl', 'rb'))
R = [r for r in rows if 0.10 <= r['q'] <= 0.90]
nwin = len(set(r['st'] for r in R)); TOT = sum(r['sz'] for r in R)
def line(name, rs):
    sh = sum(r['sz'] for r in rs)
    if sh <= 0: print('  %-58s -' % name); return
    w = lambda k: 100 * sum(r[k] * r['sz'] for r in rs if r[k] is not None) / max(1e-9, sum(r['sz'] for r in rs if r[k] is not None))
    wb = lambda k: sum(r[k] * r['sz'] for r in rs if r[k] is not None) / max(1e-9, sum(r['sz'] for r in rs if r[k] is not None))
    d = collections.defaultdict(float)
    for r in rs:
        if r['v30'] is not None: d[r['st']] += r['v30'] * r['sz']
    xs = list(d.values()); n = len(xs); mu = sum(xs) / max(1, n); sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / max(1, n - 1)) if n > 1 else 0
    t = mu / (sd / math.sqrt(n)) if sd > 0 else 0
    print('  %-58s shares %8.0f (%5.0f per window) | below model %5.2f c | 30 s value - price %5.2f c (t %5.2f) | 5 s %5.2f c | outcome %6.2f c | Binance: 2 s before %5.2f, next 30 s %5.2f bp' % (
        name, sh, sh / nwin, w('edge'), w('v30'), t, w('v5'), w('pnl'), wb('pre2'), wb('post')))
print('windows', nwin)
print('--- fully swept levels (everyone resting there was filled), by depth from the first level')
for lo, hi in ((0, .005), (.005, .015), (.015, .025), (.025, .035), (.035, .055), (.055, 1)):
    line('swept level, depth %.0f-%.0f c' % (100 * lo + .5, 100 * hi + .5), [r for r in R if r['nl'] > 1 and not r['lastlvl'] and lo <= r['depth'] < hi])
print('--- last level of a multi-level order (queue order decides), by depth')
for lo, hi in ((.005, .015), (.015, .025), (.025, .035), (.035, .055), (.055, 1)):
    line('last level, depth %.0f-%.0f c' % (100 * lo + .5, 100 * hi + .5), [r for r in R if r['nl'] > 1 and r['lastlvl'] and lo <= r['depth'] < hi])
D = [r for r in R if r['depth'] >= 0.015]
print('--- all fills at depth >= 2 c: by Binance in the ~2 s before the match (sign: toward the maker)')
for lo, hi in ((-99, -1.5), (-1.5, -0.5), (-0.5, 0.5), (0.5, 1.5), (1.5, 99)):
    line('Binance before %.1f..%.1f bp' % (lo, hi), [r for r in D if r['pre2'] is not None and lo <= r['pre2'] < hi])
print('--- depth >= 2 c by second of the window')
for lo, hi in ((5, 30), (30, 60), (60, 120), (120, 180), (180, 233)):
    line('seconds %d-%d' % (lo, hi), [r for r in D if lo <= r['rel'] < hi])
print('--- depth >= 2 c by price of the maker side')
for lo, hi in ((.1, .3), (.3, .45), (.45, .55), (.55, .7), (.7, .9)):
    line('price %.2f-%.2f' % (lo, hi), [r for r in D if lo <= r['q'] < hi])
print('--- depth >= 2 c by the size of the taker order')
for lo, hi in ((0, 100), (100, 300), (300, 1000), (1000, 1e9)):
    line('taker order %d-%d' % (lo, hi), [r for r in D if lo <= r['tsz'] < hi])
print('--- touch (depth 0) by the taker order size, for comparison')
T = [r for r in R if r['depth'] < 0.005]
for lo, hi in ((0, 20), (20, 100), (100, 300), (300, 1e9)):
    line('touch, taker order %d-%d' % (lo, hi), [r for r in T if lo <= r['tsz'] < hi])
# who gets the deep fills?
by = collections.defaultdict(float)
for r in D: by[r['w']] += r['sz']
top = sorted(by.values(), reverse=True)
print('deep (>= 2 c) fills: %d wallets; top-5 take %.0f%%, top-20 %.0f%%; shares per window %.0f' % (len(by), 100 * sum(top[:5]) / sum(top), 100 * sum(top[:20]) / sum(top), sum(top) / nwin))
