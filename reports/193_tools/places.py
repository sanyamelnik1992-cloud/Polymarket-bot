"""How many bids the in-game bot will want today by the hour (Gamma's list of games, the prices of now). python places.py"""
import collections, httpx, time, sys
sys.path.insert(0, ".")          # from the root of the repository
import pmbot.traps as T
c = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=60)
now = time.time(); L = []; cur = None; iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
while True:
    q = {"closed": "false", "limit": 50, "tag_slug": "games", "start_time_min": iso(now - 6 * 3600), "start_time_max": iso(now + 26 * 3600)}
    if cur: q["after_cursor"] = cur
    r = c.get(T.GAMMA + "/events/keyset", params=q).json()
    for e in r["events"]:
        tags = {t.get("slug") for t in e.get("tags") or []}
        if "games" not in tags or tags & T.FIGHTS or tags & T.NOT_INGAME: continue
        for m in e.get("markets") or []:
            x = T.market_of({**m, "endDate": m.get("endDate") or e.get("startTime")}, e, ())
            try: st = T.parse_ts(m.get("gameStartTime") or e["startTime"])
            except (KeyError, TypeError, ValueError): continue
            if not x or x["vol"] >= 1e6: continue
            L.append((st, T.sport_of(e["slug"], tags), e["slug"], m.get("sportsMarketType") or "", x["vol"], x["bid"], x["ask"], T.held_s(m), x["cid"]))
    cur = r.get("next_cursor")
    if not cur or not r["events"]: break
print(len(L), "markets", collections.Counter(x[1] for x in L).most_common(12))
H = {"soccer": 2.2, "nfl": 3.5, "cfb": 3.7, "nba": 2.6, "cbb": 2.3, "nhl": 2.8, "tennis": 2.0, "esports": 3.0}
print("UTC    markets in play (without the NBA) | sides from 40 c, bids of three rungs | old lines 32 / 26 / 23 c")
for h in range(6, 30):
    t = now // 86400 * 86400 + h * 3600 + 1800
    A = [x for x in L if x[0] <= t < x[0] + H.get(x[1], 2.5) * 3600 and x[7] >= 1]
    s = [b for x in A for b in (x[5], 1 - x[6])]
    print(f"{h % 24:02d}:30 {len(A):6d}  sides >= .40 {sum(b >= .4 for b in s):6d} -> {3 * sum(b >= .4 for b in s):6d} bids | old {sum((b >= .32) + (b >= .26) + (b >= .23) for b in s):6d}", dict(collections.Counter(x[1] for x in A).most_common(5)))
