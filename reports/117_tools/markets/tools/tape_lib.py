"""Shared helpers: load a window tape, split into taker orders (transactions) with makers in MATCH order, Binance fair value."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r110 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import json, gzip, glob, math, os, numpy as np
def windows(kind='5m', asset='btc'):
    for p in sorted(glob.glob(f'{W}/tape/{asset}_{kind}_*.json.gz')):
        try:
            d = json.load(gzip.open(p, 'rt'))
        except Exception:
            continue
        yield d
def txs(d):
    """Yields (ts, taker_row, makers in match order). Row = [ts, wallet, B/S, U/D, size, price, tx, name]."""
    rows = d['rows']
    i, n = 0, len(rows)
    while i < n:
        j = i + 1
        while j < n and rows[j][6] == rows[i][6]:
            j += 1
        grp = rows[i:j]
        if len(grp) >= 2:
            yield grp[0][0], grp[0], grp[1:][::-1]
        i = j
def maker_view(m):
    """(side acquired 'U'/'D', price paid for it)."""
    ts, w, sd, ou, sz, q = m[:6]
    if sd == 'B':
        return ou, q
    return ('D' if ou == 'U' else 'U'), 1.0 - q
def taker_up(t):
    return (t[2] == 'B') == (t[3] == 'U')
class Fair:
    def __init__(self, path=f'{W}/bn1s.npz', sym='BTCUSDT'):
        B = np.load(path); self.px = B[sym].astype(float); self.t0 = int(B['t0'])
        px = self.px; lp = np.log(px); self.lp = lp
        sq = np.full(len(px), np.nan); sq[10:] = (lp[10:] - lp[:-10]) ** 2
        sig = np.full(len(px), np.nan)
        for c in range(10):
            idx = np.arange(c, len(px), 10)
            v = np.where(np.isnan(sq[idx]), 0.0, sq[idx]); cs = np.cumsum(v); roll = cs.copy(); roll[360:] = cs[360:] - cs[:-360]
            sig[idx[360:]] = np.sqrt(roll[360:] / 3600.0)
        self.sig = sig
    def K(self, st):
        a = self.px[st - 62 - self.t0: st - 2 - self.t0]
        return float(np.nanmean(a)) if len(a) else None
    def up(self, st, t, dur=300, K=None):
        """fair value of Up at time t (price known at t = close of second t-1); None outside the data or after the closing TWAP began."""
        i = int(t) - self.t0 - 1
        if i < 3700 or i >= len(self.px) or np.isnan(self.px[i]): return None
        tau0 = (st + dur - 62) - t
        if tau0 <= 0: return None
        s = self.sig[i]
        if not np.isfinite(s) or s <= 0: return None
        K = K or self.K(st)
        z = math.log(self.px[i] / K) / (s * math.sqrt(tau0 + 19.5))
        return 0.5 * math.erfc(-z / math.sqrt(2))
    def ret_bp(self, t, a, b):
        """Binance log return in bp between the instants t+a and t+b."""
        i, j = int(t) + a - self.t0 - 1, int(t) + b - self.t0 - 1
        if i < 0 or j >= len(self.px) or np.isnan(self.px[i]) or np.isnan(self.px[j]): return None
        return (self.lp[j] - self.lp[i]) * 1e4
