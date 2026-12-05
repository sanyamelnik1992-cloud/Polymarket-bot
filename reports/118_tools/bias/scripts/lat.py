import sys, json, time, urllib.request, urllib.parse, urllib.error, gzip
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
BASE = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias"
toks = []
for i, l in enumerate(open(BASE + "/data/markets.jsonl")):
    if i % 40000 == 0:
        m = json.loads(l); toks.append((m["id"], json.loads(m["clobTokenIds"])[0], m["endDate"]))
    if len(toks) >= 8: break
for mid, tok, ed in toks:
    for params in ({"market": tok, "interval": "max", "fidelity": 720},):
        u = "https://clob.polymarket.com/prices-history?" + urllib.parse.urlencode(params)
        t = time.time()
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "research-client", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read(); code = r.status; hdr = r.headers.get("Content-Encoding")
            print(mid, ed, "status", code, "bytes", len(raw), "enc", hdr, "sec", round(time.time() - t, 2))
        except urllib.error.HTTPError as e:
            print(mid, "HTTP", e.code, e.read()[:150], round(time.time() - t, 2), dict(e.headers).get("Retry-After"))
        except Exception as e:
            print(mid, "EXC", repr(e)[:100], round(time.time() - t, 2))
        time.sleep(0.5)
