import sys, json, random, collections, threading, os, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import *
from crawl import parse_ts, log
D = BASE + "/data"; API = "https://data-api.polymarket.com/v2/trades"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 700
mk = json.load(open(D + "/fin_ud_markets.json")); random.Random(11).shuffle(mk); sel = mk[:N]
cid = {}
for i in range(0, len(sel), 40):
    batch = sel[i:i + 40]
    r = get_json(GAMMA + "/markets", {"id": [m["id"] for m in batch], "limit": 100, "closed": "true"}, timeout=60)
    if isinstance(r, list):
        for x in r: cid[str(x["id"])] = x.get("conditionId")
log("TR2 mapped", len(cid), "of", len(sel))
# detect cursor parameter name on the first market
cursor_name = None
m0 = next(m for m in sel if cid.get(str(m["id"])))
p1 = get_json(API, {"conditionId": cid[str(m0["id"])], "limit": 500}, retries=2, timeout=30)
if isinstance(p1, dict) and p1.get("pagination", {}).get("next_cursor"):
    nc = p1["pagination"]["next_cursor"]; t0 = p1["data"][-1]["timestamp"]
    for name in ("cursor", "next_cursor", "after", "page_token"):
        p2 = get_json(API, {"conditionId": cid[str(m0["id"])], "limit": 500, name: nc}, retries=1, timeout=30)
        if isinstance(p2, dict) and p2.get("data") and p2["data"][0]["timestamp"] <= t0 and p2["data"][0].get("transaction_hash") != p1["data"][0].get("transaction_hash"):
            cursor_name = name; break
log("TR2 cursor param:", cursor_name, "| first page records", len(p1.get("data", [])) if isinstance(p1, dict) else p1)
fn = D + "/fin_ud_trades.jsonl"; fp = open(fn, "w"); lock = threading.Lock(); cnt = collections.Counter()
def work(m):
    c = cid.get(str(m["id"]))
    if not c: cnt["nocid"] += 1; return
    ts_s = parse_ts(m["endDate"]); allt = []; cur = None; pages = 0
    while pages < 8:
        pr = {"conditionId": c, "limit": 500}
        if cur and cursor_name: pr[cursor_name] = cur
        r = get_json(API, pr, retries=2, timeout=40); pages += 1
        if not isinstance(r, dict) or "data" not in r: cnt["err"] += 1; break
        d = r["data"]; allt.extend(d)
        pg = r.get("pagination", {})
        if not d or not pg.get("has_more") or not pg.get("next_cursor") or not cursor_name: break
        if min(x["timestamp"] for x in d) < ts_s - 2 * 3600: break
        cur = pg["next_cursor"]
    with lock:
        fp.write(json.dumps({"id": m["id"], "T": [[t["timestamp"], t["price"], t["size"], t["side"], t.get("outcome_index"), t.get("transaction_hash")] for t in allt]}) + "\n")
        cnt["n"] += 1; cnt["trades"] += len(allt); cnt["pages"] += pages
        if cnt["n"] % 50 == 0: fp.flush(); log("TR progress", dict(cnt), "of", len(sel))
with ThreadPoolExecutor(8) as ex: list(ex.map(work, sel))
fp.flush(); log("TR done", dict(cnt))
