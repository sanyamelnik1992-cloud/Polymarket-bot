import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)
import sys, pickle, collections, math
from tape_lib import W
rows = pickle.load(open(W + '/tape_rows.pkl', 'rb'))
us = pickle.load(open(W + '/us_wallet.pkl', 'rb'))
R = [r for r in rows if 0.10 <= r['q'] <= 0.90]
by = collections.defaultdict(list)
for r in R: by[r['w']].append(r)
TOT = sum(r['sz'] for r in R)
nwin = len(set(r['st'] for r in R))
def agg(rs):
    sh = sum(r['sz'] for r in rs)
    w = lambda k: 100 * sum(r[k] * r['sz'] for r in rs if r[k] is not None) / max(1e-9, sum(r['sz'] for r in rs if r[k] is not None))
    wb = lambda k: sum(r[k] * r['sz'] for r in rs if r[k] is not None) / max(1e-9, sum(r['sz'] for r in rs if r[k] is not None))
    touch = sum(r['sz'] for r in rs if r['depth'] < 0.005) / sh
    first = sum(r['sz'] for r in rs if r['ahead'] < 1e-9) / sh
    wins = len(set(r['st'] for r in rs))
    both = collections.defaultdict(set)
    for r in rs: both[r['st']].add(r['side'])
    b2 = sum(1 for v in both.values() if len(v) == 2) / max(1, len(both))
    # per-window t-stat of v30 dollars
    d = collections.defaultdict(float)
    for r in rs:
        if r['v30'] is not None: d[r['st']] += r['v30'] * r['sz']
    xs = list(d.values()); n = len(xs)
    mu = sum(xs) / max(1, n); sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / max(1, n - 1)) if n > 1 else 0
    t = mu / (sd / math.sqrt(n)) if sd > 0 else 0
    early = sum(r['sz'] for r in rs if r['rel'] < 60) / sh
    return dict(sh=sh, n=len(rs), edge=w('edge'), v30=w('v30'), pnl=w('pnl'), post=wb('post'), touch=100 * touch, first=100 * first, wins=wins, both=100 * b2, clip=sh / len(rs), t=t,
                usd=sum(x for x in xs), early=100 * early, px=w('q') / 100)
top = sorted(by.items(), key=lambda kv: -sum(r['sz'] for r in kv[1]))
print('windows', nwin, 'makers', len(by), 'maker shares (0.10-0.90, sec 5-232)', round(TOT))
print('%-4s %9s %6s %5s %6s | %6s %7s %6s %7s | %6s %6s %5s %5s %6s %5s %8s' % ('rank', 'shares', 'share%', 'wins', 'clip', 'edge c', 'v30 c', 't', 'bn30 bp', 'touch%', 'first%', 'both%', '1min%', 'avg px', 'out c', '$ (v30)'))
cum = 0
for i, (w, rs) in enumerate(top[:25]):
    a = agg(rs); cum += a['sh']
    print('%-4s %9.0f %6.1f %5d %6.1f | %6.2f %7.2f %6.2f %7.2f | %6.0f %6.0f %5.0f %5.0f %6.2f %5.1f %8.0f' % (('US' if w == us else str(i + 1)), a['sh'], 100 * a['sh'] / TOT, a['wins'], a['clip'], a['edge'], a['v30'], a['t'], a['post'],
          a['touch'], a['first'], a['both'], a['early'], a['px'], a['pnl'], a['usd']))
print('top-25 share of maker volume: %.1f%%' % (100 * cum / TOT))
for label, sel in (('top 10 by volume', [w for w, _ in top[:10]]), ('ranks 11-50', [w for w, _ in top[10:50]]), ('all the rest', [w for w, _ in top[50:]])):
    rs = [r for w in sel for r in by[w]]
    a = agg(rs)
    print('%-18s shares %9.0f (%4.1f%%) clip %5.1f | edge %5.2f c | v30 %5.2f c (t %5.2f) | Binance next 30 s %5.2f bp | touch %3.0f%% | first in queue %3.0f%% | $ %7.0f' % (label, a['sh'], 100 * a['sh'] / TOT, a['clip'], a['edge'], a['v30'], a['t'], a['post'], a['touch'], a['first'], a['usd']))
a = agg(by[us]); print('US                 shares %9.0f clip %5.1f | edge %5.2f c | v30 %5.2f c | Binance next 30 s %5.2f bp | touch %3.0f%% | first in queue %3.0f%%' % (a['sh'], a['clip'], a['edge'], a['v30'], a['post'], a['touch'], a['first']))
# how many wallets are positive by v30 with >= 5000 shares
big = [(w, agg(rs)) for w, rs in by.items() if sum(r['sz'] for r in rs) >= 5000]
pos = [x for x in big if x[1]['v30'] > 0]
print('wallets with >= 5000 shares: %d, positive by the 30 s value: %d; their $: + %.0f / - %.0f' % (len(big), len(pos), sum(x[1]['usd'] for x in pos), sum(x[1]['usd'] for x in big if x[1]['v30'] <= 0)))
