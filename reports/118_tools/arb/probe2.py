import sys, json, time
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/arb")
from lib import *
import urllib.error
# closed markets, last days, volume filter
d = http(f"{GAMMA}/markets?closed=true&limit=5&order=volumeNum&ascending=false&end_date_min=2026-11-20T00:00:00Z&end_date_max=2026-12-04T00:00:00Z&volume_num_min=50000")
print("n", len(d)); m = d[0]
print({k: m.get(k) for k in ["question","slug","conditionId","outcomes","outcomePrices","closedTime","endDate","umaResolutionStatus","volumeNum","feeSchedule","resolvedBy","events"] if k in m and k != "events"})
print("events field:", [ (x.get("slug"), x.get("id")) for x in (m.get("events") or [])][:2])
print("all keys:", sorted(m.keys())[:80])
cid = m["conditionId"]
for lim in (1000, 500):
    try:
        t = http(f"https://data-api.polymarket.com/trades?market={cid}&limit={lim}&offset=0&takerOnly=true")
        print("trades limit", lim, "->", len(t), "keys", sorted(t[0].keys()) if t else None, t[0] if t else None); break
    except urllib.error.HTTPError as e:
        print("trades limit", lim, "err", e.code, e.read()[:200])
try:
    t2 = http(f"https://data-api.polymarket.com/trades?market={cid}&limit=500&offset=3000&takerOnly=true"); print("offset 3000 ->", len(t2))
except urllib.error.HTTPError as e:
    print("offset 3000 err", e.code, e.read()[:200])
tok = json.loads(m["clobTokenIds"])[0]
now = int(time.time())
for fid in (1, 10, 60):
    try:
        ph = http(f"{CLOB}/prices-history?market={tok}&startTs={now-86400*3}&endTs={now}&fidelity={fid}")
        print("prices-history fidelity", fid, "->", len(ph.get("history", [])))
    except urllib.error.HTTPError as e:
        print("ph err", fid, e.code, e.read()[:150])
