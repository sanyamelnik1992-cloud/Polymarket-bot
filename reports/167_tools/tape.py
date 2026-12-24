"""Public tape of the last LAST_S seconds of Up/Down windows -> OUT.json: slug -> {"w": "Up"/"Down", "r": [[ts, side B/S, outcome U/D, size, price, buyer no.]]}.

  python -I tape.py SLUGS.txt OUT.json [LAST_S]         SLUGS = one slug a line (btc-updown-15m-1797465600)

Resumable. Takers only; buyers are running numbers, no address is written. The time stamps are on-chain: 2-3 s after the match (0-7 s)."""
import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
LIST, OUT = sys.argv[1:3]
LAST = int(sys.argv[3]) if len(sys.argv) > 3 else 130
DUR = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400}
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-script)"}
who, lk, err = {}, threading.Lock(), [0]


def get(u):
    for k in range(7):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40))
        except Exception:  # noqa: BLE001
            time.sleep(min(20, 1.5 * 2 ** k))
    err[0] += 1
    return None


def wid(w):
    with lk:
        return who.setdefault(w, len(who))


slugs = open(LIST).read().split()
have = json.load(open(OUT)) if os.path.exists(OUT) else {}
todo = [s for s in slugs if s not in have]
print("windows", len(slugs), "todo", len(todo), flush=True)


def meta(chunk):
    j = get("https://gamma-api.polymarket.com/events?limit=50&" + "&".join("slug=" + s for s in chunk))
    out = {}
    for e in j or []:
        m = (e.get("markets") or [None])[0]
        if not m or not m.get("closed"):
            continue
        o, p = json.loads(m["outcomes"]), [float(x) for x in json.loads(m["outcomePrices"])]
        if sorted(p) == [0.0, 1.0]:
            md = e.get("eventMetadata") or {}
            out[e["slug"]] = (m["conditionId"], o[p.index(1.0)], md.get("priceToBeat"), md.get("finalPrice"))
    return out


def one(x):
    slug, (cid, win, k0, k1) = x
    end = int(slug.rsplit("-", 1)[1]) + DUR[slug.split("-")[2]]
    rows, cur = [], None
    for _ in range(40):
        j = get(f"https://data-api.polymarket.com/v2/trades?condition={cid}&limit=500&taker_only=true" + (f"&cursor={urllib.parse.quote(cur)}" if cur else ""))
        if j is None:
            return slug, None
        d = j.get("data") or []
        rows += [[int(q["timestamp"]), q["side"][0], q["outcome"][0], float(q["size"]), float(q["price"]), wid(q["proxy_wallet"])] for q in d]
        pg = j.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur or int(d[-1]["timestamp"]) < end - LAST:
            break
    return slug, {"w": win, "k": k0, "f": k1, "r": [r for r in rows if r[0] >= end - LAST]}


t0 = time.time()
with ThreadPoolExecutor(16) as ex:
    M = {}
    for i, o in enumerate(ex.map(meta, [todo[i:i + 20] for i in range(0, len(todo), 20)])):
        M.update(o)
json.dump(M, open(OUT + ".meta.json", "w"))
print("markets", len(M), "with a strike", sum(v[2] is not None for v in M.values()), round(time.time() - t0), "s errors", err[0], flush=True)


def save():
    json.dump(have, open(OUT + ".tmp", "w"))
    os.replace(OUT + ".tmp", OUT)


with ThreadPoolExecutor(20) as ex:
    for i, (s, r) in enumerate(ex.map(one, list(M.items()))):
        if r is not None:
            have[s] = r
        if i % 1000 == 999:
            save()
            print(i + 1, round(time.time() - t0), "s errors", err[0], flush=True)
save()
print("DONE windows", len(have), "trades", sum(len(v["r"]) for v in have.values()), "errors", err[0], round(time.time() - t0), "s", flush=True)
