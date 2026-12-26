"""The games of today, open or closed, that started between two moments, in the shape of ev_games.py. python today_ev.py FROM TO OUT.json"""
import json, sys, time
sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
from common import GAMMA, get
OUT = {}
def market(m, e): return [m["conditionId"].lower(), m["slug"], m.get("endDate") or e.get("endDate"), m.get("closedTime"), json.loads(m.get("outcomePrices") or "[]") if m.get("closed") else [], float(m.get("volumeNum") or 0), float((m.get("feeSchedule") or {}).get("rate") or 0), None, m.get("sportsMarketType") or "", m.get("gameStartTime")]
for closed in ("false", "true"):
    cur = None
    while True:
        d = get(GAMMA + "/events/keyset", {"closed": closed, "tag_slug": "games", "start_time_min": sys.argv[1], "start_time_max": sys.argv[2], "limit": 50, **({"after_cursor": cur} if cur else {})})
        for e in d["events"]:
            M = [market(m, e) for m in e.get("markets") or [] if m.get("conditionId") and float(m.get("volumeNum") or 0) > 0]
            if M: OUT[e["id"]] = [e["slug"], e["id"], e.get("endDate"), float(e.get("volume") or 0), "game", M, [t.get("slug") for t in e.get("tags") or []][:12], e.get("startTime")]
        cur = d.get("next_cursor")
        if not cur or not d["events"]: break
json.dump(list(OUT.values()), open(sys.argv[3], "w")); print(time.strftime("%H:%M:%S", time.gmtime()), len(OUT), "events,", sum(len(e[5]) for e in OUT.values()), "markets with trades,", round(sum(m[5] for e in OUT.values() for m in e[5])), "shares")
