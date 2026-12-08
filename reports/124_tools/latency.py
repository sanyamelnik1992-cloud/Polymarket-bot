"""Keep-alive request timing from the server to venue APIs (public read-only calls)."""
import http.client, json, time, ssl


def timed(host, method, path, body=None, n=8):
    ctx = ssl.create_default_context()
    c = http.client.HTTPSConnection(host, timeout=10, context=ctx)
    hdr = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
    out = []
    for i in range(n):
        t0 = time.perf_counter()
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=hdr)
        r = c.getresponse()
        data = r.read()
        out.append((time.perf_counter() - t0) * 1000)
    c.close()
    warm = sorted(out[1:])
    return out[0], warm[len(warm) // 2], warm[-1], data[:120]


meta = json.loads(timed("api.hyperliquid.xyz", "POST", "/info", {"type": "outcomeMeta"}, n=1)[3] and "{}") if False else None
c = http.client.HTTPSConnection("api.hyperliquid.xyz", timeout=15)
c.request("POST", "/info", body=json.dumps({"type": "outcomeMeta"}), headers={"Content-Type": "application/json"})
js = json.loads(c.getresponse().read())
coin = None
for o in js["outcomes"]:
    if o.get("venue") == "out" and "perp:BTC" in o.get("description", "") and "seconds:60" in o.get("description", ""):
        coin = "#%d" % (10 * o["outcome"])
        print("HL BTC 15m outcome:", o["outcome"], o["description"])
        break
for name, host, method, path, body in [
    ("hyperliquid l2Book", "api.hyperliquid.xyz", "POST", "/info", {"type": "l2Book", "coin": coin or "BTC"}),
    ("hyperliquid allMids", "api.hyperliquid.xyz", "POST", "/info", {"type": "allMids"}),
    ("okx time", "www.okx.com", "GET", "/api/v5/public/time", None),
    ("okx book", "www.okx.com", "GET", "/api/v5/market/books?instId=BTC-USDT&sz=5", None),
    ("polymarket clob time", "clob.polymarket.com", "GET", "/time", None),
    ("gemini events", "api.gemini.com", "GET", "/v1/symbols", None),
]:
    try:
        first, med, worst, data = timed(host, method, path, body)
        print("%-22s first %4.0f ms | warm median %4.0f ms | warm max %4.0f ms" % (name, first, med, worst))
    except Exception as e:
        print(name, "error", e)
