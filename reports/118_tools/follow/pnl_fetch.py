"""Compact daily PnL series for wallets on an all-time board only (resumable). 8 threads, global limiter <= 4.5 req/s."""
import json, sys, os, hashlib, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from api import get
from concurrent.futures import ThreadPoolExecutor
D = "https://data-api.polymarket.com"
pool = json.load(open("pool.json"))
allw = [w for w, e in pool.items() if any(k.endswith("_all") for k in e["boards"])]
out = json.load(open("pnl_compact.json")) if os.path.exists("pnl_compact.json") else {}
def compact(d):
    pts = ((d or {}).get("data") or {}).get("points")
    if not pts: return None
    return [[p["timestamp"], p.get("economic_pnl"), p.get("position_pnl"), p.get("volume"), p.get("volume_usdc")] for p in pts]
def one(w):
    if w in out: return w, out[w], False
    url = f"{D}/v2/user-pnl?user={w}&interval=max&fidelity=1d"
    h = os.path.join("cache", hashlib.md5(url.encode()).hexdigest() + ".json")
    d = None
    if os.path.exists(h):
        try: d = json.load(open(h))
        except Exception: d = None
    if d is None: d = get(url, cache=False)
    return w, compact(d), True
lock = threading.Lock(); n = [0]
print("wallets on all-time boards:", len(allw), "already compact:", len(out), flush=True)
def work(w):
    w, c, new = one(w)
    with lock:
        out[w] = c; n[0] += 1
        if n[0] % 250 == 0:
            json.dump(out, open("pnl_compact.json.tmp", "w")); os.replace("pnl_compact.json.tmp", "pnl_compact.json"); print("pnl", n[0], len(out), flush=True)
with ThreadPoolExecutor(8) as ex: list(ex.map(work, allw))
json.dump(out, open("pnl_compact.json.tmp", "w")); os.replace("pnl_compact.json.tmp", "pnl_compact.json")
print("done", len(out), "empty", sum(1 for v in out.values() if not v), flush=True)
