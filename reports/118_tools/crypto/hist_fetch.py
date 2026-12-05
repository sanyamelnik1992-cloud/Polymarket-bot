"""Fetch resolved daily 'above' events (Gamma) and Yes-token prices-history (CLOB, hourly) with resume; <= 5 req/s overall."""
import json, os, sys, time, threading, calendar, datetime as dt, subprocess
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto")
from pm_model import D, curl_json
coins = sys.argv[1].split(","); d0, d1 = sys.argv[2], sys.argv[3]; budget = float(sys.argv[4])
T0 = time.time()
MON = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
lock = threading.Lock(); last = [0.0]
def rl():
    with lock:
        w = last[0] + 0.21 - time.time()
        if w > 0: time.sleep(w)
        last[0] = time.time()
def days(a, b):
    y, m, d = map(int, a.split("-")); t = calendar.timegm((y, m, d, 0, 0, 0))
    y, m, d = map(int, b.split("-")); t1 = calendar.timegm((y, m, d, 0, 0, 0))
    while t <= t1:
        yield time.gmtime(t); t += 86400
EVF = D + "cache/hist_events.json"
ev = json.load(open(EVF)) if os.path.exists(EVF) else {}
todo = []
for c in coins:
    for g in days(d0, d1):
        slug = f"{c}-above-on-{MON[g.tm_mon - 1]}-{g.tm_mday}-{g.tm_year}"
        if slug not in ev: todo.append(slug)
def fetch_ev(slug):
    if time.time() - T0 > budget: return
    rl()
    r = curl_json(f"https://gamma-api.polymarket.com/events?slug={slug}")
    if isinstance(r, list) and r:
        e = r[0]; rows = []
        for m in e.get("markets") or []:
            try:
                op = json.loads(m.get("outcomePrices") or "[]"); toks = json.loads(m.get("clobTokenIds") or "[]")
            except Exception: continue
            g = (m.get("groupItemTitle") or "").replace(",", "").replace("$", "")
            try: K = float(g)
            except Exception: continue
            rows.append(dict(K=K, end=m.get("endDate"), op=op, cid=m.get("conditionId"), tok=toks[0] if toks else None, closed=m.get("closed"), start=m.get("startDate"), vol=m.get("volumeNum"), q=m.get("question")))
        ev[slug] = rows
    elif isinstance(r, list):
        ev[slug] = []
with ThreadPoolExecutor(4) as ex: list(ex.map(fetch_ev, todo))
json.dump(ev, open(EVF, "w"))
print("events", len(ev), "markets", sum(len(v) for v in ev.values()), "t", round(time.time() - T0), flush=True)
# prices-history
jobs = []
for slug, rows in ev.items():
    for m in rows:
        if not m["tok"] or not m["end"]: continue
        fn = D + f"cache/hp/{m['tok'][:24]}.json"
        if not os.path.exists(fn): jobs.append((m, fn))
print("price jobs", len(jobs), flush=True)
nfail = [0]
def fetch_p(job):
    m, fn = job
    if time.time() - T0 > budget: return
    end = int(dt.datetime.fromisoformat(m["end"].replace("Z", "+00:00")).timestamp())
    rl()
    r = curl_json(f"https://clob.polymarket.com/prices-history?market={m['tok']}&startTs={end - 6 * 86400}&endTs={end + 600}&fidelity=60")
    h = r.get("history") if isinstance(r, dict) else None
    if h is None:
        nfail[0] += 1; return
    json.dump(h, open(fn, "w"))
with ThreadPoolExecutor(4) as ex: list(ex.map(fetch_p, jobs))
done = sum(1 for _, fn in jobs if os.path.exists(fn))
print("price jobs done", done, "of", len(jobs), "fails", nfail[0], "t", round(time.time() - T0), flush=True)
