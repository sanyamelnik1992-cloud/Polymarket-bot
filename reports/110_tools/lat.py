import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r110 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)
import pickle, collections, math
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
def q(xs, p):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(p * len(xs)))]
O = list(orders.values())
pl = [o['place_ms'] for o in O]; ca = [o['cancel_ms'] for o in O if o.get('cancel_ms') is not None]
for name, xs in (('place', pl), ('cancel', ca)):
    print('%-6s n=%5d  p10 %4.0f  p25 %4.0f  med %4.0f  p75 %4.0f  p90 %5.0f  p95 %5.0f  p99 %5.0f ms | >250 ms: %4.1f%%  >500: %4.1f%%  >1000: %4.1f%%' % (
        name, len(xs), q(xs, .1), q(xs, .25), q(xs, .5), q(xs, .75), q(xs, .9), q(xs, .95), q(xs, .99),
        100 * sum(1 for x in xs if x > 250) / len(xs), 100 * sum(1 for x in xs if x > 500) / len(xs), 100 * sum(1 for x in xs if x > 1000) / len(xs)))
# by run
runs = collections.defaultdict(list)
for o in O:
    if o.get('cancel_ms') is not None: runs[o['run']].append(o['cancel_ms'])
for r in sorted(runs):
    xs = runs[r]
    if len(xs) > 50: print('   run', r, 'cancels', len(xs), 'med %4.0f p75 %4.0f p90 %5.0f  >250ms %4.1f%%' % (q(xs, .5), q(xs, .75), q(xs, .9), 100 * sum(1 for x in xs if x > 250) / len(xs)))
# cancels that were LATE (order matched) vs in time, by the cancel's own latency
late = [o for o in O if o.get('end_late')]; intime = [o for o in O if o.get('end') == 'cancelled']
print('cancels in time %d, too late (already matched) %d = %.1f%% of cancels' % (len(intime), len(late), 100 * len(late) / (len(late) + len(intime))))
for name, xs in (('in time', [o['cancel_ms'] for o in intime]), ('too late', [o['cancel_ms'] for o in late])):
    print('   %-9s cancel latency med %4.0f p75 %4.0f p90 %5.0f' % (name, q(xs, .5), q(xs, .75), q(xs, .9)))
# why were the late ones being cancelled?
print('reason of the cancel that came too late:', dict(collections.Counter(o.get('why') for o in late)))
print('reason of all cancels:', dict(collections.Counter(o.get('why') for o in intime)))
# late rate by reason
for why in ('requote', 'gate', 'pause', 'price', 'too_low', 'time'):
    a = sum(1 for o in late if o.get('why') == why); b = sum(1 for o in intime if o.get('why') == why)
    if a + b: print('   %-8s late %3d of %5d = %4.1f%%' % (why, a, a + b, 100 * a / (a + b)))
# for late cancels: how long had the order rested before we sent the cancel, and the gap between cancel send and when we learned the fill
gaps = []
for o in late:
    if o['fills']:
        f = o['fills'][0]
        gaps.append((o['t_cancel_send'] - o['t_ack'], f['t_known'] - o['t_cancel_send'], o['cancel_ms'], f['match_ts'] - o['t_cancel_send'] if f['match_ts'] else None))
print('late cancels with a fill:', len(gaps))
print('   order age when the cancel was sent: med %.2f s, p25 %.2f, p75 %.2f' % (q([g[0] for g in gaps], .5), q([g[0] for g in gaps], .25), q([g[0] for g in gaps], .75)))
print('   we learned of the fill after the cancel was sent by: med %.2f s p25 %.2f p75 %.2f p90 %.2f' % (q([g[1] for g in gaps], .5), q([g[1] for g in gaps], .25), q([g[1] for g in gaps], .75), q([g[1] for g in gaps], .9)))
ms = [g[3] for g in gaps if g[3] is not None]
print('   exchange match second minus cancel send time (match_ts has 1 s resolution): med %.2f p25 %.2f p75 %.2f  (negative = matched BEFORE we even sent the cancel)' % (q(ms, .5), q(ms, .25), q(ms, .75)))
print('   share matched before the cancel was sent (match second + 1 <= cancel send):', round(100 * sum(1 for x in ms if x + 1.0 <= 0) / len(ms), 1), '%')
