"""Taker trades of the last HOURS before each resolved strike's end -> trades.json: cid -> [[ts, side, outcome, size, price, wallet]]."""
import json, os, subprocess, sys, time, calendar
from concurrent.futures import ThreadPoolExecutor
M = json.load(open(sys.argv[1])); OUT = sys.argv[2]; coins = sys.argv[3].split(","); HOURS = float(sys.argv[4])


def get(u, tries=5):
    for k in range(tries):
        r = subprocess.run(["curl", "-sS", "-m", "60", u], capture_output=True, text=True).stdout
        try:
            return json.loads(r)
        except Exception:
            time.sleep(1 + k)
    return {}


def ts(s):
    return calendar.timegm(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S"))


def one(m):
    end = ts(m["end"]); lo = end - HOURS * 3600
    rows, cur = [], None
    for _ in range(400):
        u = f"https://data-api.polymarket.com/v2/trades?condition={m['cid']}&limit=500&taker_only=true" + (f"&cursor={cur}" if cur else "")
        j = get(u)
        d = j.get("data") or []
        rows += [[int(x["timestamp"]), x["side"][0], x["outcome"], float(x["size"]), float(x["price"]), x["proxy_wallet"]] for x in d]
        pg = j.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur or int(d[-1]["timestamp"]) < lo:
            break
    return m["cid"], [r for r in rows if lo <= r[0] <= end + 120]


todo = [m for m in M if m["win"] is not None and m["coin"] in coins]
have = json.load(open(OUT)) if os.path.exists(OUT) else {}
todo = [m for m in todo if m["cid"] not in have]
print("todo", len(todo), flush=True)
with ThreadPoolExecutor(12) as ex:
    for i, (cid, rows) in enumerate(ex.map(one, todo)):
        have[cid] = rows
        if i % 50 == 49:
            print(i + 1, time.strftime("%H:%M:%S"), flush=True)
            json.dump(have, open(OUT + ".tmp", "w")); os.replace(OUT + ".tmp", OUT)
json.dump(have, open(OUT + ".tmp", "w")); os.replace(OUT + ".tmp", OUT)
print("markets", len(have), "trades", sum(len(v) for v in have.values()))
