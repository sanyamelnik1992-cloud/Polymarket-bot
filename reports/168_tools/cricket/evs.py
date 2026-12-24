"""All cricket match markets of the exchange, month by month.  python -I evs.py FROM(YYYY-MM-DD) TO OUT.json"""
import httpx, json, sys, time, collections
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
a, b, out = sys.argv[1:4]
c = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=60, limits=httpx.Limits(max_connections=10))
L = lambda x: json.loads(x) if isinstance(x, str) else (x or [])
d0, d1 = datetime.fromisoformat(a), datetime.fromisoformat(b)
def one(d):
    g, off = [], 0
    while True:
        r = None
        for k in range(6):
            try:
                r = c.get("https://gamma-api.polymarket.com/events", params={"tag_slug": "cricket", "limit": 50, "offset": off, "order": "startTime", "ascending": "true", "start_time_min": d.strftime("%Y-%m-%dT00:00:00Z"), "start_time_max": (d + timedelta(days=3)).strftime("%Y-%m-%dT00:00:00Z")}).json()
                if isinstance(r, list): break
            except Exception:
                pass
            time.sleep(1 + k)
        for e in r or []:
            for m in e.get("markets") or ():
                o = L(m.get("outcomes"))
                g.append({"slug": e["slug"], "mslug": m.get("slug"), "title": e.get("title"), "start": e.get("startTime"), "smt": m.get("sportsMarketType"), "outcomes": o, "px": L(m.get("outcomePrices")), "cid": m.get("conditionId"), "vol": float(m.get("volumeNum") or 0), "closed": m.get("closedTime"), "fin": e.get("finishedTimestamp"), "delay": m.get("secondsDelay"), "fee": (m.get("feeSchedule") or {}).get("rate"), "score": e.get("score"), "q": m.get("question"), "desc": (m.get("description") or "")[:900], "git": m.get("groupItemTitle")})
        if not r or len(r) < 50:
            return g
        off += 50
with ThreadPoolExecutor(10) as ex:
    al = [x for g in ex.map(one, [d0 + timedelta(days=3 * i) for i in range((d1 - d0).days // 3 + 1)]) for x in g]
al = list({x["cid"]: x for x in al}.values()); json.dump(al, open(out, "w"))
print(len(al), "markets,", len({x["slug"] for x in al}), "events, types", collections.Counter(x["smt"] for x in al).most_common(8))
ml = [x for x in al if x["smt"] == "moneyline" and len(x["outcomes"]) == 2 and not {str(o).lower() for o in x["outcomes"]} & {"yes", "no"}]
by = collections.defaultdict(list); pre = collections.defaultdict(list)
for x in ml:
    by[(x["start"] or "?")[:7]].append(x["vol"]); pre[x["slug"].split("-")[0]].append(x["vol"])
for k in sorted(by): w = sorted(by[k]); print(k, len(w), f"$ {sum(w):13,.0f} median {w[len(w)//2]:9,.0f}  >= $20k: {sum(1 for v in w if v >= 2e4)}")
for k, w in sorted(pre.items(), key=lambda q: -sum(q[1]))[:40]: w.sort(); print(f"   {k:14s} {len(w):4d} $ {sum(w):13,.0f} median {w[len(w)//2]:9,.0f}")
