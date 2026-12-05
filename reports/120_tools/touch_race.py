"""The race after a touch: YES bought below 0.99 around our touch second (Binance 1 s High / Low), by delay, and who bought it.

    python touch_race.py markets.json trades.json bnhl.npz

Trade times are the chain time (the block of the settlement, ~2-3 s after the match): "1-5 s" here is ~0-3 s after the touch.
Wallets are short hashes (touch_trades.py), never addresses."""
import collections
import sys
import time

import numpy as np

ARGS = sys.argv[1:4]
sys.argv = ["touch_rule.py"] + ARGS
src = open(__file__.replace("touch_race.py", "touch_rule.py")).read().split("# C. touch detection against Gamma")[0]
exec(src)                                    # M, T, touch_second (the helpers of touch_rule.py)
TS = {cid: touch_second(m) for cid, m in M.items() if m["win"] is not None}
bins = [(-30, -10), (-10, -3), (-3, 0), (0, 1), (1, 2), (2, 3), (3, 5), (5, 10), (10, 30), (30, 120)]
agg = collections.defaultdict(lambda: [0, 0.0, 0.0, set(), []])
per_m = collections.defaultdict(lambda: [0.0, 0.0])
W = collections.defaultdict(lambda: [0, 0.0, 0.0, set()])
first_by = collections.Counter()
for cid, tr in T.items():
    m = M.get(cid)
    tt = TS.get(cid)
    if not m or tt in (None, "nodata"):
        continue
    first = None
    for t, side, outc, size, price, w in sorted(tr):
        if outc == "Yes" and side == "B":
            p = price
        elif outc == "No" and side == "S":
            p = 1 - price
        else:
            continue
        dt = t - tt
        if p >= 0.99:
            continue
        for a, b in bins:
            if a <= dt < b:
                g = agg[(a, b)]
                g[0] += 1; g[1] += size; g[2] += size * (1 - p); g[3].add(cid); g[4].append(p)
        if 0 <= dt < 30:
            per_m[cid][0] += size
            per_m[cid][1] += size * (1 - p)
        if 0 <= dt < 10:
            g = W[w]
            g[0] += 1; g[1] += size; g[2] += size * (1 - p); g[3].add(cid)
            first = first or w
    if first:
        first_by[first] += 1
print("YES bought < 0.99 around our touch second (chain time):")
for (a, b) in bins:
    n, sh, pr, cids, ps = agg[(a, b)]
    if n:
        print(f"  {a:>4}..{b:<4}s trades {n:4d} shares {sh:9.0f} profit ${pr:8.0f} markets {len(cids):3d} "
              f"price p10/50/90 {np.percentile(ps, 10):.3f}/{np.percentile(ps, 50):.3f}/{np.percentile(ps, 90):.3f}")
touched = [cid for cid, t in TS.items() if t not in (None, "nodata")]
span = (max(M[c]["end"] for c in touched) - min(M[c]["start"] for c in touched)) / 86400
print(f"touched markets: {len(touched)} over ~{span:.0f} days; with buys below 0.99 within 0-30 s: {len(per_m)}")
print("touched by ladder:", dict(collections.Counter(M[c]["kind"] + "-" + M[c]["coin"] for c in touched)))
v = sorted(per_m.values(), key=lambda x: -x[1])
print(f"per touched market (0-30 s): shares median {np.median([x[0] for x in v]):.0f}, profit median ${np.median([x[1] for x in v]):.2f}")
tot = sum(g[2] for g in W.values())
print(f"wallets buying within 0-10 s: {len(W)}, profit ${tot:.0f}")
for w, g in sorted(W.items(), key=lambda x: -x[1][2])[:10]:
    print(f"  {w}  trades {g[0]:4d}  shares {g[1]:9.0f}  profit ${g[2]:8.0f} ({100 * g[2] / tot:4.1f} %)  markets {len(g[3])}")
print("first buyer per market:", first_by.most_common(6), "of", sum(first_by.values()))
print("touches by UTC hour:", dict(sorted(collections.Counter(time.gmtime(TS[c]).tm_hour for c in touched).items())))
