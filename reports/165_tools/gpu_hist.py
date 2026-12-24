"""The production code of the paper log (pmbot/gpuidx.py) over the recorded month: hourly steps at hh:04:20, index = the rebuilt one, book = the $1,000 impact prices.
usage: gpu_hist.py REPO DATA   DATA = the public 30 s impact prices and the funding history of the four markets (imp_*.json.gz, ph_*.json.gz)"""
import sys, datetime, numpy as np
sys.path.insert(0, sys.argv[1])
from pmbot import gpuidx as G
import cidx
H = 3600000
D = lambda m, d, h=0: int(datetime.datetime(2026, m, d, h, tzinfo=datetime.timezone.utc).timestamp() * 1000)
cfg = G.load_cfg(sys.argv[1] + "/config/gpu_index.toml")
A = {}
for s in cfg.chips:
    a = cidx.IM[s]; a = a[~np.isnan(a[:, 1:5]).any(axis=1)]; A[s] = a[np.argsort(a[:, 0])]
st = G.new_state()
for w in range(D(11, 30, 21), D(12, 24, 6), H):
    data = {}
    for s in cfg.chips:
        a, ix = A[s], cidx.IX[s].get(w)
        k = np.searchsorted(a[:, 0], w + 260000)
        if k >= len(a) or a[k, 0] > w + H: continue
        data[s] = dict(index=ix[0] if ix else None, bids=[(a[k, 3], 1e9)], asks=[(a[k, 4], 1e9)], funding=[(t / 1000, r) for t, r in cidx.FU[s].items() if w - H < t <= w])
    G.step(cfg, st, w / 1000 + 260, data)
print(G.summary(cfg, st, D(12, 24, 6) / 1000))
