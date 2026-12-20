"""Gaps between Binance bookTicker updates per symbol on the bots' socket (public market data, no keys, no orders).
Usage: python -I bngap.py <seconds> [url]"""
import asyncio
import json
import sys
import time

import websockets

DUR = float(sys.argv[1])
URL = sys.argv[2] if len(sys.argv) > 2 else "wss://data-stream.binance.vision/stream"
SYMS = ["btcusdt", "ethusdt", "solusdt", "xrpusdt"]


async def main():
    rx = {s.upper(): [] for s in SYMS}
    px = {s.upper(): [] for s in SYMS}
    url = f"{URL}?streams=" + "/".join(f"{s}@bookTicker" for s in SYMS)
    t0 = time.time()
    async with websockets.connect(url, open_timeout=15, compression=None) as ws:
        while time.time() - t0 < DUR:
            msg = await asyncio.wait_for(ws.recv(), timeout=30)
            t = time.time() * 1000
            d = json.loads(msg)["data"]
            rx[d["s"]].append(t)
            px[d["s"]].append((d["b"], d["a"]))
    span = (time.time() - t0) * 1000
    for s, ts in rx.items():
        gaps = sorted((b - a for a, b in zip(ts[:-1], ts[1:])), reverse=True)
        stale = sum(g - 1500 for g in gaps if g > 1500)
        moves = sum(1 for a, b in zip(px[s][:-1], px[s][1:]) if a != b)
        print(f"{s}: {len(ts)} updates ({len(ts) / span * 1000:.1f}/s), price changes {moves}, max gap {gaps[0] if gaps else 0:.0f} ms, "
              f"gaps >1 s {sum(g > 1000 for g in gaps)}, >1.5 s {sum(g > 1500 for g in gaps)}, "
              f"time with last update >1.5 s old {100 * stale / span:.1f} %, top gaps {[round(g) for g in gaps[:6]]}")


asyncio.run(main())
