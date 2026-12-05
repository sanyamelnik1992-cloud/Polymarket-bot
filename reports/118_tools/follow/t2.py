import json, sys
sys.path.insert(0, ".")
from api import get
D = "https://data-api.polymarket.com"
def show(tag, d, n=700):
    s = json.dumps(d)[:n] if d is not None else "None"
    print("##", tag, "->", s, flush=True)
d = get(f"{D}/v2/leaderboard?time_period=all&category=politics&sort_by=PNL&limit=100")
rows = d.get("data") or []
w = rows[5]["user_id"]
x = get(f"{D}/v2/user-pnl?user={w}&interval=max&fidelity=1d")
dd = x.get("data") if isinstance(x, dict) else x
show("user-pnl type", {"type": type(dd).__name__, "keys": list(dd.keys())[:8] if isinstance(dd, dict) else len(dd or [])}, 300)
show("user-pnl head", dd if not isinstance(dd, (list, dict)) else (dd[:2] if isinstance(dd, list) else {k: (v[:2] if isinstance(v, list) else v) for k, v in list(dd.items())[:4]}), 500)
t = get(f"{D}/v2/trades?user={w}&limit=3")
show("v2 trades user", t, 1500)
cid = t["data"][0]["condition_id"]
show("v2 trades market", get(f"{D}/v2/trades?market={cid}&limit=2"), 900)
show("v2 trades market+start/end", get(f"{D}/v2/trades?market={cid}&limit=2&start=1700000000&end=1900000000"), 400)
show("closed-positions", get(f"{D}/closed-positions?user={w}&limit=2"), 900)
show("positions", get(f"{D}/positions?user={w}&limit=2"), 900)
show("activity", get(f"{D}/activity?user={w}&limit=2"), 700)
G = "https://gamma-api.polymarket.com"
show("gamma cond ids", get(f"{G}/markets?condition_ids={cid}"), 1500)
