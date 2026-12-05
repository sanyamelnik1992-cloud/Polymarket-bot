"""Cache-only: assemble pnl_series.json from already-fetched /v2/user-pnl responses (no network)."""
import json, os, hashlib, sys
CACHE = "cache"; D = "https://data-api.polymarket.com"
pool = json.load(open("pool.json")); out = {}; miss = 0
for w in pool:
    h = os.path.join(CACHE, hashlib.md5(f"{D}/v2/user-pnl?user={w}&interval=max&fidelity=1d".encode()).hexdigest() + ".json")
    if os.path.exists(h):
        try: out[w] = (json.load(open(h)).get("data") or {}).get("points")
        except Exception: miss += 1
    else: miss += 1
inall = [w for w, e in pool.items() if any(k.endswith("_all") for k in e["boards"])]
print("series cached", len(out), "missing", miss, "| all-board wallets cached", sum(1 for w in inall if w in out), "of", len(inall))
json.dump(out, open("pnl_series.json", "w"))
