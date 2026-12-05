import sys, json
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import *
from crawl import parse_ts
D = BASE + "/data"
have = {}
for l in open(D + "/fin_prices.jsonl"):
    x = json.loads(l); have[x["id"]] = len(x["S"])
tested = 0
for l in open(D + "/markets.jsonl"):
    if '"finance-updown"' not in l: continue
    m = json.loads(l); mid = m["id"]
    if mid not in have or have[mid] != 0 or m.get("win_idx") is None: continue
    toks = json.loads(m["clobTokenIds"]); ts_s = parse_ts(m["endDate"]); ts_a = parse_ts(m.get("closedTime"))
    print("EMPTY market", mid, m["question"][:60], "| end", m["endDate"], "| closed", m.get("closedTime"), "| start", m.get("startDate"), "| vol", m.get("volumeNum"))
    for fid in (1, 5, 10, 15, 60):
        r = get_json(CLOB + "/prices-history", {"market": toks[0], "startTs": ts_s - 8 * 3600, "endTs": min(ts_s + 1800, ts_a + 600), "fidelity": fid}, retries=1, timeout=20)
        h = r.get("history") if isinstance(r, dict) else None
        print("   window[-8h,+] fid", fid, "->", (len(h) if h is not None else r))
    r = get_json(CLOB + "/prices-history", {"market": toks[0], "interval": "max", "fidelity": 720}, retries=1, timeout=20)
    h = r.get("history") if isinstance(r, dict) else None
    print("   interval=max fid720 ->", (len(h), h[:1], h[-1:]) if h else r)
    tested += 1
    if tested >= 3: break
ok = [k for k, v in have.items() if v > 0]
print("have", len(have), "nonempty", len(ok))
