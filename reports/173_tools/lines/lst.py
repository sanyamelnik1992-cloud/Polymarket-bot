"""All spread and total markets of a league: python -I lst.py SERIES FROM TO OUT.pkl [THREADS]
rows: event slug, start, closed time, finished time, type, line, outcomes, prices at the end, condition id, volume, delay, teams of the event (outcomes of the moneyline)"""
import httpx, json, pickle, sys, time, collections
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
sid, a, b, out = sys.argv[1:5]; nt = int(sys.argv[5]) if len(sys.argv) > 5 else 8
c = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=60, limits=httpx.Limits(max_connections=nt))
L = lambda x: json.loads(x) if isinstance(x, str) else (x or [])
d0, d1 = datetime.fromisoformat(a), datetime.fromisoformat(b)
def one(d):
    g, off = [], 0
    while True:
        r = None
        for k in range(6):
            try:
                q = c.get("https://gamma-api.polymarket.com/events", params={"series_id": sid, "limit": 20, "offset": off, "order": "startTime", "ascending": "true", "start_time_min": d.strftime("%Y-%m-%dT00:00:00Z"), "start_time_max": (d + timedelta(days=1)).strftime("%Y-%m-%dT00:00:00Z")})
                r = q.json()
                if isinstance(r, list): break
            except Exception:
                pass
            time.sleep(1 + 2 * k)
        for e in r or []:
            ml = [m for m in e.get("markets") or () if m.get("sportsMarketType") == "moneyline"]
            tm = L(ml[0].get("outcomes")) if ml else None
            for m in e.get("markets") or ():
                if m.get("sportsMarketType") in ("spreads", "totals"):
                    g.append((e["slug"], e.get("startTime"), m.get("closedTime"), e.get("finishedTimestamp"), m["sportsMarketType"], m.get("line"), L(m.get("outcomes")), L(m.get("outcomePrices")), m.get("conditionId"), float(m.get("volumeNum") or 0), m.get("secondsDelay"), tm, m.get("question"), m.get("slug")))
        if not r or len(r) < 20:
            return g
        off += 20
t0 = time.time()
with ThreadPoolExecutor(nt) as ex:
    al = [x for g in ex.map(one, [d0 + timedelta(days=i) for i in range((d1 - d0).days)]) for x in g]
pickle.dump(al, open(out, "wb"), protocol=5)
v = [x[9] for x in al]; print(out, len(al), "markets", len({x[0] for x in al}), "games", f"{time.time()-t0:.0f} s")
for k in ("spreads", "totals"):
    w = [x[9] for x in al if x[4] == k]; print("  ", k, len(w), f"$ {sum(w):,.0f}", {t: sum(1 for y in w if y >= t) for t in (50, 200, 500, 1000, 5000)}, "volume in them", {t: round(sum(y for y in w if y >= t)) for t in (200, 1000)})
print("   delay", collections.Counter(x[10] for x in al).most_common(3), "first day", min((x[1] or "z") for x in al) if al else None)
