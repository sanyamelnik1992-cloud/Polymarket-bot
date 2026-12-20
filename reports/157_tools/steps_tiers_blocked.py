"""Ступени 15m live, read-only.
1) all real entries since SINCE by the model's p at entry: windows, lost, $ and cents a share;
2) windows blocked by the 0.95 floor (risk:min_signal_p) and FAK misses since FLOOR_SINCE, with the outcome from Gamma.
Usage: python3 -I st15c.py <journal_root> <since_unix> <floor_since_unix>"""
import collections
import datetime as dt
import json
import os
import sys
import time
import urllib.request

ROOT, SINCE, FLOOR_SINCE = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])


def tier(p):
    return "p>=.99 (<=.98)" if p >= 0.99 else "p.97-.99 (<=.95)" if p >= 0.97 else "p.95-.97 (<=.93)" if p >= 0.95 \
        else "p.93-.95 (<=.91)" if p >= 0.93 else "p<.93"


entries, settles = {}, {}
blocked = {}
missed = {}
for d in sorted(os.listdir(ROOT)):
    f = os.path.join(ROOT, d, "events.jsonl")
    if not os.path.exists(f):
        continue
    with open(f, errors="replace") as fh:
        for line in fh:
            if '"lock_entry"' not in line and '"settle"' not in line and 'risk:min_signal_p' not in line \
                    and '"lock_miss"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            key, ty, t = r.get("key"), r.get("type"), r.get("t", 0)
            if not key or "-" not in key:
                continue
            if ty == "lock_entry" and t >= SINCE:
                entries.setdefault(key, r)
            elif ty == "settle":
                settles[key] = r
            elif ty == "lock_state" and t >= FLOOR_SINCE:
                blocked.setdefault(key, r)
            elif ty == "lock_miss" and t >= FLOOR_SINCE:
                missed.setdefault(key, r)

agg = collections.OrderedDict()
for key, e in entries.items():
    s = settles.get(key)
    if not s:
        continue
    k = tier(e.get("p", 0))
    a = agg.setdefault(k, {"n": 0, "lost": 0, "pnl": 0.0, "sh": 0.0, "cost": 0.0})
    sh = (s.get("up") or 0) + (s.get("down") or 0)
    a["n"] += 1
    a["lost"] += s["pnl"] < 0
    a["pnl"] += s["pnl"]
    a["sh"] += sh
    a["cost"] += s.get("cost", 0)
print(f"== real entries since {dt.datetime.utcfromtimestamp(SINCE):%d %b} by p at entry ==")
for k in sorted(agg):
    a = agg[k]
    print(f"{k:18s} windows {a['n']:3d} lost {a['lost']:2d} ({100 * a['lost'] / a['n']:.1f} %) pnl {a['pnl']:+8.2f} "
          f"shares {a['sh']:7.1f} -> {100 * a['pnl'] / a['sh']:+.2f} c a share, {100 * a['pnl'] / a['cost']:+.2f} % of cost")


def outcome(key):
    coin, start = key.split("-")
    url = f"https://gamma-api.polymarket.com/markets?slug={coin}-updown-15m-{start}&closed=true"
    req = urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        m = json.loads(resp.read())
    if not m:
        return None
    m = m[0]
    op = json.loads(m.get("outcomePrices") or "[]")
    oc = json.loads(m.get("outcomes") or "[]")
    if not m.get("closed") or len(op) != 2:
        return None
    return "U" if float(op[oc.index("Up")]) > 0.5 else "D"


for name, rows in (("blocked by the 0.95 floor", blocked), ("FAK missed (no entry)", {k: v for k, v in missed.items() if k not in entries})):
    print(f"== {name} since {dt.datetime.utcfromtimestamp(FLOOR_SINCE):%d %b %H:%M} UTC ==")
    won = lost = 0
    val = 0.0
    for key in sorted(rows, key=lambda k: int(k.split("-")[1])):
        r = rows[key]
        side, p, ask = r.get("side"), r.get("p"), r.get("ask") or r.get("limit")
        try:
            win = outcome(key)
        except Exception as ex:      # noqa: BLE001
            win = "err:" + type(ex).__name__
        time.sleep(0.25)
        ok = None if win not in ("U", "D") else (win == side)
        if ok is True:
            won += 1
            val += 1 - (ask or 0)
        elif ok is False:
            lost += 1
            val -= ask or 0
        end = dt.datetime.utcfromtimestamp(int(key.split("-")[1]) + 900)
        print(f"{key:18s} end {end:%d %b %H:%M} side {side} p {p} ask {ask} -> {'WON' if ok else 'LOST' if ok is False else win}")
    print(f"   would have: {won} won, {lost} lost, {val:+.3f} $ a share before fees")
