"""Public taker trades of the last HOURS before the end of every market of FILE.json -> OUT.json (cid -> [[t, side, outcome, size, price, who]]; who = a running number, the wallet itself is not stored)."""
import calendar
import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
M, OUT, HOURS = json.load(open(sys.argv[1])), sys.argv[2], float(sys.argv[3])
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


def one(m):
    end = calendar.timegm(time.strptime(m["end"][:19], "%Y-%m-%dT%H:%M:%S"))
    lo, rows, cur = end - HOURS * 3600, [], None
    for _ in range(60):
        j = get(f"https://data-api.polymarket.com/v2/trades?condition={m['cid']}&limit=500&taker_only=true" + (f"&cursor={urllib.parse.quote(cur)}" if cur else ""))
        if j is None:
            return m["cid"], None
        d = j.get("data") or []
        rows += [[int(x["timestamp"]), x["side"][0], x["outcome"], float(x["size"]), float(x["price"]), wid(x["proxy_wallet"])] for x in d]
        pg = j.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur or int(d[-1]["timestamp"]) < lo:
            break
    return m["cid"], [r for r in rows if lo <= r[0] <= end + 120]


have = json.load(open(OUT)) if os.path.exists(OUT) else {}
todo = [m for m in M if m["win"] is not None and m["cid"] not in have]
print("todo", len(todo), flush=True)
t0 = time.time()
with ThreadPoolExecutor(16) as ex:
    for i, (cid, rows) in enumerate(ex.map(one, todo)):
        if rows is not None:
            have[cid] = rows
        if i % 500 == 499:
            print(i + 1, round(time.time() - t0), "s errors", err[0], flush=True)
            json.dump(have, open(OUT + ".tmp", "w"))
            os.replace(OUT + ".tmp", OUT)
json.dump(have, open(OUT + ".tmp", "w"))
os.replace(OUT + ".tmp", OUT)
print("DONE markets", len(have), "trades", sum(len(v) for v in have.values()), "errors", err[0], round(time.time() - t0), "s", flush=True)
