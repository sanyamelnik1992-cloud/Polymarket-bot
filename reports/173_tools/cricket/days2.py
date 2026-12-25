"""ESPN's list of cricket matches by day, gently, one file per day.  python -I days2.py FROM TO DIR THREADS"""
import httpx, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
a, b, out, nt = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]); os.makedirs(out, exist_ok=True)
c = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=40, limits=httpx.Limits(max_connections=nt))
d0, d1 = datetime.fromisoformat(a), datetime.fromisoformat(b); bad = [0]
def pick(e, l):
    if "competitions" in e:
        co = (e["competitions"] or [{}])[0].get("competitors") or []; tm = [((t.get("team") or {}).get("displayName"), (t.get("team") or {}).get("name"), (t.get("team") or {}).get("abbreviation"), t.get("homeAway"), t.get("winner"), t.get("score")) for t in co]; cl = (e["competitions"] or [{}])[0].get("class") or {}; st = (e["competitions"] or [{}])[0].get("status") or {}; su = st.get("summary")
    else:
        tm = [(t.get("displayName"), t.get("name"), t.get("abbreviation"), t.get("homeAway"), t.get("winner"), t.get("score")) for t in e.get("competitors") or []]; cl = e.get("class") or {}; su = e.get("summary")
    return {"id": e["id"], "lg": l["id"], "lgname": l["name"], "date": e["date"], "name": e.get("name"), "teams": tm, "sum": su, "cls": cl}
def one(d):
    p = os.path.join(out, f"{d:%Y%m%d}.json")
    if os.path.exists(p):
        return
    for k in range(6):
        for u, q in (("https://site.api.espn.com/apis/site/v2/sports/cricket/scorepanel", {}), ("https://site.web.api.espn.com/apis/v2/scoreboard/header", {"sport": "cricket"})):
            try:
                r = c.get(u, params={**q, "dates": d.strftime("%Y%m%d")})
                if r.status_code == 200:
                    j = r.json()
                    g = [pick(e, s["leagues"][0]) for s in j["scores"] for e in s.get("events", [])] if "scores" in j else [pick(e, l) for s in j["sports"] for l in s["leagues"] for e in l.get("events", [])]
                    json.dump(g, open(p + ".tmp", "w")); os.replace(p + ".tmp", p); return
                bad[0] += 1
            except Exception:
                bad[0] += 1
            time.sleep(1.5 + 2 * k)
t0 = time.time(); days = [d0 + timedelta(days=i) for i in range((d1 - d0).days)][::-1]
with ThreadPoolExecutor(nt) as ex:
    for i, _ in enumerate(ex.map(one, days)):
        if i % 20 == 19: print(i + 1, "of", len(days), "have", len(os.listdir(out)), "refused", bad[0], round(time.time() - t0), "s", flush=True)
print("DONE", len(os.listdir(out)), "refused", bad[0], round(time.time() - t0), "s", flush=True)
