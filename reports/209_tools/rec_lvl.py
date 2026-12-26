"""The levels of the books where our own bids stand (20, 12, 6, 3, 2 cents on both sides) and the best prices, every change with the exchange's time: how long does our bid stand after the best price fell?
m,index,slug,start,type,sport | b,received ms,exchange ms,index,bid,ask | l,received ms,exchange ms,index,side,price,shares.   python rec_lvl.py CODE_DIR OUT_DIR HOURS"""
import asyncio, gzip, json, os, sys, time, tomllib
CODE, OUT, HOURS = sys.argv[1], sys.argv[2], float(sys.argv[3]); sys.path.insert(0, CODE)
from pmbot import traps as T
from pmbot.bot import bookfeed as BF
from pmbot.http import get_json
C = tomllib.load(open(f"{CODE}/config/traps_ingame_live.toml", "rb"))["traps"]; TAGS = C["tags"]; VOL = float(C.get("max_volume", 1e6))
IX, TOK, last, lev, f, n, names = {}, {}, {}, {}, None, [0, 0, 0], []
R = {round(p * 1000): p for p in (.02, .03, .06, .12, .20)}
def w(x):
    global f
    if f is None: f = gzip.open(f"{OUT}/{time.strftime('%Y%m%d-%H%M')}.{int(time.time())}.csv.gz", "at", 5)
    f.write(x + "\n")
def level(rec, ms, i, side, price, size):
    p = round(price * 1000) if side == 0 else round((1 - price) * 1000)
    if p in R and lev.get((i, side, p)) != size: lev[i, side, p] = size; n[1] += 1; w(f"l,{rec:.0f},{ms},{i},{side},{R[p]:g},{size:g}")
class Feed(BF.BookFeed):
    def message(self, raw, c=None):
        super().message(raw, c); n[2] += 1
        if raw[:1] not in "[{": return
        rec = time.time() * 1000
        try: d = json.loads(raw)
        except ValueError: return
        for e in d if isinstance(d, list) else [d]:
            ms = e.get("timestamp") or 0; k = e.get("event_type")
            if k == "price_change":
                for x in e.get("price_changes") or ():
                    i = TOK.get(x["asset_id"])
                    if i is None: continue
                    level(rec, ms, i, 0 if x["side"] == "BUY" else 1, float(x["price"]), float(x["size"])); t = (x.get("best_bid"), x.get("best_ask"))
                    if t[0] is not None and last.get(i) != t: last[i] = t; n[0] += 1; w(f"b,{rec:.0f},{ms},{i},{t[0]},{t[1]}")
            elif k == "book":
                i = TOK.get(e.get("asset_id"))
                if i is None: continue
                seen = set()
                for s, L in ((0, e.get("bids") or e.get("buys") or ()), (1, e.get("asks") or e.get("sells") or ())):
                    for x in L:
                        p = float(x["price"]); q = round(p * 1000) if s == 0 else round((1 - p) * 1000)
                        if q in R: seen.add((s, q)); level(rec, ms, i, s, p, float(x["size"]))
                for s in (0, 1):
                    for q in R:
                        if (s, q) not in seen: level(rec, ms, i, s, R[q] if s == 0 else 1 - R[q], 0.)
async def main():
    fd = Feed(lambda *a: None, lambda *a: None); task = asyncio.create_task(fd.run()); t0 = time.time(); lt = 0.
    while time.time() - t0 < HOURS * 3600:
        try:
            U = [m for m in await asyncio.to_thread(T.fetch_ingame, get_json, time.time(), 4., VOL, TAGS) if m["fam"] in ("soccer", "esports")]
            for m in U:
                if m["cid"] not in IX: IX[m["cid"]] = i = len(IX); TOK[m["tok"][0]] = i; w(f"m,{i},{m['slug']},{m['start']:.0f},{m['typ']},{m['fam']}")
            fd.want({m["cid"]: tuple(m["tok"]) for m in U})
        except Exception as e: print(time.strftime("%H:%M:%S"), repr(e)[:200], flush=True)
        if time.time() - lt > 300: lt = time.time(); print(time.strftime("%H:%M:%S"), len(U), "markets", n, "cpu", round(time.process_time()), flush=True); f and f.flush()
        await asyncio.sleep(60)
    fd.stop = True; await task
try: asyncio.run(main())
finally: f and f.close()
