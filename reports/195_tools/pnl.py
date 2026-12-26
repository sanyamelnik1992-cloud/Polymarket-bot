"""The exchange's own result of the wallets behind deep fills (tags only). python who2/pnl.py N"""
import sys; sys.path[:0] = ["/tmp/claude-0/s/591621585521/scratchpad/hourlive_wt"]
import collections, glob, json, pickle, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from pmbot.http import get_json
W = pickle.load(open("who2/W.pkl", "rb")); A = {}
for f in glob.glob("who2/mk_*.pkl"):
    for rs in pickle.load(open(f, "rb"))["rows"].values():
        for x in rs: A[x[6]] = x[7]
R = []
for tg, v in W.items():
    c = sum(x[0] * x[1] for z in v.values() for x in z); g = sum(x[1] * (x[3] - x[0]) for z in v.values() for x in z); R.append((tg, len(v), c, g))
n = int(sys.argv[1]); top = [r for r in sorted(R, key=lambda r: -r[3]) if r[1] >= 5][:n]; have = {r[0] for r in top}; top += [r for r in sorted(R, key=lambda r: -r[1])[:n] if r[0] not in have]
def one(r):
    out = {}
    for iv in ("1m", "all"):
        for k in range(3):
            try: out[iv] = get_json("https://data-api.polymarket.com/v2/user-pnl", {"user": A[r[0]], "interval": iv, "fidelity": "1d"}); break
            except Exception as e: out[iv] = {"err": type(e).__name__}; time.sleep(1)
    return r, out
with ThreadPoolExecutor(8) as ex: Q = list(ex.map(one, top))
pickle.dump({"pnl": Q, "addr": {r[0]: A[r[0]] for r in top}}, open("who2/pnl.pkl", "wb"))
