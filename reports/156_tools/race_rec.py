"""reports/156: one-off, read-only race recorder (public sockets only, no keys, no orders). For `minutes` it records
  - Binance spot bookTicker BTCUSDT (the bots' own endpoint): our receive time + mid, only when the mid changes;
  - Polymarket market channel of the CURRENT and NEXT BTC 5m windows: every last_trade_price (exchange ms + our receive ms) and the
    best bid / ask of both tokens after every book event.
Output: <out>/race.jsonl. Analysis: race_an.py. Usage (server, as pmbot, repo root): python -I reports/156_tools/race_rec.py <out_dir> 60"""
import asyncio, json, os, sys, time
sys.path.insert(0, os.getcwd())
import websockets
from pmbot.config import WS_CLOB_MARKET
from pmbot.gamma import fetch_event, parse_event, slug_for, window_start

OUT, MIN = sys.argv[1], float(sys.argv[2])
os.makedirs(OUT, exist_ok=True)
f = open(os.path.join(OUT, "race.jsonl"), "a", buffering=1 << 16)
END = time.time() + MIN * 60


def w(o):
    f.write(json.dumps(o, separators=(",", ":")) + "\n")


async def binance():
    last = None
    while time.time() < END:
        try:
            async with websockets.connect("wss://data-stream.binance.vision/ws/btcusdt@bookTicker", ping_interval=20,
                                          compression=None, max_queue=None) as ws:
                while time.time() < END:
                    m = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                    rx = time.time() * 1000
                    mid = (float(m["b"]) + float(m["a"])) / 2
                    if mid != last:
                        last = mid
                        w({"k": "bn", "rx": round(rx, 1), "mid": mid})
        except Exception as e:  # noqa: BLE001
            w({"k": "err", "src": "bn", "e": str(e)[:100], "rx": time.time() * 1000})
            await asyncio.sleep(1)


def tokens(start):
    m = parse_event(fetch_event(slug_for("btc", start)))
    return {m["token_up"]: (start, "U"), m["token_down"]: (start, "D")}


async def poly():
    while time.time() < END:
        ws0 = window_start(time.time())
        try:
            tok = {}
            for s in (ws0, ws0 + 300):
                try:
                    tok.update(await asyncio.to_thread(tokens, s))
                except Exception as e:  # noqa: BLE001
                    w({"k": "err", "src": "gamma", "e": str(e)[:100], "rx": time.time() * 1000})
            w({"k": "tok", "map": {t: list(v) for t, v in tok.items()}, "rx": time.time() * 1000})
            best = {}
            async with websockets.connect(WS_CLOB_MARKET, open_timeout=15, max_size=2**24, ping_interval=None,
                                          compression=None, max_queue=None) as ws:
                await ws.send(json.dumps({"assets_ids": sorted(tok), "type": "market"}))
                while time.time() < min(END, ws0 + 300.5):
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=5)
                    except asyncio.TimeoutError:
                        continue
                    rx = time.time() * 1000
                    msg = json.loads(raw)
                    for e in (msg if isinstance(msg, list) else [msg]):
                        t = e.get("event_type")
                        if t == "last_trade_price":
                            w({"k": "tr", "rx": round(rx, 1), "ts": int(e.get("timestamp") or 0), "a": e["asset_id"],
                               "s": e.get("side"), "p": float(e["price"]), "q": float(e["size"])})
                        elif t == "book":
                            b = [float(x["price"]) for x in e.get("bids", []) if float(x["size"]) > 0]
                            a = [float(x["price"]) for x in e.get("asks", []) if float(x["size"]) > 0]
                            best[e["asset_id"]] = (max(b) if b else None, min(a) if a else None)
                            w({"k": "bk", "rx": round(rx, 1), "a": e["asset_id"], "bb": best[e["asset_id"]][0], "ba": best[e["asset_id"]][1]})
                        elif t == "price_change":
                            for c in e.get("price_changes", []):
                                bb, ba = c.get("best_bid"), c.get("best_ask")
                                if bb is not None or ba is not None:
                                    cur = (float(bb) if bb else None, float(ba) if ba else None)
                                    if best.get(c["asset_id"]) != cur:
                                        best[c["asset_id"]] = cur
                                        w({"k": "bk", "rx": round(rx, 1), "a": c["asset_id"], "bb": cur[0], "ba": cur[1]})
        except Exception as e:  # noqa: BLE001
            w({"k": "err", "src": "pm", "e": str(e)[:100], "rx": time.time() * 1000})
            await asyncio.sleep(1)


async def main():
    await asyncio.gather(binance(), poly())
    f.flush()

asyncio.run(main())
