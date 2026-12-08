"""Read-only sampler: Hyperliquid HIP-4 short price outcomes (books of both sides) + mids, every ~3 s.
Public info endpoint only; no keys, no orders. Usage: python3 -I hl_sampler.py OUT.jsonl MINUTES"""
import json, sys, time, urllib.request, datetime

OUT, MINUTES = sys.argv[1], float(sys.argv[2])
URL = "https://api.hyperliquid.xyz/info"


def post(b, t=10):
    r = urllib.request.Request(URL, data=json.dumps(b).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read())


def parse_time(s):
    return datetime.datetime.strptime(s, "%Y%m%d-%H%M").replace(tzinfo=datetime.timezone.utc).timestamp()


meta_at, outs = 0, []
end = time.time() + MINUTES * 60
with open(OUT, "a") as f:
    while time.time() < end:
        now = time.time()
        if now - meta_at > 60:
            try:
                js = post({"type": "outcomeMeta"})
                outs = []
                for o in js["outcomes"]:
                    n = o.get("name", "")
                    if "rice" not in n and o.get("name") != "Recurring":
                        continue
                    d = dict(p.split(":", 1) for p in o.get("description", "").split("|") if ":" in p)
                    t = d.get("time") or d.get("expiry")
                    if not t:
                        continue
                    exp = parse_time(t)
                    outs.append({"id": o["outcome"], "venue": o.get("venue"), "tpl": n, "desc": o.get("description"), "exp": exp})
                meta_at = now
            except Exception as e:
                f.write(json.dumps({"ts": now, "err": "meta " + str(e)}) + "\n")
        try:
            mids = post({"type": "allMids"})
            mids = {k: mids.get(k) for k in ("BTC", "ETH", "HYPE", "SOL")}
        except Exception as e:
            mids = {"err": str(e)}
        rec = {"ts": now, "mids": mids, "books": []}
        for o in outs:
            if not (now - 30 < o["exp"] < now + 20 * 60):
                continue
            for side in (0, 1):
                coin = f"#{10 * o['id'] + side}"
                try:
                    t0 = time.time()
                    b = post({"type": "l2Book", "coin": coin})
                    lv = b.get("levels", [[], []])
                    rec["books"].append({"coin": coin, "id": o["id"], "side": side, "venue": o["venue"], "desc": o["desc"], "exp": o["exp"],
                                         "bids": [(x["px"], x["sz"]) for x in lv[0][:6]], "asks": [(x["px"], x["sz"]) for x in lv[1][:6]],
                                         "bt": b.get("time"), "ms": round((time.time() - t0) * 1000)})
                except Exception as e:
                    rec["books"].append({"coin": coin, "err": str(e)})
        f.write(json.dumps(rec) + "\n")
        f.flush()
        time.sleep(max(0.5, 3 - (time.time() - now)))
