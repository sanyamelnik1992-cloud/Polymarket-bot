"""Read-only: at each Ступени entry since a date, how many other live positions were open (entry .. settle), and what the shared
limits (day 25 incl. reservations, open 32) would let a 15-share Ступени entry buy at the new sizes (early 5, slow 10)."""
import collections, datetime, glob, json, math, sys

since = datetime.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=datetime.timezone.utc).timestamp()
OTHERS = {"lock-15-early-live": 5, "lock-1h-early-live": 10, "lock-4h-early-live": 10, "lock-1d-early-live": 10}

def spans(unit):
    ent, st = {}, {}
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
                    ent.setdefault(e["key"], (e["t"], e.get("price") or e.get("limit") or .99))
                elif e["type"] in ("provisional", "settle"):
                    st.setdefault(e["key"], e["t"])          # the first of provisional / settle frees the reservation
    return [(t0, st.get(k, t0 + 86400), px, k) for k, (t0, px) in ent.items()]

def reserve(n, px):
    usd = round(n * px, 2)
    return (math.ceil(usd * 1.07 * 100 - 1e-9) + 1) / 100

mine = [s for s in spans("lock-15-live") if s[0] >= since]
other = {u: spans(u) for u in OTHERS}
hist = collections.Counter()
for t0, _, px, key in mine:
    held = 0.0
    for u, n in OTHERS.items():
        for a, b, p2, k2 in other[u]:
            if a < t0 < b:
                held += reserve(n, p2)
    room = min(25.0 - held, 32.0 - held)        # day room at 00:00 (no realized profit yet) and the open room
    lim = 0.93
    fit = 15
    while fit >= 5 and reserve(fit, lim) > room + 1e-9:
        fit -= 1
    fit = fit if fit >= 5 else 0
    hist[fit] += 1
    if fit < 15:
        print(datetime.datetime.utcfromtimestamp(t0).strftime("%m-%d %H:%M"), key, f"others held ${held:.2f} -> fits {fit}")
print("Ступени entries", len(mine), "fitted shares:", dict(sorted(hist.items())))
