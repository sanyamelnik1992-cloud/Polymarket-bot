"""polite cached GET helper (stdlib only). <=5 req/s globally, file cache by url hash."""
import json, time, urllib.request, urllib.error, hashlib, os, threading
UA = "research-client/1.0"
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
_lock = threading.Lock(); _last = [0.0]
GAP_ENV = float(os.environ.get('GAP', '0.22'))
def get(url, cache=True, tries=4, gap=None):
    gap = GAP_ENV if gap is None else gap
    h = os.path.join(CACHE, hashlib.md5(url.encode()).hexdigest() + ".json")
    if cache and os.path.exists(h):
        try: return json.load(open(h))
        except Exception: pass
    for k in range(tries):
        with _lock:
            dt = time.time() - _last[0]
            if dt < gap: time.sleep(gap - dt)
            _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.load(r)
            if cache: json.dump(d, open(h, "w"))
            return d
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                time.sleep(min(float(e.headers.get("Retry-After") or 2), 10) + 0.5); continue
            if e.code in (400, 404): return {"_err": e.code}
            time.sleep(1)
        except Exception:
            time.sleep(1)
    return None
