"""Which open markets outside of games does the exchange hold a taker's order in (secondsDelay)? python hold_scan.py"""
import httpx, json, collections, time
G = "https://gamma-api.polymarket.com"; c = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)", "Accept-Encoding": "gzip"}, timeout=30)
cur, n, H, ex, tags = None, 0, collections.Counter(), collections.defaultdict(list), collections.defaultdict(collections.Counter)
while True:
    r = c.get(G + "/events/keyset", params={"closed": "false", "limit": 50, **({"after_cursor": cur} if cur else {})})
    if r.status_code != 200: time.sleep(1); continue
    d = r.json()
    for e in d["events"]:
        T = [t.get("slug") for t in e.get("tags") or []]; game = "games" in T
        for m in e.get("markets") or []:
            if m.get("closed") or not m.get("acceptingOrders"): continue
            n += 1; k = (m.get("secondsDelay"), "game" if game else "other", bool(m.get("itode") or m.get("itodeEnabled"))); H[k] += 1
            if not game and (m.get("secondsDelay") or 0) > 0:
                ex[m["secondsDelay"]].append(m["slug"]); tags[m["secondsDelay"]].update(T)
    cur = d.get("next_cursor")
    if not cur or not d["events"]: break
print(n, "markets", H.most_common(12))
for k in ex: print(k, len(ex[k]), ex[k][:12], tags[k].most_common(12))
