"""Pool of wallets from category leaderboards (all-time + month, top 500 each) + daily PnL series per wallet (cached)."""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from api import get
from concurrent.futures import ThreadPoolExecutor
D = "https://data-api.polymarket.com"
CATS = ["overall", "politics", "sports", "finance", "economics", "culture", "tech", "mentions", "crypto"]
pool = {}
for per in ["all", "month"]:
    for cat in CATS:
        cur = None
        for page in range(5):
            url = f"{D}/v2/leaderboard?time_period={per}&category={cat}&sort_by=PNL&limit=100"
            url += (f"&cursor={cur}" if cur else "")
            d = get(url)
            if not d or not d.get("data"): break
            for r in d["data"]:
                e = pool.setdefault(r["user_id"].lower(), {"name": r.get("user_name"), "boards": {}})
                e["boards"][f"{cat}_{per}"] = {"rank": r["rank"], "pnl": r["pnl"], "vol": r["volume"]}
            pg = d.get("pagination") or {}
            cur = pg.get("next_cursor")
            if not pg.get("has_more"): break
        print(per, cat, len(pool), flush=True)
json.dump(pool, open("pool.json", "w"))
print("pool", len(pool), flush=True)
out = {}
def one(w):
    x = get(f"{D}/v2/user-pnl?user={w}&interval=max&fidelity=1d")
    return w, ((x or {}).get("data") or {}).get("points")
with ThreadPoolExecutor(3) as ex:
    for i, (w, pts) in enumerate(ex.map(one, list(pool))):
        out[w] = pts
        if i % 100 == 0:
            print("pnl", i, flush=True)
json.dump(out, open("pnl_series.json", "w"))
print("done", len(out), "empty", sum(1 for v in out.values() if not v), flush=True)
