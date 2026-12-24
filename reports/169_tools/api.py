"""Shared polite HTTP helper: gzip, retries, a global rate limit per process."""
import gzip, io, json, threading, time, urllib.error, urllib.parse, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-script)", "Accept-Encoding": "gzip", "Accept": "application/json"}
_lock, _next = threading.Lock(), [0.0]
RATE = [12.0]          # requests a second, all threads of this process
ERR = [0]


def _wait():
    with _lock:
        now = time.time()
        t = max(now, _next[0])
        _next[0] = t + 1.0 / RATE[0]
    if t > now:
        time.sleep(t - now)


def get(url, params=None, tries=6, timeout=60, quiet=False):
    if params:
        url = url + "?" + urllib.parse.urlencode(params, doseq=True)
    e = None
    for k in range(tries):
        _wait()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                b = r.read()
            return json.loads(gzip.GzipFile(fileobj=io.BytesIO(b)).read() if b[:2] == b"\x1f\x8b" else b)
        except urllib.error.HTTPError as x:
            e = x
            if x.code in (400, 404, 406, 422):
                return {"_error": x.code, "_body": x.read()[:300].decode("utf8", "replace")}
            time.sleep(min(30, 2.0 * 2 ** k))
        except Exception as x:  # noqa: BLE001
            e = x
            time.sleep(min(30, 1.2 * 2 ** k))
    ERR[0] += 1
    if not quiet:
        print("ERR", url[:160], repr(e)[:120], flush=True)
    return {"_error": "failed", "_body": repr(e)[:200]}
