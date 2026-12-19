"""Read-only: from the PAPER slow units' entries on BTC/ETH/SOL/XRP (the live rule, two windows a unit), the reserve the live slow units
would hold at 10 shares at each 15m window's closing minute, and what a 15-share Ступени entry would get under three rules:
day 25 / open 32 (now), day 32 / open 32, and the slow units at one open window each."""
import collections, datetime, glob, json, math, sys

since = datetime.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=datetime.timezone.utc).timestamp()
until = datetime.datetime.utcnow().timestamp()
import os
COINS = {"btc", "eth", "sol", "xrp"} | ({"bnb", "doge", "hype"} if os.environ.get("ALTS") else set())
ALT = {"bnb", "doge", "hype"}

def reserve(n, px):
    return (math.ceil(round(n * px, 2) * 1.07 * 100 - 1e-9) + 1) / 100

def fit(room, lim=0.93, want=15):
    n = want
    while n >= 5 and reserve(n, lim) > room + 1e-9:
        n -= 1
    return n if n >= 5 else 0

spans = collections.defaultdict(list)       # unit -> [(t_entry, t_free, price)]
for unit in ("lock-1h-early", "lock-4h-early", "lock-1d-early", "lock-15-early"):
    ent, free = {}, {}
    for f in sorted(glob.glob(f"data/journal-{unit}/*/events.jsonl")):
        with open(f) as fh:
            for line in fh:
                if '"lock_entry"' not in line and '"provisional"' not in line and '"settle"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("t", 0) < since - 86400 or e["key"].split("-")[0] not in COINS:
                    continue
                if e["type"] == "lock_entry":
                    ent.setdefault(e["key"], (e["t"], e.get("price") or .99))
                else:
                    free.setdefault(e["key"], e["t"])
    for k, (t0, px) in ent.items():
        spans[unit].append((t0, free.get(k, t0 + 7200), px, k.split("-")[0]))

def held_at(t, one_each=False, early_cheap=False):
    tot = 0.0
    for unit, sp in spans.items():
        open_ = sorted((a for a in sp if a[0] < t < a[1] and not (early_cheap and unit == "lock-15-early" and a[2] >= 0.9895)),
                       key=lambda a: a[0])
        open_ = open_[:1] if one_each else open_[:2]          # the live units hold at most 2 windows (1 in the variant)
        tot += sum(reserve(5 if (unit == "lock-15-early" or c in ALT) else 10, px) for _, _, px, c in open_)
    return tot

hist = {"now 25/32": collections.Counter(), "day 32": collections.Counter(), "slow 1 each": collections.Counter(),
        "early <=.989": collections.Counter(), "day 32 + early <=.989": collections.Counter()}
t = math.ceil(since / 900) * 900 + 870                       # 30 s before each 15m window end
n = 0
while t < until:
    h, h1, h2 = held_at(t), held_at(t, one_each=True), held_at(t, early_cheap=True)
    hist["now 25/32"][fit(min(25 - h, 32 - h))] += 1
    hist["day 32"][fit(32 - h)] += 1
    hist["slow 1 each"][fit(min(25 - h1, 32 - h1))] += 1
    hist["early <=.989"][fit(min(25 - h2, 32 - h2))] += 1
    hist["day 32 + early <=.989"][fit(32 - h2)] += 1
    n += 1
    t += 900
print(f"15m closing minutes checked: {n} ({n / 96:.1f} days)")
for name, c in hist.items():
    full = c[15] / n
    blocked = c[0] / n
    avg = sum(k * v for k, v in c.items()) / n
    print(f"  {name:22s} 15 shares {100 * full:5.1f} %   cut {100 * (1 - full - blocked):5.1f} %   none {100 * blocked:5.1f} %   average {avg:.1f} shares")
