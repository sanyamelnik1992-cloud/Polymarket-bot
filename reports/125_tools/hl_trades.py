"""Poll public recentTrades of the tracked HL outcome coins and keep every trade once (by tid)."""
import json, os, ssl, sys, time, urllib.request

URL = "https://api.hyperliquid.xyz/info"
CTX = ssl.create_default_context(cafile=os.environ.get("HL_CA"))  # HL_CA: optional CA bundle (proxy)
OUT, UNTIL, SAMPLES = sys.argv[1], time.time() + float(sys.argv[2]) * 60, sys.argv[3]


def post(body):
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10, context=CTX) as r:
        return json.loads(r.read())


seen = set()
with open(OUT, "a") as f:
    while time.time() < UNTIL:
        t0 = time.time()
        ids = set()
        for line in open(SAMPLES):
            if '"market"' in line:
                ids.add(json.loads(line)["market"])
        for oid in sorted(ids):
            for side in (0, 1):
                try:
                    tr = post({"type": "recentTrades", "coin": f"#{10 * oid + side}"})
                except Exception:
                    continue
                for t in tr:
                    key = (side, t.get("tid"))
                    if key in seen:
                        continue
                    seen.add(key)
                    f.write(json.dumps({"oid": oid, "side": side, "time": t["time"], "px": t["px"], "sz": t["sz"], "dir": t["side"], "tid": t.get("tid")}) + "\n")
        f.flush()
        time.sleep(max(0.0, 6 - (time.time() - t0)))
