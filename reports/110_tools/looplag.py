import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r110 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)
import json, glob, pickle, collections
D = DATA + '/journal-maker-live'
orders, fills, settles = pickle.load(open(W + '/live.pkl', 'rb'))
st = []
for d in sorted(glob.glob(D + '/*/events.jsonl')):
    prev_over = 0
    for line in open(d):
        if '"status"' not in line: continue
        r = json.loads(line)
        if r['type'] != 'status': continue
        s = r['stats']
        st.append((r['t'], s.get('lag_max_ms', 0), s.get('lag_over_100ms', 0) - prev_over, s.get('gc_max_ms', 0), s.get('decide_max_ms', 0)))
        prev_over = s.get('lag_over_100ms', 0)
def q(xs, p):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(p * len(xs)))]
lags = [x[1] for x in st]
print('30 s intervals:', len(st), '| loop lag max per interval: med %d  p75 %d  p90 %d  p99 %d  max %d ms | intervals with lag > 100 ms: %d (%.1f%%)' % (
    q(lags, .5), q(lags, .75), q(lags, .9), q(lags, .99), max(lags), sum(1 for x in lags if x > 100), 100 * sum(1 for x in lags if x > 100) / len(lags)))
print('gc pause max per interval: med %.0f p90 %.0f max %.0f ms' % (q([x[3] for x in st], .5), q([x[3] for x in st], .9), max(x[3] for x in st)))
# per interval: worst cancel latency vs loop lag max
import bisect
ts = [x[0] for x in st]
rows = []
for o in orders.values():
    for t, l in ((o.get('t_cancel_ack'), o.get('cancel_ms')), (o['t_ack'], o['place_ms'])):
        if t is None: continue
        i = bisect.bisect_left(ts, t)
        if i < len(st) and st[i][0] - t < 31:
            rows.append((l, st[i][1]))
for lo, hi in ((0, 250), (250, 500), (500, 1000), (1000, 99999)):
    xs = [lag for l, lag in rows if lo <= l < hi]
    print('  requests that took %4d-%5d ms: n %5d | loop-lag max of their 30 s interval: med %3d  p75 %3d  p90 %3d ms' % (lo, hi, len(xs), q(xs, .5), q(xs, .75), q(xs, .9)))
