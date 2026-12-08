"""Read-only probe of other prediction venues from the server (public endpoints only, no keys, no orders)."""
import json, time, urllib.request, urllib.error, gzip, sys

UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Accept-Encoding": "gzip"}


def http(url, body=None, t=15):
    data = None
    h = dict(UA)
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=t) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            return r.status, raw, (time.time() - t0) * 1000
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
        return e.code, raw, (time.time() - t0) * 1000
    except Exception as e:
        return None, str(e).encode(), (time.time() - t0) * 1000


def show(name, st, raw, ms, n=600):
    print(f"\n=== {name}: status {st}, {ms:.0f} ms, {len(raw)} bytes")
    print(raw[:n].decode("utf-8", "replace"))


which = sys.argv[1] if len(sys.argv) > 1 else "all"

if which in ("all", "hl"):
    st, raw, ms = http("https://api.hyperliquid.xyz/info", {"type": "outcomeMeta"})
    show("hyperliquid outcomeMeta", st, raw, ms, 300)
    try:
        js = json.loads(raw)
        outs = js.get("outcomes", js) if isinstance(js, dict) else js
        print("keys:", list(js.keys()) if isinstance(js, dict) else type(js))
        print("n outcomes:", len(outs))
        per = {}
        for o in outs:
            d = o.get("description", "")
            parts = dict(p.split(":", 1) for p in d.split("|") if ":" in p)
            key = (parts.get("class"), parts.get("underlying"), parts.get("period"))
            per.setdefault(key, []).append((o.get("outcome"), d, o.get("name"), [s.get("name") for s in o.get("sideSpecs", [])]))
        for k, v in sorted(per.items(), key=lambda kv: str(kv[0])):
            print(k, len(v), "e.g.", v[0])
        # books of the 15m ones
        now = time.time()
        for k, v in per.items():
            if k[2] == "15m":
                for oid, d, nm, sides in v[:3]:
                    for side in (0, 1):
                        coin = f"#{10 * oid + side}"
                        st2, raw2, ms2 = http("https://api.hyperliquid.xyz/info", {"type": "l2Book", "coin": coin})
                        try:
                            b = json.loads(raw2)
                            lv = b.get("levels", [[], []])
                            bids = [(x["px"], x["sz"]) for x in lv[0][:4]]
                            asks = [(x["px"], x["sz"]) for x in lv[1][:4]]
                            print(f"  {coin} {d} side{side}={sides[side] if side < len(sides) else '?'} bids {bids} asks {asks} ({ms2:.0f} ms)")
                        except Exception as e:
                            print("  book err", coin, st2, raw2[:200])
    except Exception as e:
        print("parse error", e)

if which in ("all", "lim"):
    tot = []
    for page in (1, 2, 3, 4, 5, 6):
        st, raw, ms = http(f"https://api.limitless.exchange/markets/active?limit=25&page={page}")
        if page == 1:
            show("limitless markets/active p1", st, raw, ms, 300)
        try:
            js = json.loads(raw)
            data = js.get("data", js) if isinstance(js, dict) else js
            if not data:
                break
            tot += data
        except Exception as e:
            print("parse", e)
            break
    print("limitless active markets:", len(tot))
    import collections
    c = collections.Counter()
    for m in tot:
        title = m.get("title", "")
        vol = m.get("volumeFormatted") or m.get("volume")
        c[(("5 min" in title or "5m" in title.lower()), ("15" in title))] += 1
    for m in tot[:200]:
        t = m.get("title", "")
        if any(s in t for s in ("Up or Down", "up or down", "UP or DOWN", "Above", "above")):
            print("  ", t[:80], "| vol", m.get("volumeFormatted", m.get("volume")), "| slug", m.get("slug"), "| exp", m.get("expirationDate") or m.get("deadline"))

if which in ("all", "gem"):
    st, raw, ms = http("https://api.gemini.com/v1/prediction-markets/events")
    show("gemini prediction-markets/events", st, raw, ms, 800)

if which in ("all", "okx"):
    for it in ("EVENTS", "EVENT", "EVT"):
        st, raw, ms = http(f"https://www.okx.com/api/v5/public/instruments?instType={it}")
        show(f"okx instruments {it}", st, raw, ms, 400)

if which in ("all", "pf"):
    for u in ("https://api.predict.fun/v1/markets?first=5", "https://api.predict.fun/v1/categories?first=5", "https://api.predict.fun/docs"):
        st, raw, ms = http(u)
        show(f"predict.fun {u}", st, raw, ms, 400)

if which in ("all", "op"):
    st, raw, ms = http("https://openapi.opinion.trade/openapi/market?limit=20&page=1&status=activated")
    show("opinion markets", st, raw, ms, 600)
