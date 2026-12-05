"""Public taker trades of touch-ladder markets -> trades.json: cid -> [[ts, side, outcome, size, price, wallet_tag]].

    python touch_trades.py markets.json trades.json HOURS_DAILY HOURS_WEEKLY [SINCE_UNIX]

Per market: the last HOURS before its end (the far-NO rule) and, for a market that resolved YES, 15 min before to 5 min after
its close (the touch race). Wallets are stored only as a short hash (the repository is public)."""
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

M = json.load(open(sys.argv[1]))
OUT = sys.argv[2]
HD, HW = float(sys.argv[3]), float(sys.argv[4])
SINCE = float(sys.argv[5]) if len(sys.argv) > 5 else 0
_loc = threading.local()


def cli():
    if not hasattr(_loc, "c"):
        _loc.c = httpx.Client(headers={"User-Agent": "pmbot-research/1.0"}, timeout=60)
    return _loc.c


def tag(w):
    return hashlib.sha1((w or "").lower().encode()).hexdigest()[:10]


def get(u):
    for k in range(6):
        try:
            r = cli().get(u)
            if r.status_code == 200:
                return r.json()
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(1 + 2 * k)
    return {}


def one(m):
    h = HD if m["kind"] == "d" else HW
    wins = [(max(m["start"], m["end"] - h * 3600), m["end"] + 120)]
    if m["win"] == "Yes" and m.get("closed_t"):
        wins.append((m["closed_t"] - 900, m["closed_t"] + 300))
    lo = min(a for a, _ in wins)
    rows, cur = [], None
    for _ in range(2000):
        u = f"https://data-api.polymarket.com/v2/trades?condition={m['cid']}&limit=500&taker_only=true" + (f"&cursor={cur}" if cur else "")
        j = get(u)
        d = j.get("data") or []
        for x in d:
            t = int(x["timestamp"])
            if any(a <= t <= b for a, b in wins):
                rows.append([t, x["side"][0], x["outcome"], float(x["size"]), float(x["price"]), tag(x.get("proxy_wallet"))])
        pg = j.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur or int(d[-1]["timestamp"]) < lo:
            break
    return m["cid"], rows


todo = [m for m in M if m["win"] is not None and m["end"] >= SINCE]
have = json.load(open(OUT)) if os.path.exists(OUT) else {}
todo = [m for m in todo if m["cid"] not in have]
print("todo", len(todo), flush=True)
with ThreadPoolExecutor(10) as ex:
    for i, (cid, rows) in enumerate(ex.map(one, todo)):
        have[cid] = rows
        if i % 50 == 49:
            print(i + 1, time.strftime("%H:%M:%S"), sum(len(v) for v in have.values()), flush=True)
            json.dump(have, open(OUT + ".tmp", "w")); os.replace(OUT + ".tmp", OUT)
json.dump(have, open(OUT + ".tmp", "w")); os.replace(OUT + ".tmp", OUT)
print("markets", len(have), "trades", sum(len(v) for v in have.values()))
