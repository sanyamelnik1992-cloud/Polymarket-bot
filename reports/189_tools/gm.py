import sys, json, time, collections
sys.path.insert(0, "/home/user/Polymarket-bot")
from pmbot.http import get_json
from pmbot.config import GAMMA
import httpx
C = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=30)
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)); now = time.time()
tags = C.get(f"{GAMMA}/tags/slug/dota-2").json(); print({k: tags.get(k) for k in ("id", "slug", "label")})
out, cur = [], None
for _ in range(20):
    r = C.get(f"{GAMMA}/events/keyset", params={"limit": 100, "closed": "false", "tag_id": tags["id"], **({"after_cursor": cur} if cur else {})}); j = r.json(); out += j.get("events") or []; cur = j.get("next_cursor")
    if not cur or not j.get("events"): break
print(len(out), "open events"); json.dump(out, open("/tmp/claude-0/s/591621585521/scratchpad/night/dota/open.json", "w"))
for e in sorted(out, key=lambda e: e.get("startTime") or e.get("endDate") or ""):
    print(e.get("startTime"), e["slug"], "|", e.get("title"), "| id", e.get("id"), "gameId", e.get("gameId"), "| vol", round(float(e.get("volume") or 0)), "|", dict(collections.Counter(m.get("sportsMarketType") for m in e["markets"])))
