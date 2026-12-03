"""A SLOW static ladder on the public tape: every R seconds bids are laid d cents under the fair value of 1 s ago and stay for the whole
block (no fast cancel). A rung is filled only when a print goes THROUGH its price (the level was swept: the queue does not matter).
Tape time is ~2 s after the match. Value = fair value 30 s later minus the price; and by the outcome."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r109 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import sys, math, collections
from tape_lib import *
F = Fair(); LAG = 2
def run(R=5, depths=(0.01, 0.02, 0.03, 0.04, 0.06, 0.08), lo=10, hi=225, pull_bp=None):
    res = collections.defaultdict(lambda: collections.defaultdict(list))     # depth -> window -> [(v30, pnl, q)]
    nw = 0
    for d in windows():
        st, win = d['start'], d['win']
        K = F.K(st)
        if K is None or K != K: continue
        nw += 1
        low, high = {}, {}
        for ts, t, mk in txs(d):
            u = ts - LAG - st
            if u < 0 or u > 240: continue
            tup = taker_up(t)
            for m in mk:
                side, q = maker_view(m); upx = q if side == 'U' else 1 - q
                if tup: high[u] = max(high.get(u, 0.0), upx)        # taker bought Up: makers sold Up / bought Down
                else: low[u] = min(low.get(u, 1.0), upx)
        for tb in range(lo, hi, R):
            f = F.up(st, st + tb - 1, K=K)
            if f is None: continue
            if pull_bp is not None:
                mv = F.ret_bp(st + tb - 1, -3, 0)
                if mv is None or abs(mv) > pull_bp: continue          # a turbulent moment: no ladder this block
            for side, p in (('U', f), ('D', 1 - f)):
                if not 0.10 <= p <= 0.90: continue
                for dd in depths:
                    b = math.floor((p - dd) * 100 + 1e-9) / 100
                    if b < 0.05: continue
                    for u in range(tb + 1, min(tb + R, 233) + 1):
                        hit = (low.get(u, 1.0) < b - 1e-9) if side == 'U' else (high.get(u, 0.0) > 1 - b + 1e-9)
                        if hit:
                            f30 = F.up(st, st + u + 30, K=K) if u + 30 <= 236 else None
                            v30 = None if f30 is None else ((f30 if side == 'U' else 1 - f30) - b)
                            res[dd][st].append((v30, (1.0 if win == side else 0.0) - b, b))
                            break
    return nw, res
def show(title, nw, res):
    print(title, '| windows', nw)
    for dd in sorted(res):
        W_ = res[dd]
        allv = [x for v in W_.values() for x in v]
        n = len(allv)
        v = [x[0] for x in allv if x[0] is not None]
        perw = [sum(x[0] for x in vs if x[0] is not None) for vs in W_.values()]
        perw += [0.0] * (nw - len(perw))
        mu = sum(perw) / nw; sd = math.sqrt(sum((x - mu) ** 2 for x in perw) / (nw - 1)); t = mu / (sd / math.sqrt(nw)) if sd > 0 else 0
        pw = [sum(x[1] for x in vs) for vs in W_.values()] + [0.0] * (nw - len(W_))
        mu2 = sum(pw) / nw; sd2 = math.sqrt(sum((x - mu2) ** 2 for x in pw) / (nw - 1)); t2 = mu2 / (sd2 / math.sqrt(nw)) if sd2 > 0 else 0
        print('   rung %d c under the fair value: fills per window %5.2f | 30 s value - price %6.2f c (t %5.2f) | by outcome %6.2f c (t %5.2f) | $ per window at 5 shares: %5.2f (30 s) / %5.2f (outcome)' % (
            round(dd * 100), n / nw, 100 * sum(v) / max(1, len(v)), t, 100 * sum(x[1] for x in allv) / max(1, n), t2, 5 * mu, 5 * mu2))
nw, res = run(R=5); show('ladder re-laid every 5 s', nw, res)
nw, res = run(R=10); show('ladder re-laid every 10 s', nw, res)
nw, res = run(R=5, pull_bp=1.0); show('every 5 s, no ladder after a Binance move > 1 bp in 3 s', nw, res)
nw, res = run(R=5, lo=10, hi=120); show('every 5 s, only window seconds 10-120', nw, res)
print()
for R in (1, 2, 3):
    nw, res = run(R=R, depths=(0.02, 0.03, 0.04, 0.06, 0.08)); show('ladder re-laid every %d s (info 1 s old)' % R, nw, res)
