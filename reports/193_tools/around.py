"""Public trades around the cheap purchases of one stranger's bot (chosen by tag): the price before, the sweep, the price after. Wallets are not stored. python around.py TAG6 [max]  -> ar_TAG.pkl"""
import collections, json, pickle, sys, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from realpay import load; from common import get, DATA

w = sys.argv[1]; rows, _ = load(); L = sorted([r for r in rows if r["w"] == w], key=lambda r: r["t"])
if len(sys.argv) > 2: L = [L[i] for i in sorted(np.random.default_rng(1).choice(len(L), min(len(L), int(sys.argv[2])), replace=False))]
def tr(cid, a, b, taker, pages):
    out, cur = [], None
    for _ in range(pages):
        d = get(DATA + "/v2/trades", {"condition": cid, "taker_only": "true" if taker else "false", "limit": 1000, "start": int(a), "end": int(b), **({"cursor": cur} if cur else {})})
        if d is None: return out, False
        for x in d["data"]:
            t = int(x["timestamp"])
            if a <= t < b: out.append((t, int(x["outcome_index"]), x["side"], float(x["price"]), float(x["size"]), x["transaction_hash"][-10:]))
        cur = d["pagination"].get("next_cursor")
        if not cur or not d["pagination"].get("has_more") or not d["data"] or int(d["data"][-1]["timestamp"]) < a: return out, True
    return out, False
def one(r):
    A, ok = tr(r["cid"], r["t"] - 3 * 3600, r["t"] + 3600, True, 60); M, ok2 = tr(r["cid"], r["t"] - 3, r["t"] + 4, False, 60); return dict(r, path=A, ok=ok, near=M, ok2=ok2)
t0 = time.time()
with ThreadPoolExecutor(10) as ex: R = list(ex.map(one, L))
pickle.dump(R, open(f"ar_{w}.pkl", "wb")); print(w, len(R), "purchases,", sum(r["ok"] for r in R), "complete,", round(time.time() - t0), "s")
