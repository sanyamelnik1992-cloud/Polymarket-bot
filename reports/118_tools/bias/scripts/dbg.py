import sys, json, time, urllib.request, urllib.parse, urllib.error
def raw(path, params, base="https://gamma-api.polymarket.com"):
    u = base + path + "?" + urllib.parse.urlencode(params, doseq=True)
    t = time.time()
    try:
        req = urllib.request.Request(u, headers={"User-Agent": "research-client"})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode())
            return ("ok", len(d) if isinstance(d, list) else str(d)[:100], round(time.time()-t,1))
    except urllib.error.HTTPError as e:
        return ("http", e.code, e.read().decode()[:200], round(time.time()-t,1))
    except Exception as e:
        return ("exc", repr(e)[:200], round(time.time()-t,1))
b = {"closed": "true", "limit": 100}
tests = {
 "base+order": dict(b, order="volume", ascending="false", end_date_min="2026-11-20T00:00:00Z"),
 "+end_date_max": dict(b, order="volume", ascending="false", end_date_min="2026-11-20T00:00:00Z", end_date_max="2026-11-21T00:00:00Z"),
 "+volume_min": dict(b, order="volume", ascending="false", end_date_min="2026-11-20T00:00:00Z", end_date_max="2026-11-21T00:00:00Z", volume_min=5000),
 "+offset0": dict(b, order="volume", ascending="false", end_date_min="2026-11-20T00:00:00Z", end_date_max="2026-11-21T00:00:00Z", volume_min=5000, offset=0),
 "limit20 full": dict(closed="true", limit=20, order="volume", ascending="false", end_date_min="2026-11-20T00:00:00Z", end_date_max="2026-11-21T00:00:00Z", volume_min=5000, offset=0),
 "no order": dict(b, end_date_min="2026-11-20T00:00:00Z", end_date_max="2026-11-21T00:00:00Z", volume_min=5000),
 "limit50": dict(closed="true", limit=50, order="volume", ascending="false", end_date_min="2026-11-20T00:00:00Z", end_date_max="2026-11-21T00:00:00Z"),
}
for k, p in tests.items():
    print(k, raw("/events", p)); time.sleep(0.5)
print("markets keyset probe", raw("/markets/keyset", {"limit": 3, "closed": "true"}))
