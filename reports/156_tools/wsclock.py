"""One-off, read-only: public Polymarket market WS for the current BTC 5m window, 90 s. Prints rx - exchange timestamp (ms)
by event type, so we know whether the exchange's trade time can be compared with our own clock (the honest paper does that)."""
import asyncio, json, time, statistics, sys
import websockets
sys.path.insert(0, "/home/pmbot/Polymarket-bot")
from pmbot.config import WS_CLOB_MARKET
from pmbot.gamma import fetch_event, parse_event, slug_for, window_start

async def main():
    st = window_start(time.time())
    ev = fetch_event(slug_for("btc", st))
    m = parse_event(ev)
    toks = [m["token_up"], m["token_down"]] if isinstance(m, dict) else [m.token_up, m.token_down]
    if toks is None:
        print("parse:", type(m), m if not isinstance(m, dict) else list(m)[:10]); return
    d = {}
    t_end = time.time() + 90
    async with websockets.connect(WS_CLOB_MARKET, open_timeout=15, max_size=2**24, ping_interval=None, compression=None) as ws:
        await ws.send(json.dumps({"assets_ids": toks, "type": "market"}))
        while time.time() < t_end:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=5)
            except asyncio.TimeoutError:
                continue
            rx = time.time() * 1000
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            for e in (msg if isinstance(msg, list) else [msg]):
                ts = e.get("timestamp")
                if ts is None:
                    continue
                d.setdefault(e.get("event_type"), []).append(rx - float(ts))
    for k, v in d.items():
        v.sort()
        q = lambda p: round(v[min(len(v) - 1, int(p * len(v)))], 1)
        print(f"{k:18s} n={len(v):5d}  p5 {q(0.05)}  p25 {q(0.25)}  med {q(0.5)}  p75 {q(0.75)}  p95 {q(0.95)}  min {round(v[0],1)}")
asyncio.run(main())
