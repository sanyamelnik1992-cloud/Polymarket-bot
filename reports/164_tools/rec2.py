"""Night recorder, public data only, no orders: the raw market channel of the running hour's "above K" ladders (BTC + ETH, YES tokens; the next hour's from 10 min before) and
every change of the Binance mid (bookTicker), with one receive clock. Lines: "<t> W <raw>" and "<t> B <coin> <bid> <ask>". usage: rec2.py REPO OUTDIR UNTIL_UNIX"""
import asyncio
import gzip
import json
import os
import shutil
import sys
import time
import urllib.request
REPO, OUT, UNTIL = sys.argv[1], sys.argv[2], float(sys.argv[3])
sys.path.insert(0, REPO)
import websockets  # noqa: E402
from pmbot.bot.hours import hour_slug  # noqa: E402
UA = "Mozilla/5.0 (compatible; research-script)"
meta, F, n = {}, {}, {"w": 0, "b": 0, "err": 0}


def out(line):
    h = time.strftime("%Y%m%d%H", time.gmtime())
    if F.get("h") != h:
        if F.get("f"):
            F["f"].close()
        F.update(h=h, f=open(f"{OUT}/raw-{h}.txt", "a", buffering=1 << 20))
    F["f"].write(line)


def fetch(end):
    for a in ("btc", "eth"):
        if (a, end) in meta:
            continue
        u = f"https://gamma-api.polymarket.com/events?slug={hour_slug(a, end)}"
        try:
            e = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=15))
        except Exception as x:  # noqa: BLE001
            n["err"] += 1
            print("ERR meta", type(x).__name__, flush=True)
            continue
        r = []
        for m in (e[0].get("markets") if e else []) or []:
            try:
                tk, K = json.loads(m["clobTokenIds"]), float(m["groupItemTitle"].replace(",", "").replace("$", ""))
            except (KeyError, ValueError):
                continue
            r.append(dict(t=tk[0], no=tk[1], coin=a, K=K, E=end))
        if r:
            meta[a, end] = r
            with open(f"{OUT}/meta.jsonl", "a") as f:
                f.writelines(json.dumps(x) + "\n" for x in r)


async def clob():
    while time.time() < UNTIL:
        now = time.time()
        E = (int(now) // 3600 + 1) * 3600
        ends = [E] + ([E + 3600] if E - now < 600 else [])
        for e in ends:
            await asyncio.to_thread(fetch, e)
        T = [x["t"] for a in ("btc", "eth") for e in ends for x in meta.get((a, e), [])]
        if not T:
            await asyncio.sleep(5)
            continue
        stop = E + 2 if len(ends) == 2 else E - 598                    # reconnect with the next hour's ladder 10 min before the end
        try:
            async with websockets.connect("wss://ws-subscriptions-clob.polymarket.com/ws/market", ping_interval=None, max_size=2 ** 24, user_agent_header=UA) as w:
                await w.send(json.dumps({"assets_ids": T, "type": "market"}))
                lp = time.time()
                print(time.strftime("%H:%M:%S", time.gmtime()), "subscribed", len(T), dict(n), flush=True)
                while time.time() < min(UNTIL, stop):
                    try:
                        m = await asyncio.wait_for(w.recv(), 5)
                    except asyncio.TimeoutError:
                        m = None
                    if m and m != "PONG":
                        out(f"{time.time():.4f} W {m}\n")
                        n["w"] += 1
                    if time.time() - lp > 9:
                        await w.send("PING")
                        lp = time.time()
        except Exception as x:  # noqa: BLE001
            n["err"] += 1
            print("ERR clob", type(x).__name__, str(x)[:100], flush=True)
            await asyncio.sleep(1)


async def binance():
    last = {}
    while time.time() < UNTIL:
        try:
            async with websockets.connect("wss://data-stream.binance.vision/stream?streams=btcusdt@bookTicker/ethusdt@bookTicker", max_size=2 ** 20, compression=None, user_agent_header=UA) as w:
                async for m in w:
                    d = json.loads(m)["data"]
                    c, v = d["s"][:3].lower(), (d["b"], d["a"])
                    if last.get(c) != v:
                        last[c] = v
                        out(f"{time.time():.4f} B {c} {float(v[0])} {float(v[1])}\n")
                        n["b"] += 1
                    if time.time() > UNTIL:
                        return
        except Exception as x:  # noqa: BLE001
            n["err"] += 1
            print("ERR bn", type(x).__name__, str(x)[:100], flush=True)
            await asyncio.sleep(1)


async def zipper():
    while time.time() < UNTIL:
        h = time.strftime("%Y%m%d%H", time.gmtime())
        for f in os.listdir(OUT):
            if f.startswith("raw-") and f.endswith(".txt") and h not in f and F.get("h") != f[4:14]:
                p = f"{OUT}/{f}"

                def z(p=p):
                    with open(p, "rb") as a, gzip.open(p + ".gz.tmp", "wb", 4) as b:
                        shutil.copyfileobj(a, b)
                    os.replace(p + ".gz.tmp", p + ".gz")
                    os.remove(p)
                await asyncio.to_thread(z)
        await asyncio.sleep(60)


async def main():
    ts = [asyncio.create_task(x()) for x in (clob, binance, zipper)]
    await asyncio.sleep(max(0, UNTIL - time.time()) + 3)
    for t in ts:
        t.cancel()
    if F.get("f"):
        F["f"].close()
    print("end", n, flush=True)
asyncio.run(main())
