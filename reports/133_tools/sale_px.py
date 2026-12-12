"""Our trade in a market's public tape (by its exact size) and the prices at which our side could be SOLD in the next seconds:
taker SELLs of our outcome (= its bid) and 1 - taker BUYs of the other outcome (the mirrored book). Tape time = on-chain time.
Prints only sizes, prices and times; no wallet."""
import json, sys
from collections import defaultdict
path, outcome, total = sys.argv[1], sys.argv[2], float(sys.argv[3])
d = json.load(open(path))
rows = d["taker"] if isinstance(d, dict) else d
by_tx = defaultdict(float); t_tx = {}
for r in rows:
    if r["side"] == "BUY" and r["outcome"] == outcome:
        by_tx[r["transaction_hash"]] += float(r["size"]); t_tx[r["transaction_hash"]] = r["timestamp"]
hit = [h for h, s in by_tx.items() if abs(s - total) < 0.02]
assert len(hit) == 1, (len(hit),)
t0 = t_tx[hit[0]]
other = "Up" if outcome == "Down" else "Down"
print(f"our buy: {total} {outcome} at tape time {t0}")
for lo, hi in ((0, 2), (0, 5), (2, 8), (5, 15)):
    obs = []
    for r in rows:
        dt = r["timestamp"] - t0
        if not lo <= dt <= hi or r["transaction_hash"] == hit[0]:
            continue
        p, q = float(r["price"]), float(r["size"])
        if r["side"] == "SELL" and r["outcome"] == outcome:
            obs.append((p, q))
        elif r["side"] == "BUY" and r["outcome"] == other:
            obs.append((1 - p, q))
    if obs:
        q = sum(x[1] for x in obs); v = sum(x[0] * x[1] for x in obs) / q
        ps = sorted(x[0] for x in obs)
        print(f"  +{lo}..{hi} s: bid evidence {len(obs)} trades, {q:.0f} shares, vwap {v:.3f}, min {ps[0]:.3f}, max {ps[-1]:.3f}")
    else:
        print(f"  +{lo}..{hi} s: no bid evidence")
