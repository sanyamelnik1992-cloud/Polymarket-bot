"""Read-only recorder of short crypto Up/Down books on Hyperliquid HIP-4 and OKX Event Contracts (8 Dec 2026, report 124).

Public endpoints only: no keys, no orders. Writes one gzip JSONL file per UTC hour to OUT_DIR.
Fast cadence (~1-2 s) for markets with <= FAST_S seconds left, slow (~30 s) otherwise.
HL books are mirrored (Yes ask = 1 - No bid), so only side 0 (Yes) is read.
Usage: python3 -I xvenue_rec.py OUT_DIR HOURS
"""
import datetime
import gzip
import http.client
import json
import os
import sys
import threading
import time

OUT_DIR, HOURS = sys.argv[1], float(sys.argv[2])
FAST_S, SLOW_EVERY, HORIZON_S, AFTER_S = 360, 30, 1200, 90
END = time.time() + HOURS * 3600
os.makedirs(OUT_DIR, exist_ok=True)
lock = threading.Lock()
_files = {}


def write(rec):
    rec["t"] = round(time.time(), 3)
    hour = time.strftime("%Y%m%d-%H", time.gmtime(rec["t"]))
    with lock:
        f = _files.get(hour)
        if f is None:
            for k in list(_files):
                _files.pop(k).close()
            f = _files[hour] = gzip.open(os.path.join(OUT_DIR, hour + ".jsonl.gz"), "at")
        f.write(json.dumps(rec, separators=(",", ":")) + "\n")
        f.flush()


