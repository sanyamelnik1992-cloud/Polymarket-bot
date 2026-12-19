"""Read-only: the paper early sniper with a stop sale (lock-15-early-stop) vs holding, and its twin on the same windows."""
import collections, datetime, glob, json, sys

def load(unit, types):
    out = collections.defaultdict(list)
    for f in sorted(glob.glob(f"data/journal-{unit}/*/events.jsonl")):
        with open(f) as fh:
            for line in fh:
                if not any(f'"{t}"' in line for t in types):
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") in types:
                    out[e["type"]].append(e)
    return out

s = load("lock-15-early-stop", ("settle", "lock_stop", "lock_stop_miss", "lock_stop_result", "lock_entry", "start"))
tw = load("lock-15-early", ("settle",))
st = {e["key"]: e for e in s["settle"]}
twin = {e["key"]: e for e in tw["settle"]}
first = min(e["t"] for e in s["start"]) if s["start"] else 0
print("stop unit first start", datetime.datetime.utcfromtimestamp(first).strftime("%Y-%m-%d %H:%M"), "settled windows", len(st))
print("stop sales", len(s["lock_stop"]), "stop misses", len(s["lock_stop_miss"]), "results", len(s["lock_stop_result"]))
saved = 0.0
for r in s["lock_stop_result"]:
    saved += r.get("saved") or 0
    ts = datetime.datetime.utcfromtimestamp(r["t"]).strftime("%m-%d %H:%M")
    print(f"  {ts} {r['key']} {r.get('side')} sold {r.get('sold')} at {r.get('price')} winner {r.get('winner')} won {r.get('won')} pnl {r.get('pnl')} hold {r.get('hold_pnl')} saved {r.get('saved')}")
print(f"sum saved = {saved:+.2f}")
pnl = sum(e["pnl"] for e in st.values())
worst = sorted(st.values(), key=lambda e: e["pnl"])[:5]
print(f"stop unit total {pnl:+.2f} on {len(st)} windows; lost windows {sum(e['pnl'] < 0 for e in st.values())}")
print("  worst:", [(w["key"], round(w["pnl"], 2)) for w in worst])
common = [k for k in st if k in twin]
a = sum(st[k]["pnl"] for k in common); b = sum(twin[k]["pnl"] for k in common)
sh_a = sum((st[k].get("up") or 0) + (st[k].get("down") or 0) for k in common)
print(f"common windows {len(common)}: stop unit {a:+.2f}, twin {b:+.2f}; twin lost {sum(twin[k]['pnl'] < 0 for k in common)}; stop lost {sum(st[k]['pnl'] < 0 for k in common)}")
print("  twin worst on common:", sorted(((k, round(twin[k]['pnl'], 2)) for k in common), key=lambda x: x[1])[:5])
# by day
byday = collections.defaultdict(lambda: [0, 0.0, 0.0])
for k in common:
    d = datetime.datetime.utcfromtimestamp(st[k]["t"]).strftime("%m-%d")
    byday[d][0] += 1; byday[d][1] += st[k]["pnl"]; byday[d][2] += twin[k]["pnl"]
print("  by day (n, stop, twin):", " ".join(f"{d}:{v[0]}/{v[1]:+.1f}/{v[2]:+.1f}" for d, v in sorted(byday.items())))
