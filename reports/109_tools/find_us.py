import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)
import sys, pickle, collections
from tape_lib import *
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
mine = collections.defaultdict(list)
for f in fills:
    mine[int(f['key'].split('-')[1])].append(f)
score = collections.Counter(); nwin = 0
tapes = {}
for d in windows():
    st = d['start']
    if st not in mine: continue
    nwin += 1; tapes[st] = d
    held = collections.defaultdict(lambda: [0.0, 0.0])
    for ts, t, mk in txs(d):
        for m in mk:
            if m[2] == 'B': held[m[1]][0 if m[3] == 'U' else 1] += m[4]
    up = sum(f['size'] for f in mine[st] if f['side'] == 'U'); dn = sum(f['size'] for f in mine[st] if f['side'] == 'D')
    for w, (u, dd) in held.items():
        if abs(u - up) < 0.03 and abs(dd - dn) < 0.03: score[w] += 1
print('windows with our live fills in the tape:', nwin, '| best candidate matches', score.most_common(2)[0][1] if score else 0, 'windows; runner-up', score.most_common(2)[1][1] if len(score) > 1 else 0)
us = score.most_common(1)[0][0]
pickle.dump(us, open(W + '/us_wallet.pkl', 'wb'))     # kept local, never printed
# time difference: tape timestamp vs our match_ts (exchange 'matched_at', whole seconds)
diffs = collections.Counter(); n = 0; rank_info = []
for st, d in tapes.items():
    ours = sorted(mine[st], key=lambda f: f['match_ts'])
    for ts, t, mk in txs(d):
        lv = collections.defaultdict(list)
        for k, m in enumerate(mk):
            lv[round(m[5], 4)].append(m)
        for k, m in enumerate(mk):
            if m[1] != us: continue
            side, q = maker_view(m)
            c = [f for f in ours if f['side'] == side and abs(f['price'] - q) < 1e-6 and abs(f['size'] - m[4]) < 0.011 and not f.get('_u')]
            if c:
                f = min(c, key=lambda f: abs(f['match_ts'] - ts)); f['_u'] = 1
                diffs[int(round(ts - f['match_ts']))] += 1; n += 1
            # our place in the taker order
            levels = []
            for x in mk:
                p = round(x[5], 4)
                if not levels or levels[-1] != p: levels.append(p)
            li = levels.index(round(m[5], 4)); same = lv[round(m[5], 4)]
            rank_info.append((len(levels), li, same.index(m), len(same), sum(x[4] for x in same), sum(x[4] for x in mk), m[4]))
print('our fills found in the tape:', n, '| tape timestamp minus the exchange match second:', dict(sorted(diffs.items())))
# where were we in the taker orders that filled us?
tot = len(rank_info)
single = sum(1 for r in rank_info if r[0] == 1); lastlvl = sum(1 for r in rank_info if r[0] > 1 and r[1] == r[0] - 1); mid = tot - single - lastlvl
print('taker orders that filled us: %d | one price level %d (%.0f%%) | several levels, we were in a fully swept level %d (%.0f%%) | several levels, we were in the last level %d (%.0f%%)' % (
    tot, single, 100 * single / tot, mid, 100 * mid / tot, lastlvl, 100 * lastlvl / tot))
lastinq = sum(1 for r in rank_info if r[2] == r[3] - 1 and r[3] > 1); firstinq = sum(1 for r in rank_info if r[2] == 0 and r[3] > 1); alone = sum(1 for r in rank_info if r[3] == 1)
print('our place among the makers filled at our price: the only one %d | first %d | last %d | in between %d' % (alone, firstinq, lastinq, tot - alone - firstinq - lastinq))
import statistics
print('size of the taker order that hit us: median %.0f shares, mean %.0f; makers filled with us at our price: median %d' % (statistics.median(r[5] for r in rank_info), statistics.mean(r[5] for r in rank_info), statistics.median(r[3] for r in rank_info)))
