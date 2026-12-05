import sys, json, random, collections, threading, os, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import *
from crawl import parse_ts, log
D = BASE + "/data"; DATA = "https://data-api.polymarket.com"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 700
mk = json.load(open(D + "/fin_ud_markets.json")); random.Random(11).shuffle(mk); sel = mk[:N]
cid = {}
for i in range(0, len(sel), 40):
    batch = sel[i:i + 40]
    r = get_json(GAMMA + "/markets", {"id": [m["id"] for m in batch], "limit": 100, "closed": "true"}, timeout=60)
    if isinstance(r, list):
        for x in r: cid[str(x["id"])] = x.get("conditionId")
log("TR mapped", len(cid), "of", len(sel))
fn = D + "/fin_ud_trades.jsonl"; fp = open(fn, "w"); lock = threading.Lock(); cnt = collections.Counter()
def work(m):
    c = cid.get(str(m["id"]))
    if not c: cnt["nocid"] += 1; return
    allt = []; off = 0
    while off < 2000:
        r = get_json(DATA + "/trades", {"market": c, "limit": 500, "offset": off}, retries=2, timeout=40)
        if not isinstance(r, list): cnt["err"] += 1; break
        allt.extend(r)
        if len(r) < 500: break
        off += 500
    with lock:
        fp.write(json.dumps({"id": m["id"], "T": [[t.get("timestamp"), t.get("price"), t.get("size"), t.get("side"), t.get("outcome")] for t in allt]}) + "\n")
        cnt["n"] += 1; cnt["trades"] += len(allt)
        if cnt["n"] % 50 == 0: fp.flush(); log("TR progress", dict(cnt), "of", len(sel))
with ThreadPoolExecutor(8) as ex: list(ex.map(work, sel))
fp.flush(); log("TR done", dict(cnt))
