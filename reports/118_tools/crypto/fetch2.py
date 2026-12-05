"""Persistent-connection fetcher (<= 5 req/s overall): remaining 'above' price histories + daily/weekly 'hit' events and their price histories."""
import json, os, sys, time, threading, gzip, http.client, ssl, calendar, datetime as dt
from concurrent.futures import ThreadPoolExecutor
D = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto/"
T0 = time.time(); BUDGET = float(sys.argv[1])
MON = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
tl = threading.local(); lock = threading.Lock(); last = [0.0]
def rl():
    with lock:
        w = last[0] + 0.2 - time.time()
        if w > 0: time.sleep(w)
        last[0] = time.time()
ctx = ssl.create_default_context()
def get(host, path):
    for k in range(4):
        try:
            c = getattr(tl, "c_" + host, None)
            if c is None:
                c = http.client.HTTPSConnection(host, timeout=40, context=ctx); setattr(tl, "c_" + host, c)
            rl()
            c.request("GET", path, headers={"User-Agent": "research-client", "Accept-Encoding": "gzip"})
            r = c.getresponse(); b = r.read()
            if r.getheader("Content-Encoding") == "gzip": b = gzip.decompress(b)
            if r.status == 200: return json.loads(b)
            if r.status == 429: time.sleep(2 + 2 * k)
        except Exception:
            try: getattr(tl, "c_" + host).close()
            except Exception: pass
            setattr(tl, "c_" + host, None); time.sleep(1 + k)
    return None
def days(a, b):
    y, m, d = map(int, a.split("-")); t = calendar.timegm((y, m, d, 0, 0, 0))
    y, m, d = map(int, b.split("-")); t1 = calendar.timegm((y, m, d, 0, 0, 0))
    while t <= t1:
        yield time.gmtime(t); t += 86400
def mrows(e):
    rows = []
    for m in e.get("markets") or []:
        try: op = json.loads(m.get("outcomePrices") or "[]"); toks = json.loads(m.get("clobTokenIds") or "[]")
        except Exception: continue
        g = (m.get("groupItemTitle") or "")
        try: K = float(g.replace(",", "").replace("$", "").replace("↑", "").replace("↓", "").replace("<", "").strip().split("-")[0])
        except Exception: K = None
        rows.append(dict(K=K, git=g, end=m.get("endDate"), op=op, cid=m.get("conditionId"), tok=toks[0] if toks else None, closed=m.get("closed"), start=m.get("startDate"), vol=m.get("volumeNum"), q=m.get("question"), slug=m.get("slug")))
    return rows
# 1) hit events
EVH = D + "cache/hist_events_hit.json"
evh = json.load(open(EVH)) if os.path.exists(EVH) else {}
slugs = []
for c in ("bitcoin", "ethereum"):
    for g in days("2026-10-15", "2026-12-04"):
        slugs.append(f"what-price-will-{c}-hit-on-{MON[g.tm_mon - 1]}-{g.tm_mday}-{g.tm_year}")
    mon = dt.date(2026, 11, 30)
    for w in range(9):
        a = mon - dt.timedelta(days=7 * w); b = a + dt.timedelta(days=6)
        slugs.append(f"what-price-will-{c}-hit-{MON[a.month - 1]}-{a.day}-{MON[b.month - 1]}-{b.day}-{b.year}")
    for mo in ("october", "november"):
        slugs.append(f"what-price-will-{c}-hit-in-{mo}-2026")
def f_ev(slug):
    if slug in evh or time.time() - T0 > BUDGET: return
    r = get("gamma-api.polymarket.com", f"/events?slug={slug}")
    if isinstance(r, list): evh[slug] = mrows(r[0]) if r else []
with ThreadPoolExecutor(6) as ex: list(ex.map(f_ev, slugs))
json.dump(evh, open(EVH, "w")); print("hit events", len(evh), "markets", sum(len(v) for v in evh.values()), "t", round(time.time() - T0), flush=True)
# 2) price histories: above first (remaining), then hit
ev = json.load(open(D + "cache/hist_events.json"))
jobs = []
for src in (ev, evh):
    for slug, rows in src.items():
        for m in rows:
            if not m["tok"] or not m["end"]: continue
            fn = D + f"cache/hp/{m['tok'][:24]}.json"
            if not os.path.exists(fn): jobs.append((m, fn, 6 if src is ev else 3))
print("price jobs", len(jobs), flush=True)
nf = [0]
def f_p(job):
    m, fn, span = job
    if time.time() - T0 > BUDGET: return
    end = int(dt.datetime.fromisoformat(m["end"].replace("Z", "+00:00")).timestamp())
    st = end - span * 86400
    if m.get("start"): st = min(st, int(dt.datetime.fromisoformat(m["start"].replace("Z", "+00:00")).timestamp())) if span == 3 else st
    r = get("clob.polymarket.com", f"/prices-history?market={m['tok']}&startTs={st}&endTs={end + 600}&fidelity=60")
    h = r.get("history") if isinstance(r, dict) else None
    if h is None: nf[0] += 1; return
    json.dump(h, open(fn, "w"))
with ThreadPoolExecutor(8) as ex: list(ex.map(f_p, jobs))
print("done files", len(os.listdir(D + "cache/hp")), "fails", nf[0], "t", round(time.time() - T0), flush=True)
