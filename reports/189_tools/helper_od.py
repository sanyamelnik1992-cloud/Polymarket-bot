"""tiny OpenDota client: cached, counted (free tier: 60 a minute, 2000 a day), generic User-Agent."""
import json, os, time, hashlib, urllib.parse, httpx
B = "https://api.opendota.com/api"; D = "/tmp/claude-0/s/591621585521/scratchpad/night/agents/esports/dl/od/"; os.makedirs(D, exist_ok=True)
C = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=120)
LOG = D + "_calls.log"
def calls_today():
    d = time.strftime("%Y-%m-%d", time.gmtime())
    try: return sum(l.startswith(d) for l in open(LOG))
    except FileNotFoundError: return 0
def get(path, cache=True, tries=4, **p):
    k = path + "?" + urllib.parse.urlencode(sorted(p.items())); f = D + hashlib.md5(k.encode()).hexdigest() + ".json"
    if cache and os.path.exists(f): return json.load(open(f))
    for n in range(tries):
        if calls_today() > 1900: raise SystemExit("daily limit guard")
        t = time.time(); r = C.get(B + path, params=p or None)
        open(LOG, "a").write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(t))} {r.status_code} {len(r.content)} {time.time()-t:.1f}s {k[:150]!r} left {r.headers.get('x-rate-limit-remaining-minute')} / {r.headers.get('x-rate-limit-remaining-day')}\n")
        if r.status_code == 200:
            d = r.json()
            if cache: open(f + ".tmp", "w").write(json.dumps(d)); os.replace(f + ".tmp", f)
            time.sleep(1.05); return d
        print("status", r.status_code, r.text[:200]); time.sleep(5 * (n + 1))
    return None
def sql(q, cache=True): return get("/explorer", cache=cache, sql=q)
