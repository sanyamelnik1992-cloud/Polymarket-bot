"""For each short HL outcome: in the last N s, the price to buy the side that is ahead (by perp mid vs threshold) and its size."""
import json, collections, time, sys

recs = [json.loads(l) for l in open(sys.argv[1])]
LAST = float(sys.argv[2]) if len(sys.argv) > 2 else 180
books = collections.defaultdict(dict)  # (id, ts) -> side -> book
meta = {}
mids_at = {}
for r in recs:
    mids_at[r["ts"]] = r["mids"]
    for b in r["books"]:
        if "err" in b:
            continue
        books[(b["id"], r["ts"])][b["side"]] = b
        meta[b["id"]] = (b["venue"], b["desc"], b["exp"])


def field(desc, key):
    for p in desc.split("|"):
        if p.startswith(key + ":"):
            return p.split(":", 1)[1]
    return None


rows = collections.defaultdict(list)
for (oid, ts), sides in books.items():
    venue, desc, exp = meta[oid]
    left = exp - ts
    if left > LAST or left < -5:
        continue
    thr = field(desc, "threshold") or field(desc, "targetPrice")
    perp = field(desc, "perp") or field(desc, "underlying")
    if thr is None or perp not in ("BTC", "ETH", "HYPE", "SOL"):
        continue
    mid = mids_at[ts].get(perp)
    if mid is None:
        continue
    dist = (float(mid) / float(thr) - 1) * 1e4
    lead = 0 if dist >= 0 else 1
    yes, no = sides.get(0), sides.get(1)
    def best(levels):
        return (float(levels[0][0]), float(levels[0][1])) if levels else (None, 0)
    if lead == 0:
        ask_direct = best(yes["asks"]) if yes else (None, 0)
        via = best(no["bids"]) if no else (None, 0)
    else:
        ask_direct = best(no["asks"]) if no else (None, 0)
        via = best(yes["bids"]) if yes else (None, 0)
    via_px = (1 - via[0]) if via[0] is not None else None
    rows[oid].append((left, dist, "Yes" if lead == 0 else "No", ask_direct, (via_px, via[1])))

for oid, v in sorted(rows.items(), key=lambda kv: meta[kv[0]][2]):
    venue, desc, exp = meta[oid]
    print("\n%s %s %s exp %s" % (venue, oid, desc[:90], time.strftime("%H:%M", time.gmtime(exp))))
    for left, dist, lead, ad, via in sorted(v, reverse=True):
        print("   t-%4.0fs dist %+6.1f bp lead %-3s | buy lead: own book ask %s x %s | via 1-opposite bid %s x %s" % (
            left, dist, lead, ad[0], ad[1], None if via[0] is None else round(via[0], 4), via[1]))
