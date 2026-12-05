import sys, json, random, collections, threading, os
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import *
from crawl import parse_ts, log
D = BASE + "/data"
mk = json.load(open(D + "/fin_ud_markets.json")); random.Random(11).shuffle(mk); mk = mk[:3000]
fn = D + "/fin_ud_prices.jsonl"; fp = open(fn, "a"); lock = threading.Lock(); c2 = collections.Counter()
log("UD2 start, markets", len(mk))
def work(m):
    ts_s = parse_ts(m["endDate"]); ts_a = parse_ts(m["closedTime"]) or ts_s
    s0 = ts_s - 3 * 3600; e0 = min(ts_s + 900, ts_a + 600)
    if e0 <= s0: return
    r = get_json(CLOB + "/prices-history", {"market": m["tok0"], "startTs": s0, "endTs": e0, "fidelity": 1}, retries=2, timeout=20)
    h = r.get("history") if isinstance(r, dict) else None
    if h is None:
        r = get_json(CLOB + "/prices-history", {"market": m["tok0"], "startTs": s0, "endTs": e0, "fidelity": 5}, retries=2, timeout=20)
        h = r.get("history") if isinstance(r, dict) else None; c2["fb"] += 1
    with lock:
        fp.write(json.dumps({"id": m["id"], "S": [[x["t"], x["p"]] for x in h] if h else []}) + "\n"); c2["n"] += 1; c2["empty"] += (not h)
        if c2["n"] % 100 == 0: fp.flush(); log("UD progress", dict(c2), "of", len(mk))
with ThreadPoolExecutor(16) as ex: list(ex.map(work, mk))
fp.flush(); log("UD done", dict(c2))
