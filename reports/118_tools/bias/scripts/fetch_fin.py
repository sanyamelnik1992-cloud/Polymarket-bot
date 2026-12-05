import sys, json, collections, random, os, threading
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import *
from crawl import parse_ts, log
D = BASE + "/data"
sel = []
for l in open(D + "/markets.jsonl"):
    if '"finance-updown"' not in l and '"pyth-finance"' not in l: continue
    m = json.loads(l); tg = m["ev"]["tags"] or []
    if not ("finance-updown" in tg or "pyth-finance" in tg) or m.get("win_idx") is None: continue
    try: toks = json.loads(m["clobTokenIds"])
    except Exception: continue
    ts_s = parse_ts(m.get("endDate")); ts_a = parse_ts(m.get("closedTime")) or parse_ts(m["ev"].get("closedTime"))
    if len(toks) != 2 or not ts_s or not ts_a: continue
    sel.append(dict(id=m["id"], tok=toks[0], ts_s=ts_s, ts_a=ts_a))
random.Random(7).shuffle(sel)
log("FIN selected", len(sel))
fn = D + "/fin_prices.jsonl"; done = set()
if os.path.exists(fn):
    for l in open(fn):
        try: done.add(json.loads(l)["id"])
        except Exception: pass
todo = [m for m in sel if m["id"] not in done]
fp = open(fn, "a"); lock = threading.Lock(); cnt = collections.Counter()
def work(m):
    s0 = m["ts_s"] - 8 * 3600; e0 = min(m["ts_s"] + 1800, m["ts_a"] + 600)
    r = get_json(CLOB + "/prices-history", {"market": m["tok"], "startTs": s0, "endTs": e0, "fidelity": 1}, retries=2, timeout=20)
    h = r.get("history") if isinstance(r, dict) else None
    if h is None:
        r = get_json(CLOB + "/prices-history", {"market": m["tok"], "startTs": s0, "endTs": e0, "fidelity": 5}, retries=2, timeout=20)
        h = r.get("history") if isinstance(r, dict) else None
        cnt["fallback5"] += 1
    with lock:
        fp.write(json.dumps({"id": m["id"], "S": [[x["t"], x["p"]] for x in h] if h else []}) + "\n"); cnt["n"] += 1; cnt["empty"] += (not h)
        if cnt["n"] % 100 == 0: fp.flush(); log("FIN progress", dict(cnt), "of", len(todo))
with ThreadPoolExecutor(16) as ex: list(ex.map(work, todo))
fp.flush(); log("FIN done", dict(cnt))
