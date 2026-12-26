"""Best prices and trades of every market of the games being played (the list of "Ловушки: во время игры"), as the exchange's stream tells them: a line for each change.
m,index,slug,start,type,sport,event | q,received ms,exchange ms,index,bid,ask (of outcome 0) | t,received ms,exchange ms,index,outcome of the token,B or S (the taker),price,shares
python rec_play.py CODE_DIR OUT_DIR HOURS"""
import asyncio, gzip, os, sys, time, tomllib
CODE, OUT, HOURS = sys.argv[1], sys.argv[2], float(sys.argv[3]); sys.path.insert(0, CODE)
from pmbot import traps as T
from pmbot.bot import bookfeed as BF
from pmbot.http import get_json
C = tomllib.load(open(f"{CODE}/config/traps_ingame_live.toml", "rb"))["traps"]; TAGS = C["tags"]; VOL = float(C.get("max_volume", 1e6))
CAP = int(sys.argv[4]) if len(sys.argv) > 4 else 10 ** 9; FAM = sys.argv[5].split(",") if len(sys.argv) > 5 else None
IX, f, hour, n, now_ms, names = {}, None, None, [0, 0], [0], []
def w(x):
    global f, hour
    h = time.strftime("%Y%m%d-%H", time.gmtime())
    if h != hour:
        if f: f.close()
        f, hour = gzip.open(f"{OUT}/{h}.{int(time.time())}.csv.gz", "at", 5), h
        for x_ in names: f.write(x_ + "\n")
    f.write(x + "\n")
class Feed(BF.BookFeed):
    def message(self, raw, c=None):
        m = BF.STAMP.search(raw, max(0, len(raw) - 200)) or BF.STAMP.search(raw[:400]); now_ms[0] = int(m.group(1)) if m else 0
        super().message(raw, c)
def best(s, b, a): n[0] += 1; w(f"q,{time.time() * 1000:.0f},{now_ms[0]},{IX[s]},{b:g},{a:g}")
def trade(s, side, act, p, q, ms): n[1] += 1; w(f"t,{time.time() * 1000:.0f},{ms},{IX[s]},{side},{act[:1]},{p:g},{q:g}")
async def main():
    fd = Feed(best, trade); task = asyncio.create_task(fd.run()); t0 = time.time(); last = 0.
    while time.time() - t0 < HOURS * 3600:
        try:
            U = await asyncio.to_thread(T.fetch_ingame, get_json, time.time(), 14., VOL, TAGS)
            if FAM: U = [m for m in U if m["fam"] in FAM]
            U = sorted(U, key=lambda m: -float(m.get("vol") or 0))[:CAP]
            for m in U:
                if m["cid"] not in IX: IX[m["cid"]] = len(IX); names.append(f"m,{IX[m['cid']]},{m['slug']},{m['start']:.0f},{m['typ']},{m['fam']},{m['ev']}"); w(names[-1])
            fd.want({m["cid"]: tuple(m["tok"]) for m in U})
        except Exception as e: print(time.strftime("%H:%M:%S"), repr(e)[:200], flush=True)
        if time.time() - last > 600: last = time.time(); print(time.strftime("%H:%M:%S"), len(U), "markets", {k: sum(m["fam"] == k for m in U) for k in {m["fam"] for m in U}}, n, dict(fd.stats), "cpu", round(time.process_time()), flush=True); f and f.flush()
        await asyncio.sleep(60)
    fd.stop = True; await task
try: asyncio.run(main())
finally: f and f.close()
