"""Ступени 15m live: per UTC day, windows where the rule WANTED to buy (a seller at or under the tier price, guards passed),
and what happened: bought / day stop / one-at-a-time / 0.95 floor / budget / order missed. Read-only.
Usage: python3 -I st15b.py <journal_root> <since_unix>"""
import collections
import datetime as dt
import json
import os
import sys

ROOT, SINCE = sys.argv[1], float(sys.argv[2])


def tier(p):
    return ">=.99" if p >= 0.99 else ".97-.99" if p >= 0.97 else ".95-.97" if p >= 0.95 else ".93-.95" if p >= 0.93 else "<.93"


win = collections.defaultdict(lambda: {"entered": False, "risk": set(), "miss": 0, "supp": 0, "p": None, "ask": None})
runs = collections.Counter()
for d in sorted(os.listdir(ROOT)):
    f = os.path.join(ROOT, d, "events.jsonl")
    if not os.path.exists(f):
        continue
    with open(f, errors="replace") as fh:
        for line in fh:
            if '"lock_entry"' not in line and '"lock_miss"' not in line and '"order_suppressed"' not in line \
                    and '"why":"risk:' not in line and '"status"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("t", 0) < SINCE:
                continue
            ty, key = r.get("type"), r.get("key")
            if ty == "status":
                runs[dt.datetime.utcfromtimestamp(r["t"]).strftime("%Y-%m-%d")] += 1
                continue
            if not key or "-" not in key:
                continue
            w = win[key]
            if ty == "lock_entry":
                w["entered"] = True
                w["p"], w["ask"] = r.get("p"), r.get("ask")
            elif ty == "lock_miss":
                w["miss"] += 1
                w["p"] = w["p"] or r.get("p")
            elif ty == "order_suppressed":
                w["supp"] += 1
            elif ty == "lock_state":
                w["risk"].add(r["why"][5:])
                if w["p"] is None:
                    w["p"], w["ask"] = r.get("p"), r.get("ask")

byday = collections.OrderedDict()
for key in sorted(win, key=lambda k: int(k.split("-")[1])):
    w = win[key]
    dd = dt.datetime.utcfromtimestamp(int(key.split("-")[1]) + 900).strftime("%Y-%m-%d")
    c = byday.setdefault(dd, collections.Counter())
    if w["entered"]:
        c["bought"] += 1
        c["bought " + tier(w["p"] or 0)] += 1
    elif w["risk"]:
        c["wanted, blocked: " + ",".join(sorted(w["risk"]))] += 1
    elif w["miss"]:
        c["wanted, FAK missed"] += 1
    elif w["supp"]:
        c["wanted, recheck said no"] += 1
for dd, c in byday.items():
    want = sum(v for k, v in c.items() if not k.startswith("bought "))
    print(f"{dd} {dt.date.fromisoformat(dd).strftime('%a')} wanted {want:2d} | " +
          ", ".join(f"{k}: {v}" for k, v in sorted(c.items(), key=lambda kv: (not kv[0].startswith('bought'), kv[0]))) +
          f" | status rows {runs.get(dd, 0)}")
