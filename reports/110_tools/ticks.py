"""Binance spot + futures trade ticks of 1-2 Dec as numpy arrays (time in ms, price)."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r110 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import numpy as np, zipfile, io, os
def load(kind):
    out = f'{W}/agg/{kind}.npz'
    if os.path.exists(out):
        z = np.load(out); return z['t'], z['p']
    T, P = [], []
    for d in ('2026-12-01', '2026-12-02'):
        with zipfile.ZipFile(f'{W}/agg/{kind}-{d}.zip') as zf:
            raw = zf.read(zf.namelist()[0])
        skip = 1 if raw[:3] == b'agg' else 0
        a = np.loadtxt(io.BytesIO(raw), delimiter=',', usecols=(1, 5), skiprows=skip)
        t = a[:, 1]
        t = t / 1000.0 if t[0] > 1e14 else t        # spot: microseconds -> ms
        T.append(t); P.append(a[:, 0])
    t = np.concatenate(T); p = np.concatenate(P)
    o = np.argsort(t, kind='stable'); t, p = t[o], p[o]
    np.savez_compressed(out, t=t, p=p)
    return t, p
def at(t, p, x):
    """price of the last trade at or before each time x (ms)."""
    i = np.searchsorted(t, x, side='right') - 1
    return np.where(i >= 0, p[np.clip(i, 0, len(p) - 1)], np.nan)
if __name__ == '__main__':
    for k in ('spot', 'fut'):
        t, p = load(k)
        print(k, len(t), t[0], t[-1], p[0], p[-1])
