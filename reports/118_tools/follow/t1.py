import json, sys
sys.path.insert(0, ".")
from api import get
D = "https://data-api.polymarket.com"
def show(tag, d, n=700):
    s = json.dumps(d)[:n] if d is not None else "None"
    print("##", tag, "->", s, flush=True)
for cat in ["overall", "politics", "sports", "finance", "economics", "culture", "tech", "geopolitics", "mentions", "weather", "crypto"]:
    d = get(f"{D}/v2/leaderboard?time_period=all&category={cat}&sort_by=PNL&limit=2", cache=False)
    show("lb " + cat, d, 330)
d = get(f"{D}/v2/leaderboard?time_period=all&category=politics&sort_by=PNL&limit=100")
rows = d.get("data") or []
print("n rows politics all", len(rows), "keys", list(rows[0].keys()) if rows else None)
w = rows[5]["user_id"]
show("user-stats", get(f"{D}/v2/user-stats?user={w}"), 900)
show("user-pnl max", (lambda x: {"n": len(x.get("data") or []), "first": (x.get("data") or [None])[:2], "last": (x.get("data") or [None])[-2:]})(get(f"{D}/v2/user-pnl?user={w}&interval=max&fidelity=1d")), 600)
t = get(f"{D}/v2/trades?user={w}&limit=3")
show("v2 trades user", t, 1500)
cid = t["data"][0]["condition_id"]
show("v2 trades market", get(f"{D}/v2/trades?market={cid}&limit=2"), 900)
show("v2 trades market+start/end", get(f"{D}/v2/trades?market={cid}&limit=2&start=1700000000&end=1900000000"), 400)
show("v1 closed-positions", get(f"{D}/closed-positions?user={w}&limit=2"), 900)
show("v1 positions", get(f"{D}/positions?user={w}&limit=2"), 900)
show("v1 activity", get(f"{D}/activity?user={w}&limit=2"), 700)
G = "https://gamma-api.polymarket.com"
show("gamma cond ids", get(f"{G}/markets?condition_ids={cid}"), 1200)
