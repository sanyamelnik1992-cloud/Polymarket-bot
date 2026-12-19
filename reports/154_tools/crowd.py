"""Read-only: at each Ступени entry since a date, which live units held positions (entry .. first provisional / settle), and how many
of 15 shares the shared limits would give under three rules: now (day 25 incl. reservations, open 32), day = open = 32, and
priority (the early 15m sniper's positions do not count against Ступени). With each entry's own result in cents a share."""
import collections, datetime, glob, json, math, sys

since = datetime.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=datetime.timezone.utc).timestamp()
OTHERS = {"lock-15-early-live": 5, "lock-1h-early-live": 10, "lock-4h-early-live": 10, "lock-1d-early-live": 10}

def spans(unit):
    ent, st, res = {}, {}, {}
    for f in sorted(glob.glob(f"data/journal-{unit}/*/events.jsonl")):
        with open(f) as fh:
            for line in fh:
                if '"lock_entry"' not in line and '"provisional"' not in line and '"settle"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("t", 0) < since - 86400:
                    continue
                if e["type"] == "lock_entry":
                    ent.setdefault(e["key"], (e["t"], e.get("price") or e.get("limit") or .99, e.get("shares")))
                elif e["type"] in ("provisional", "settle"):
                    st.setdefault(e["key"], e["t"])
                    if e["type"] == "settle":
                        res[e["key"]] = e
    return [(t0, st.get(k, t0 + 86400), px, k, n, res.get(k)) for k, (t0, px, n) in ent.items()]

def reserve(n, px):
    return (math.ceil(round(n * px, 2) * 1.07 * 100 - 1e-9) + 1) / 100

def fit(room, lim=0.93, want=15):
    n = want
    while n >= 5 and reserve(n, lim) > room + 1e-9:
        n -= 1
    return n if n >= 5 else 0

mine = [s for s in spans("lock-15-live") if s[0] >= since]
other = {u: spans(u) for u in OTHERS}
rules = collections.defaultdict(lambda: [0, 0.0])
rows = []
for t0, _, px, key, n, res in mine:
    held = collections.Counter()
    for u, size in OTHERS.items():
        for a, b, p2, k2, n2, _r in other[u]:
            if a < t0 < b:
                held[u] += reserve(size, p2)
    tot = sum(held.values())
    early = held["lock-15-early-live"]
    f_now = fit(min(25 - tot, 32 - tot))
    f_32 = fit(32 - tot)
    f_pri = fit(min(25 - (tot - early), 32 - (tot - early)))
    sh = ((res or {}).get("up") or 0) + ((res or {}).get("down") or 0)
    cps = 100 * res["pnl"] / sh if res and sh else 0.0
    calm = True
    for name, f_ in (("now 25/32", f_now), ("day 32", f_32), ("priority", f_pri)):
        rules[name][0] += f_
        rules[name][1] += f_ * cps / 100
    if f_now < 15:
        rows.append((datetime.datetime.utcfromtimestamp(t0).strftime("%m-%d %H:%M"), key, dict(held), f_now, f_32, f_pri, round(cps, 2)))
for r in rows:
    print(" ", r)
print("Ступени entries", len(mine))
for name, (shares, money) in rules.items():
    print(f"  {name:10s} shares {shares:5.0f}  money at each entry's own result {money:+7.2f}")
