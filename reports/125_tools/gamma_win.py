import json, urllib.request, gzip, time, sys
keys = json.load(open(sys.argv[1]))
out = {}
for k in keys:
    coin, ts = k.split("-")
    url = f"https://gamma-api.polymarket.com/events?slug={coin}-updown-15m-{ts}"
    req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip", "User-Agent": "research-client"})
    for a in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                b = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    b = gzip.decompress(b)
            ev = json.loads(b)
            m = ev[0]["markets"][0]
            op = json.loads(m["outcomePrices"]); oc = json.loads(m["outcomes"])
            if max(map(float, op)) > 0.99:
                out[k] = oc[[float(x) for x in op].index(max(map(float, op)))][0]
            break
        except Exception as e:
            time.sleep(1)
    time.sleep(0.15)
json.dump(out, open(sys.argv[2], "w"))
print(len(keys), "asked,", len(out), "resolved")
