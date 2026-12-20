"""Ступени 15m live, read-only: would winning more races make money?
Windows with a FAK miss and no entry ("lost the race") vs windows bought on the first order vs bought after a miss:
outcome (Gamma), loss rate and value a share at the price we tried, equal stake; misses split into "another taker bought
our side at <= our limit around our decision" (taken) and "nobody bought" (the seller pulled it).
Usage: python3 -I race15c.py <journal_root> <since_unix>"""
import collections
import datetime as dt
import json
import math
import os
import sys
import time
import urllib.request

ROOT, SINCE = sys.argv[1], float(sys.argv[2])
UA = {"User-Agent": "research-client/1.0"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return json.loads(r.read())


ev = collections.defaultdict(list)
settle = {}
for d in sorted(os.listdir(ROOT)):
    f = os.path.join(ROOT, d, "events.jsonl")
    if not os.path.exists(f):
        continue
    for line in open(f, errors="replace"):
        if '"lock_miss"' not in line and '"lock_entry"' not in line and '"settle"' not in line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        k = r.get("key")
        if not k:
            continue
        if r["type"] == "settle":
            settle[k] = r
        elif r["t"] >= SINCE and not r.get("maker"):
            ev[k].append(r)

FEE = {"btc": 0.05}


def fee(coin, p):
    return FEE.get(coin, 0.01) * p * (1 - p)


groups = collections.defaultdict(list)     # name -> [(won, price, coin, key)]
for k, rs in sorted(ev.items(), key=lambda kv: int(kv[0].split("-")[1])):
    rs.sort(key=lambda r: r["t"])
    coin = k.split("-")[0]
    ent = [r for r in rs if r["type"] == "lock_entry"]
    mis = [r for r in rs if r["type"] == "lock_miss"]
    if ent:
        s = settle.get(k)
        if not s:
            continue
        sh = (s.get("up") or 0) + (s.get("down") or 0)
        won = s["pnl"] >= 0
        price = s["cost"] / sh if sh else ent[0]["price"]
        name = "bought on the first order" if rs[0]["type"] == "lock_entry" else "bought after a miss (retry)"
        groups[name].append((won, price, coin, k))
        continue
    first = mis[0]
    try:
        start = k.split("-")[1]
        m = get(f"https://gamma-api.polymarket.com/markets?slug={coin}-updown-15m-{start}&closed=true")[0]
        op, oc = json.loads(m["outcomePrices"]), json.loads(m["outcomes"])
        if not m.get("closed"):
            continue
        winner = "U" if float(op[oc.index("Up")]) > 0.5 else "D"
        want = "Up" if first["side"] == "U" else "Down"
        dec = first.get("decision_ms") or int(first["t"] * 1000 - first.get("ms", 0))
        rows, cur = [], None
        for _ in range(40):
            dd = get(f"https://data-api.polymarket.com/v2/trades?condition={m['conditionId']}&limit=500&taker_only=true"
                     + (f"&cursor={cur}" if cur else ""))
            rows += dd.get("data") or []
            cur = dd.get("next_cursor")
            if not cur or not dd.get("data"):
                break
            time.sleep(0.2)
    except Exception as ex:  # noqa: BLE001
        print(k, "error", type(ex).__name__)
        continue
    taken = 0
    for x in rows:
        ts = float(x["timestamp"])
        ts = ts * 1000 if ts < 1e12 else ts
        if x.get("outcome") == want and x.get("side") == "BUY" and float(x["price"]) <= first["limit"] + 1e-9 \
                and -1000 <= ts - dec <= 6000:
            taken += 1
    won = winner == first["side"]
    price = first.get("ask") or first["limit"]
    end = dt.datetime.utcfromtimestamp(int(k.split("-")[1]) + 900)
    groups["lost the race: another taker bought" if taken else "lost the race: nobody bought (seller pulled)"].append(
        (won, price, coin, k))
    print(f"{k} end {end:%d %b %H:%M} {first['side']} p {first.get('p')} ask {price} misses {len(mis)} taken {taken} -> "
          f"{'WON' if won else 'LOST'}")
    time.sleep(0.3)

print("== equal stake, value a share = won ? 1 - price : -price, minus the taker fee ==")
for name in sorted(groups):
    g = groups[name]
    n = len(g)
    lost = sum(not w for w, *_ in g)
    vals = [((1 - p) if w else -p) - fee(c, p) for w, p, c, _ in g]
    mu = sum(vals) / n
    sd = math.sqrt(sum((v - mu) ** 2 for v in vals) / (n - 1)) if n > 1 else 0
    avgp = sum(p for _, p, _, _ in g) / n
    print(f"{name}: {n} windows, lost {lost} ({100 * lost / n:.1f} %), avg price {avgp:.3f}, "
          f"break-even {100 * (1 - avgp):.1f} % lost -> {100 * mu:+.2f} c a share (t {mu / (sd / math.sqrt(n)) if sd else 0:.1f})")
    lk = [k for w, _, _, k in g if not w]
    if lk:
        print("    lost:", lk)
