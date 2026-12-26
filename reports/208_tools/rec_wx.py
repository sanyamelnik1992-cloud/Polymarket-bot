"""Best prices and trades of the daily temperature markets, as the exchange's stream tells them. python rec_wx.py CODE_DIR OUT_DIR HOURS
m,index,slug,cid,end | q,ms,index,bid,ask (of Yes) | t,ms,index,side of the token (0 = Yes),B or S (the taker),price,shares,exchange ms"""
import asyncio, gzip, json, os, sys, time
CODE, OUT, HOURS = sys.argv[1], sys.argv[2], float(sys.argv[3]); sys.path.insert(0, CODE)
from pmbot.bot.bookfeed import BookFeed
from pmbot.http import get_json
import calendar
os.makedirs(OUT, exist_ok=True); IX, f, hour, n, last = {}, None, None, [0, 0], {}
def ts(s): return calendar.timegm(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")) if s else 0
def w(x):
    global f, hour
    h = time.strftime("%Y%m%d-%H", time.gmtime())
    if h != hour:
        if f: f.close()
        f, hour = gzip.open(f"{OUT}/{h}.{int(time.time())}.csv.gz", "at", 5), h; last.clear()
        for s, (i, c, e) in IX.items(): f.write(f"m,{i},{s},{c},{e:.0f}\n")
    f.write(x + "\n")
def best(s, b, a):
    if last.get(s) == (b, a): return
    last[s] = (b, a); n[0] += 1; w(f"q,{time.time() * 1000:.0f},{IX[s][0]},{b:g},{a:g}")
def trade(s, side, act, p, q, ms): n[1] += 1; w(f"t,{time.time() * 1000:.0f},{IX[s][0]},{side},{act[:1]},{p:g},{q:g},{ms}")
def universe():
    out, cur, now = {}, None, time.time()
    while True:
        r = get_json("https://gamma-api.polymarket.com/events/keyset", {"closed": "false", "limit": 100, "tag_slug": "weather", "end_date_min": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 86400)),
                     "end_date_max": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 3.2 * 86400)), **({"after_cursor": cur} if cur else {})})
        for e in r["events"]:
            if not e["slug"].startswith(("highest-temperature", "lowest-temperature")): continue
            for m in e.get("markets") or []:
                if m.get("closed") or not m.get("clobTokenIds"): continue
                out[m["slug"]] = (m["conditionId"].lower(), ts(m.get("endDate") or e.get("endDate")), tuple(json.loads(m["clobTokenIds"])))
        cur = r.get("next_cursor")
        if not cur or not r["events"]: return out
async def main():
    fd = BookFeed(best, trade); task = asyncio.create_task(fd.run()); t0 = time.time(); nxt = 0
    while time.time() - t0 < HOURS * 3600:
        if time.time() >= nxt:
            try:
                U = await asyncio.to_thread(universe)
                for s, (c, e, tok) in U.items():
                    if s not in IX: IX[s] = (len(IX), c, e); w(f"m,{IX[s][0]},{s},{c},{e:.0f}")
                fd.want({s: x[2] for s, x in U.items()}); nxt = time.time() + 600; print(time.strftime("%H:%M:%S"), len(U), "markets,", n, dict(fd.stats), flush=True); f.flush()
            except Exception as e: print(time.strftime("%H:%M:%S"), repr(e)[:200], flush=True); nxt = time.time() + 30
        await asyncio.sleep(5)
    fd.stop = True; await task
try: asyncio.run(main())
finally: f and f.close()
