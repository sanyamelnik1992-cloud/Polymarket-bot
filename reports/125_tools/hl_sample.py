"""Read-only sampler of Hyperliquid HIP-4 crypto outcome books (public info API)."""
import datetime, json, os, ssl, sys, time, urllib.request

URL = "https://api.hyperliquid.xyz/info"
CTX = ssl.create_default_context(cafile=os.environ.get("HL_CA"))  # HL_CA: optional CA bundle (proxy)
OUT = sys.argv[1]
UNTIL = time.time() + float(sys.argv[2]) * 60


def post(body):
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10, context=CTX) as r:
        return json.loads(r.read())


def markets():
    js = post({"type": "outcomeMeta"})
    now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
    out = {}
    for o in js["outcomes"]:
        if o.get("venue") not in ("out", "fox"):
            continue
        kv = dict(p.split(":", 1) for p in (o.get("description") or "").split("|") if ":" in p)
        und = kv.get("perp") or kv.get("instrument")
        if und not in ("BTC", "ETH", "HYPE", "BTC/USD", "ETH/USD"):
            continue
        if not kv.get("time"):
            continue
        tt = datetime.datetime.strptime(kv["time"], "%Y%m%d-%H%M")
        dt = (tt - now).total_seconds()
        if -90 <= dt <= 20 * 60:
            out[o["outcome"]] = dict(venue=o["venue"], und=und, desc=kv.get("priceDescription"),
                                     sec=kv.get("seconds"), k=kv.get("threshold"), end=kv["time"])
    return out


def top(book, n=3):
    lv = book.get("levels") or [[], []]
    return [[(x["px"], x["sz"]) for x in lv[0][:n]], [(x["px"], x["sz"]) for x in lv[1][:n]]]


mk, mk_t = {}, 0
with open(OUT, "a") as f:
    while time.time() < UNTIL:
        t0 = time.time()
        try:
            if t0 - mk_t > 60:
                new = markets()
                for k, v in new.items():
                    if k not in mk:
                        f.write(json.dumps({"t": t0, "market": k, **v}) + "\n")
                mk, mk_t = new, t0
            mids = post({"type": "allMids"})
            rec = {"t": t0, "mid": {c: mids.get(c) for c in ("BTC", "ETH", "HYPE")}, "books": {}}
            for oid in mk:
                for side in (0, 1):
                    b = post({"type": "l2Book", "coin": f"#{10 * oid + side}"})
                    rec["books"][f"{oid}.{side}"] = top(b)
            rec["dt"] = round(time.time() - t0, 2)
            f.write(json.dumps(rec) + "\n")
            f.flush()
        except Exception as e:  # keep sampling
            f.write(json.dumps({"t": t0, "err": repr(e)[:200]}) + "\n")
            f.flush()
        time.sleep(max(0.0, 2.5 - (time.time() - t0)))
