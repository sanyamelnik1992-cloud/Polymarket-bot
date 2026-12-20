"""Ступени 15m live, read-only: how much of each closing minute (window seconds rel 240-299.5) the decision sat in each state,
by coin and day. A state lasts until the next logged state of the same window (states are logged on change).
Usage: python3 -I st15d.py <journal_root> <since_unix>"""
import collections
import datetime as dt
import json
import os
import sys

ROOT, SINCE = sys.argv[1], float(sys.argv[2])
ev = collections.defaultdict(list)
for d in sorted(os.listdir(ROOT)):
    f = os.path.join(ROOT, d, "events.jsonl")
    if not os.path.exists(f):
        continue
    with open(f, errors="replace") as fh:
        for line in fh:
            if '"lock_state"' not in line and '"lock_entry"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("t", 0) < SINCE or not r.get("key"):
                continue
            ev[r["key"]].append(r)

tot = collections.defaultdict(collections.Counter)      # (day, coin) -> why -> seconds
dec = collections.defaultdict(collections.Counter)      # same, only while the last known p >= 0.95
for key, rs in ev.items():
    rs.sort(key=lambda r: r["t"])
    T = None
    for r in rs:
        if "rel" in r:
            T = r["t"] - r["rel"]
            break
    if T is None:
        continue
    end = T + 299.5
    day = dt.datetime.utcfromtimestamp(T + 300).strftime("%m-%d")
    coin = key.split("-")[0]
    lastp = 0.0
    for i, r in enumerate(rs):
        if r["type"] == "lock_entry":
            break
        t1 = rs[i + 1]["t"] if i + 1 < len(rs) else end
        dur = max(0.0, min(t1, end) - r["t"])
        why = r.get("why")
        if isinstance(r.get("p"), (int, float)):
            lastp = r["p"]
        tot[(day, coin)][why] += dur
        if lastp >= 0.95:
            dec[(day, coin)][why] += dur

for name, src in (("all closing-minute time", tot), ("time while the last known p >= 0.95", dec)):
    print(f"== share of {name} by state ==")
    days = sorted({d for d, _ in src})
    for coin in ("btc", "eth", "sol", "xrp"):
        for d in days:
            c = src.get((d, coin))
            if not c:
                continue
            s = sum(c.values())
            bl = c.get("bn_stale", 0) + c.get("no_binance", 0)
            top = ", ".join(f"{k} {100 * v / s:.0f}%" for k, v in c.most_common(5))
            print(f"{coin} {d}: {s / 60:5.1f} min, Binance-silence blocks {100 * bl / s:4.1f} % | {top}")
