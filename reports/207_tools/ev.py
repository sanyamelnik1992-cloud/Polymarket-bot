"""Games and up-or-down events of one stretch of days, with their markets."""
import collections, datetime as dt, json, re, sys
from concurrent.futures import ThreadPoolExecutor
from common import GAMMA, get
a, z = dt.date.fromisoformat(sys.argv[1]), dt.date.fromisoformat(sys.argv[2]); OUT = {}
def market(m, e): return [m["conditionId"].lower(), m["slug"], m.get("endDate") or e.get("endDate"), m.get("closedTime"), json.loads(m.get("outcomePrices") or "[]"), float(m.get("volumeNum") or 0), float((m.get("feeSchedule") or {}).get("rate") or 0), m.get("startDate") or m.get("createdAt"), m.get("sportsMarketType"), m.get("gameStartTime")]
def scan(q):
    cur, n = None, 0
    while True:
        d = get(GAMMA + "/events/keyset", {**q, "limit": 50, "volume_min": 3000, "tag_slug": sys.argv[4], **({"after_cursor": cur} if cur else {})})
        if d is None: raise SystemExit(f"no answer: {q}")
        for e in d["events"]:
            n += 1; tags = [t.get("slug") for t in e.get("tags") or []]; slug = e["slug"]; game = "games" in tags or bool(e.get("gameId")); up = "updown" in slug or "up-or-down" in slug or "up-or-down" in tags
            if not (game or up): continue
            OUT[e["id"]] = [slug, e["id"], e.get("endDate"), float(e.get("volume") or 0), "updown" if up else "game", [market(m, e) for m in e.get("markets") or [] if m.get("conditionId") and m.get("slug") and float(m.get("volumeNum") or 0) > 0], tags[:12], e.get("startTime")]
        cur = d.get("next_cursor")
        if not cur or not d["events"]: return n
jobs = []
while a < z:
    for h in range(0, 24, 6): t = dt.datetime.combine(a, dt.time(h)); jobs.append({"closed": "true", "end_date_min": t.strftime("%FT%TZ"), "end_date_max": (t + dt.timedelta(hours=6)).strftime("%FT%TZ")})
    a += dt.timedelta(days=1)
with ThreadPoolExecutor(8) as ex: n = sum(ex.map(scan, jobs))
json.dump(list(OUT.values()), open(sys.argv[3], "w")); L = list(OUT.values()); print(n, "events, kept", len(L))
for k in ("game", "updown"):
    c, v, m = collections.Counter(), collections.Counter(), collections.Counter()
    for e in L:
        if e[4] != k: continue
        s = re.match(r"^[a-z0-9]+", e[0]).group(0); c[s] += 1; v[s] += sum(x[5] for x in e[5]); m[s] += len(e[5])
    print(k, sum(c.values()), "events", sum(m.values()), "markets", round(sum(v.values()) / 1e6), "M shares;", ", ".join(f"{s} {n}/{m[s]}/{v[s] / 1e6:.0f}M" for s, n in c.most_common(45)))
