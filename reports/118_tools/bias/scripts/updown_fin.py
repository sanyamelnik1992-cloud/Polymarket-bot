import sys, json, collections, os, threading, time, re
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import *
from crawl import parse_ts, log, utc, iso
D = BASE + "/data"
tag = get_json(GAMMA + "/tags/slug/finance"); tid = tag.get("id") if isinstance(tag, dict) else None
log("UD finance tag id", tid)
CRYPTO = {"crypto", "crypto-prices", "bitcoin", "ethereum", "solana", "xrp", "5M", "15M", "1H", "4h"}
wins = []; t = utc(2025, 12, 1)
while t < utc(2026, 12, 6): wins.append((t, t + 10 * 86400)); t += 10 * 86400
seen = set(); mk = []; lock = threading.Lock(); cnt = collections.Counter()
def crawl(w):
    out = []; off = 0
    while True:
        r = get_json(GAMMA + "/events", {"closed": "true", "limit": 100, "offset": off, "tag_id": tid, "end_date_min": iso(w[0]), "end_date_max": iso(w[1]), "order": "volume", "ascending": "false"}, timeout=90)
        if isinstance(r, dict): log("UD ERR", str(r)[:150], iso(w[0]), off); break
        out.extend(r)
        if len(r) < 100: break
        off += 100
    with lock:
        for e in out:
            if e.get("id") in seen: continue
            seen.add(e.get("id")); cnt["events"] += 1
            tg = [x.get("slug") for x in (e.get("tags") or [])]
            if "up-or-down" not in tg or (set(tg) & CRYPTO): continue
            cnt["updown_events"] += 1
            for m in e.get("markets") or []:
                try:
                    outs = json.loads(m["outcomes"]) if isinstance(m.get("outcomes"), str) else m.get("outcomes")
                    pr = [float(x) for x in (json.loads(m["outcomePrices"]) if isinstance(m.get("outcomePrices"), str) else m.get("outcomePrices"))]
                    toks = json.loads(m["clobTokenIds"])
                except Exception: cnt["bad"] += 1; continue
                if len(outs) != 2 or max(pr) < 0.99: cnt["unresolved"] += 1; continue
                mk.append(dict(id=m["id"], ev=e["id"], slug=e.get("slug"), question=m.get("question"), outcomes=outs, tok0=toks[0], win_idx=(0 if pr[0] >= 0.99 else 1),
                               endDate=m.get("endDate"), closedTime=m.get("closedTime"), vol=m.get("volumeNum"), feesEnabled=m.get("feesEnabled"), feeType=m.get("feeType"), tags=tg))
                cnt["markets"] += 1
with ThreadPoolExecutor(4) as ex: list(ex.map(crawl, wins))
log("UD crawl done", dict(cnt))
json.dump(mk, open(D + "/fin_ud_markets.json", "w"))
fn = D + "/fin_ud_prices.jsonl"; fp = open(fn, "w"); c2 = collections.Counter()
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
