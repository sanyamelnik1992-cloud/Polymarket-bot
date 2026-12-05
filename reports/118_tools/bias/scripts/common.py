import json, os, time, urllib.request, urllib.parse, urllib.error, threading, gzip
BASE = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias"
SCRIPTS = BASE + "/scripts"
GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
_last = [0.0]
_lock = threading.Lock()
MIN_GAP = 0.23  # global limiter, ~4.3 req/s across all threads
def _wait():
    with _lock:
        dt = time.time() - _last[0]
        if dt < MIN_GAP:
            time.sleep(MIN_GAP - dt)
        _last[0] = time.time()
def get_json(url, params=None, retries=4, timeout=60):
    if params:
        url = url + "?" + urllib.parse.urlencode(params, doseq=True)
    for k in range(retries):
        _wait()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "research-client", "Accept": "application/json", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(6 * (k + 1)); continue
            if e.code in (400, 404, 406, 422):
                return {"_error": e.code, "_body": e.read().decode()[:300]}
            time.sleep(2 * (k + 1))
        except Exception as e:
            time.sleep(2 * (k + 1))
    return {"_error": "failed", "_url": url[:200]}
