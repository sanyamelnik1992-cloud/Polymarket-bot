import sys, json, time, collections, statistics
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import *
from analysis import cat_of
rows = []
for off in range(0, 800, 100):
    ev = get_json(GAMMA + "/events", {"closed": "false", "active": "true", "limit": 100, "offset": off, "order": "volume24hr", "ascending": "false"}, timeout=90)
    if not isinstance(ev, list): print("ERR", off, str(ev)[:150]); break
    for e in ev:
        tags = [t.get("slug") for t in (e.get("tags") or [])]
        if "up-or-down" in tags: continue
        cat = cat_of(tags)
        for m in e.get("markets", []):
            try:
                bb, ba = m.get("bestBid"), m.get("bestAsk")
                if bb is None or ba is None: continue
                bb, ba = float(bb), float(ba)
                v24 = float(m.get("volume24hr") or 0)
                rows.append((cat, (bb + ba) / 2, ba - bb, v24, float(m.get("volumeNum") or 0), bool(m.get("feesEnabled"))))
            except Exception: pass
print("markets with book info:", len(rows))
def bucket(p):
    q = max(p, 1 - p)
    return "0.50-0.80" if q < .8 else ("0.80-0.95" if q < .95 else ("0.95-0.98" if q < .98 else ">=0.98"))
agg = collections.defaultdict(list)
for cat, mid, sp, v24, v, fe in rows:
    if v24 < 1000: continue
    agg[(cat, bucket(mid))].append(sp)
print("median spread (c) of liquid markets (24h volume >= $1k), by category x favourite-price bucket; n in brackets")
for k in sorted(agg):
    xs = agg[k]
    if len(xs) >= 8: print("%-16s %-10s median %.1fc  p25 %.1fc  p75 %.1fc  (n=%d)" % (k[0], k[1], 100*statistics.median(xs), 100*sorted(xs)[len(xs)//4], 100*sorted(xs)[3*len(xs)//4], len(xs)))
