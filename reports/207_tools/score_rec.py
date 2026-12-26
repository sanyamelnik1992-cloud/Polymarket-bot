"""Every CHANGE of a score or a status in the exchange's own score stream (public, no key), all sports, with our receive time in milliseconds. python score_rec.py HOURS -> data/YYYYmmdd-HH.jsonl.gz"""
import asyncio, gzip, json, sys, time, collections, websockets
END = time.time() + 3600 * float(sys.argv[1]); last, n, f, hour = {}, collections.Counter(), None, None
def w(r):
    global f, hour
    h = time.strftime("%Y%m%d-%H", time.gmtime())
    if h != hour:
        if f: f.close()
        f, hour = gzip.open(f"data/{h}.{int(time.time())}.jsonl.gz", "at", 5), h
    f.write(json.dumps(r) + "\n")
async def main():
    t1 = 0
    while time.time() < END:
        try:
            async with websockets.connect("wss://sports-api.polymarket.com/ws", user_agent_header="Mozilla/5.0 (compatible; research-script)", ping_interval=None, compression=None) as s:
                while time.time() < END:
                    m = await asyncio.wait_for(s.recv(), 60); ms = round(time.time() * 1000)
                    if m in ("ping", "PING"): await s.send("pong"); continue
                    try: d = json.loads(m)
                    except ValueError: continue
                    for x in d if isinstance(d, list) else [d]:
                        if not isinstance(x, dict): continue
                        k = x.get("gameId") or x.get("id") or x.get("slug"); lg = str(x.get("leagueAbbreviation") or x.get("league") or "").lower(); n[lg] += 1
                        v = (x.get("score"), x.get("status"), x.get("ended"), x.get("period"))
                        if last.get(k) != v: last[k] = v; w({"ms": ms, **x})
                    if time.time() - t1 > 60: t1 = time.time(); f and f.flush(); print(time.strftime("%H:%M:%S", time.gmtime()), len(last), n.most_common(12), flush=True)
        except Exception as e: print(repr(e)[:160], flush=True); await asyncio.sleep(3)
asyncio.run(main())
