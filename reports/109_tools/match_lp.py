"""Live vs paper v2 on the common windows: which fills both have, which only one has, and what each group is worth."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import pickle, collections, math
allf = pickle.load(open(W + '/allfills.pkl', 'rb'))
lf, ls = allf['journal-maker-live']; pf, ps = allf['journal-maker-v2']
common = set(f['key'] for f in lf) & set(f['key'] for f in pf)
L = [f for f in lf if f['key'] in common and f['key'] in ls]
P = [f for f in pf if f['key'] in common and f['key'] in ps]
def val(f, S):
    win = (S[f['key']]['winner'] == 'Up') == (f['side'] == 'U')
    return (1.0 if win else 0.0) - f['price']
# live fill time: t is when we learned it (lag unknown); paper t = match time + ~10 ms. Match within the same window+side, |dt| <= 4 s, |price| <= 0.011
usedP = set(); both = []; onlyL = []
for f in L:
    best = None
    for j, g in enumerate(P):
        if j in usedP or g['key'] != f['key'] or g['side'] != f['side']:
            continue
        dt = f['t'] - g['t']
        if -1.0 <= dt <= 4.0 and abs(f['price'] - g['price']) <= 0.0101:
            if best is None or abs(dt) < abs(best[1]):
                best = (j, dt)
    if best:
        usedP.add(best[0]); both.append((f, P[best[0]], best[1]))
    else:
        onlyL.append(f)
onlyP = [g for j, g in enumerate(P) if j not in usedP]
def line(name, rs, S):
    sh = sum(f['size'] for f in rs)
    if not sh: print(name, '-'); return
    w = lambda k: 100 * sum(f[k] * f['size'] for f in rs if f.get(k) is not None) / max(1e-9, sum(f['size'] for f in rs if f.get(k) is not None))
    ev = [(f['edge'] + f['mo30']) * f['size'] for f in rs if f.get('edge') is not None and f.get('mo30') is not None]
    evsh = sum(f['size'] for f in rs if f.get('edge') is not None and f.get('mo30') is not None)
    pnl = sum(val(f, S) * f['size'] for f in rs)
    print('%-34s fills %3d shares %6.0f | outcome $%7.2f (%6.2f c/sh) | edge %5.2f c | +5s %6.2f | +30s %6.2f | 30s value-price %6.2f c/sh | avg px %.2f | bn2 %5.2f' % (
        name, len(rs), sh, pnl, 100 * pnl / sh, w('edge'), w('mo5'), w('mo30'), 100 * sum(ev) / max(1e-9, evsh), w('price') / 100, w('bn2') / 100))
print('common windows', len(common))
line('LIVE all', L, ls); line('PAPER all', P, ps)
line('LIVE fills paper also has', [a for a, b, c in both], ls)
line('  the same fills in PAPER', [b for a, b, c in both], ps)
line('LIVE-ONLY fills', onlyL, ls)
line('PAPER-ONLY fills', onlyP, ps)
dts = sorted(c for a, b, c in both)
print('live learns of a common fill later than paper by (s): med %.2f p25 %.2f p75 %.2f p90 %.2f' % (dts[len(dts) // 2], dts[len(dts) // 4], dts[3 * len(dts) // 4], dts[int(.9 * len(dts))]))
# live-only: which kinds?  cancel in flight etc.
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
rows = pickle.load(open(W + '/live_rows.pkl', 'rb'))
idx = {(r['f']['key'], r['f']['side'], round(r['f']['t_known'], 3)): r for r in rows}
def tag(fs):
    c = collections.Counter(); sh = collections.Counter()
    for f in fs:
        r = idx.get((f['key'], f['side'], round(f['t'], 3)))
        if r is None:
            # mm_fill time is a few ms after mm_exec
            cand = [x for x in rows if x['f']['key'] == f['key'] and x['f']['side'] == f['side'] and abs(x['f']['t_known'] - f['t']) < 0.05]
            r = cand[0] if cand else None
        if r is None: c['?'] += 1; continue
        k = ('inflight' if r['inflight'] else 'resting') + ' / ' + r['pos'][2:]
        c[k] += 1; sh[k] += f['size']
    return c, sh
for name, fs in (('live fills paper also has', [a for a, b, c in both]), ('LIVE-ONLY', onlyL)):
    c, sh = tag(fs)
    print(name, {k: (c[k], round(sh[k])) for k in sorted(c)})

# ---- what was the live bot doing at the moment of each PAPER-ONLY fill?
import json, glob
D = DATA
ev = collections.defaultdict(list)     # key -> live events
for d in sorted(glob.glob(D + '/journal-maker-live/*/events.jsonl')):
    for line in open(d):
        r = json.loads(line)
        if r.get('key') and r['type'] in ('mm_quote', 'mm_cancel', 'order_rejected', 'mm_fill', 'mm_pull', 'mm_late_hold'):
            ev[r['key']].append(r)
        elif r['type'] == 'order_cancelled':
            ev['*'].append(r)
pq = collections.defaultdict(list)
for d in sorted(glob.glob(D + '/journal-maker-v2/*/events.jsonl')):
    for line in open(d):
        r = json.loads(line)
        if r.get('key') in common and r['type'] in ('mm_quote', 'mm_cancel'):
            pq[r['key']].append(r)
import bisect
cls = collections.Counter(); clsh = collections.Counter(); clv = collections.defaultdict(float)
ex = []
for g in onlyP:
    k, s, t = g['key'], g['side'], g['t']
    # live: the last quote on this side before t, and whether it was still resting at t
    lq = [r for r in ev[k] if r['type'] == 'mm_quote' and r['side'] == s and r['t'] <= t + 0.2]
    # paper quote that got filled: last paper quote on this side before t
    pp = [r for r in pq[k] if r['type'] == 'mm_quote' and r['side'] == s and r['t'] <= t]
    pquote = pp[-1] if pp else None
    if not lq:
        c = 'live had no bid on this side yet'
    else:
        last = lq[-1]
        age = t - last['t']
        nxt = [r for r in ev[k] if r['type'] == 'mm_quote' and r['side'] == s and r['t'] > t + 0.2]
        # was live resting at t? we know the next live quote time; cancels are in '*' (by order id) - approximate by price compare
        if abs(last['price'] - g['price']) < 0.0051:
            c = 'live bid at the SAME price (age %s)' % ('<1s' if age < 1 else '>=1s')
        elif last['price'] > g['price']:
            c = 'live bid HIGHER than paper'
        else:
            c = 'live bid LOWER than paper by %s' % ('1c' if g['price'] - last['price'] < 0.0151 else '2c+')
    cls[c] += 1; clsh[c] += g['size']
    if g.get('edge') is not None and g.get('mo30') is not None:
        clv[c] += (g['edge'] + g['mo30']) * g['size']
    ex.append((k, s, round(t, 2), g['price'], c, pquote and (round(pquote['t'], 2), pquote['price'], pquote.get('up'), pquote.get('dn')), lq and (round(lq[-1]['t'], 2), lq[-1]['price'], lq[-1].get('up'), lq[-1].get('dn'))))
print('PAPER-ONLY fills: where was the live bid at that moment?')
for c, n in cls.most_common():
    print('  %-40s fills %3d shares %4.0f  30s value-price %6.2f c/sh' % (c, n, clsh[c], 100 * clv[c] / max(1e-9, clsh[c])))
for e in ex[:14]:
    print('   ', e)
