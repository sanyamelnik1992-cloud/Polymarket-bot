"""Finished events of a sport's series between two dates with their moneyline.  python -I evs.py SERIES_ID FROM TO OUT.json [DAYS_PER_PIECE]"""
import gzip, io, json, sys, time, datetime as dt, urllib.request
from concurrent.futures import ThreadPoolExecutor
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-script)", "Accept-Encoding": "gzip"}
sid, frm, to, out = sys.argv[1:5]; piece = int(sys.argv[5]) if len(sys.argv) > 5 else 2


def get(u):
    err = None
    for k in range(6):
        try:
            b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60).read()
            return json.loads(gzip.GzipFile(fileobj=io.BytesIO(b)).read() if b[:2] == b"\x1f\x8b" else b)
        except Exception as e:  # noqa: BLE001
            err = e; time.sleep(1.5 * 2 ** k)
    print("ERR", u[-120:], err); return []


def days(a, b, n):
    a, b = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    while a < b:
        c = min(b, a + dt.timedelta(days=n)); yield a.isoformat(), c.isoformat(); a = c


def one(w):
    res, off = {}, 0
    while True:
        p = get(f"https://gamma-api.polymarket.com/events?limit=50&closed=true&series_id={sid}&order=startTime&ascending=true&start_time_min={w[0]}T00:00:00Z&start_time_max={w[1]}T00:00:00Z&offset={off}")
        for e in p or []:
            ms = [m for m in e.get("markets") or [] if m.get("outcomePrices") and m.get("outcomes")]
            ml = [m for m in ms if m.get("sportsMarketType") == "moneyline"] or [m for m in ms if m.get("slug") == e.get("slug")] or (ms if len(ms) == 1 else [])
            for m in ml[:3]:
                o = json.loads(m["outcomes"])
                res[e["slug"] + ("|" + (m.get("groupItemTitle") or "") if len(ml) > 1 else "")] = dict(slug=e["slug"], start=e.get("startTime"), fin=e.get("finishedTimestamp"), closed=e.get("closedTime"), score=e.get("score"), vol=m.get("volumeNum"),
                      cond=m["conditionId"], outcomes=o, px=json.loads(m["outcomePrices"]), title=e.get("title"), q=m.get("question"), git=m.get("groupItemTitle"), n=len(ml), fee=(m.get("feeSchedule") or {}).get("rate"), delay=m.get("secondsDelay"))
        off += 50
        if not p or len(p) < 50:
            return res


res = {}
with ThreadPoolExecutor(8) as ex:
    for r in ex.map(one, days(frm, to, piece)):
        res.update(r)
json.dump(res, open(out, "w"))
v = sorted((x["vol"] or 0) for x in res.values())
print(out, "markets", len(res), "volume", round(sum(v)), "median", round(v[len(v) // 2]) if v else 0, "p90", round(v[int(.9 * len(v))]) if v else 0)
for k in list(res)[:2] + list(res)[-2:]:
    print("  ", res[k])
