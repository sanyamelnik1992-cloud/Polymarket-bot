import json, sys, time
sys.path.insert(0, ".")
from api import get
D = "https://data-api.polymarket.com"; C = "https://clob.polymarket.com"; G = "https://gamma-api.polymarket.com"
def show(tag, d, n=600):
    print("##", tag, "->", (json.dumps(d)[:n] if d is not None else "None"), flush=True)
lb = get(f"{D}/v2/leaderboard?time_period=month&category=politics&sort_by=PNL&limit=100")
rows = lb["data"]; print(len(rows), lb.get("pagination"))
w = rows[2]["user_id"]
x = get(f"{D}/v2/user-pnl?user={w}&interval=max&fidelity=1d"); pts = x["data"]["points"]
show("pnl points", {"n": len(pts), "head": pts[:2], "tail": pts[-2:]})
now = int(time.time())
t = get(f"{D}/v2/trades?user={w}&limit=5")
show("recent trades", [(r["timestamp"], r["side"], r["price"], r["size"], r["slug"]) for r in t["data"]], 900)
show("pagination", t.get("pagination"))
t2 = get(f"{D}/v2/trades?user={w}&limit=5&end={now-60*86400}")
show("older trades", [(r["timestamp"], r["side"], r["price"], r["size"], r["slug"]) for r in (t2 or {}).get("data", [])], 900)
r0 = (t2 or {}).get("data") or t["data"]
cid, tok, ts = r0[0]["condition_id"], r0[0]["token_id"], r0[0]["timestamp"]
for u in [f"{D}/trades?market={cid}&limit=2", f"{D}/v2/trades?condition_id={cid}&limit=2", f"{D}/v2/trades?token_id={tok}&limit=2",
          f"{D}/v2/trades?asset={tok}&limit=2", f"{D}/v2/trades?markets={cid}&limit=2", f"{D}/v2/trades?conditionId={cid}&limit=2",
          f"{D}/v2/positions?user={w}&limit=2", f"{D}/v2/closed-positions?user={w}&limit=2", f"{D}/v2/activity?user={w}&limit=2",
          f"{D}/v2/market-trades?market={cid}&limit=2", f"{D}/v2/market-stats?market={cid}"]:
    show(u.replace(D, "")[:70], get(u), 260)
show("prices-history 1min", get(f"{C}/prices-history?market={tok}&startTs={ts-1800}&endTs={ts+7200}&fidelity=1"), 500)
show("prices-history interval max fid60", get(f"{C}/prices-history?market={tok}&interval=max&fidelity=60"), 300)
show("gamma clob_token_ids", get(f"{G}/markets?clob_token_ids={tok}"), 900)
show("gamma condition_ids closed", get(f"{G}/markets?condition_ids={cid}&closed=true"), 400)