class Conn:
    def __init__(self, host):
        self.host, self.c = host, None

    def req(self, method, path, body=None):
        for attempt in (1, 2):
            try:
                if self.c is None:
                    self.c = http.client.HTTPSConnection(self.host, timeout=10)
                t0 = time.time()
                self.c.request(method, path, body=json.dumps(body) if body is not None else None,
                               headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
                r = self.c.getresponse()
                data = r.read()
                if r.status != 200:
                    raise RuntimeError("HTTP %d %s" % (r.status, data[:120]))
                return json.loads(data), round((time.time() - t0) * 1000)
            except Exception:
                try:
                    self.c.close()
                except Exception:
                    pass
                self.c = None
                if attempt == 2:
                    raise


def hl_time(s):
    return datetime.datetime.strptime(s, "%Y%m%d-%H%M").replace(tzinfo=datetime.timezone.utc).timestamp()


CRYPTO_KEYS = ("perp:BTC|", "perp:ETH|", "perp:HYPE|", "perp:SOL|", "instrument:BTC/USD", "instrument:ETH/USD")


def hl_loop():
    c = Conn("api.hyperliquid.xyz")
    markets, meta_at, slow_at, ctx_at = [], 0, {}, 0
    while time.time() < END:
        now = time.time()
        try:
            if now - meta_at > 60:
                js, _ = c.req("POST", "/info", {"type": "outcomeMeta"})
                markets = []
                for o in js["outcomes"]:
                    d = dict(p.split(":", 1) for p in o.get("description", "").split("|") if ":" in p)
                    if o.get("venue") not in ("out", "fox") or "rice" not in o.get("name", ""):
                        continue
                    if not any(k in o.get("description", "") for k in CRYPTO_KEYS):
                        continue
                    t = d.get("time")
                    if not t:
                        continue
                    markets.append({"id": o["outcome"], "venue": o.get("venue"), "tpl": o.get("name"), "desc": o["description"], "exp": hl_time(t)})
                meta_at = now
                write({"v": "hl", "k": "meta", "m": markets})
            mids, ms = c.req("POST", "/info", {"type": "allMids"})
            write({"v": "hl", "k": "mids", "ms": ms, "d": {a: mids.get(a) for a in ("BTC", "ETH", "HYPE", "SOL")}})
            near = [m for m in markets if -30 < m["exp"] - now < 150]
            if near and now - ctx_at > 4.5:
                js, ms = c.req("POST", "/info", {"type": "metaAndAssetCtxs"})
                names = [u["name"] for u in js[0]["universe"]]
                ctx = {}
                for a in ("BTC", "ETH", "HYPE", "SOL"):
                    if a in names:
                        x = js[1][names.index(a)]
                        ctx[a] = [x.get("markPx"), x.get("oraclePx"), x.get("midPx")]
                write({"v": "hl", "k": "mark", "ms": ms, "d": ctx})
                ctx_at = now
            for m in markets:
                left = m["exp"] - now
                if not (-AFTER_S < left < HORIZON_S):
                    continue
                if left >= FAST_S and now - slow_at.get(m["id"], 0) < SLOW_EVERY:
                    continue
                b, ms = c.req("POST", "/info", {"type": "l2Book", "coin": "#%d" % (10 * m["id"])})
                lv = b.get("levels", [[], []])
                write({"v": "hl", "k": "book", "id": m["id"], "exp": m["exp"], "ms": ms, "bt": b.get("time"),
                       "b": [(x["px"], x["sz"]) for x in lv[0][:8]], "a": [(x["px"], x["sz"]) for x in lv[1][:8]]})
                slow_at[m["id"]] = now
        except Exception as e:
            write({"v": "hl", "k": "err", "e": str(e)[:200]})
            time.sleep(5)
        time.sleep(max(0.3, 1.5 - (time.time() - now)))


OKX_SERIES = ["BTC-UPDOWN-5MIN", "ETH-UPDOWN-5MIN", "SOL-UPDOWN-5MIN", "BTC-UPDOWN-15MIN", "ETH-UPDOWN-15MIN", "SOL-UPDOWN-15MIN"]


def okx_loop():
    c = Conn("www.okx.com")
    inst, inst_at, slow_at, trades_at = [], 0, {}, {}
    while time.time() < END:
        now = time.time()
        try:
            if now - inst_at > 60:
                inst = []
                for s in OKX_SERIES:
                    js, _ = c.req("GET", "/api/v5/public/instruments?instType=EVENTS&seriesId=" + s)
                    for i in js.get("data", []):
                        inst.append({"id": i["instId"], "s": s, "exp": int(i["expTime"]) / 1000, "stk": i.get("stk"), "state": i.get("state")})
                inst_at = now
                write({"v": "okx", "k": "inst", "m": inst})
            idx = {}
            for a in ("BTC", "ETH", "SOL"):
                js, ms = c.req("GET", "/api/v5/market/index-tickers?instId=%s-USDT" % a)
                d = js.get("data") or [{}]
                idx[a] = [d[0].get("idxPx"), d[0].get("ts")]
            write({"v": "okx", "k": "idx", "ms": ms, "d": idx})
            for i in inst:
                left = i["exp"] - now
                if not (-AFTER_S < left < HORIZON_S):
                    continue
                if left >= FAST_S and now - slow_at.get(i["id"], 0) < SLOW_EVERY:
                    continue
                js, ms = c.req("GET", "/api/v5/market/books?sz=10&instId=" + i["id"])
                d = (js.get("data") or [{}])[0]
                write({"v": "okx", "k": "book", "id": i["id"], "exp": i["exp"], "stk": i["stk"], "ms": ms, "bt": d.get("ts"),
                       "b": [x[:2] for x in d.get("bids", [])], "a": [x[:2] for x in d.get("asks", [])]})
                slow_at[i["id"]] = now
                if now - trades_at.get(i["id"], 0) > (10 if left < FAST_S else 120):
                    js, _ = c.req("GET", "/api/v5/market/trades?limit=100&instId=" + i["id"])
                    write({"v": "okx", "k": "trades", "id": i["id"], "d": [[x["px"], x["sz"], x["side"], x["ts"]] for x in js.get("data", [])]})
                    trades_at[i["id"]] = now
        except Exception as e:
            write({"v": "okx", "k": "err", "e": str(e)[:200]})
            time.sleep(2)
        time.sleep(max(0.2, 1.0 - (time.time() - now)))


th = [threading.Thread(target=hl_loop, daemon=True), threading.Thread(target=okx_loop, daemon=True)]
for t in th:
    t.start()
while time.time() < END and any(t.is_alive() for t in th):
    time.sleep(5)
with lock:
    for f in _files.values():
        f.close()
