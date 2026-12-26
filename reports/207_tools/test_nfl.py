"""The one look at the NFL season of 2025-26 by RULE_NFL.md."""
import sys, io, contextlib, math, pickle, collections, time, numpy as np
sys.argv = ["until_other.py", "nfl", "--", "nfl/joint.pkl"]
exec(open("until_other.py").read())
B = buys("nfl"); E = collections.defaultdict(float); W = collections.defaultdict(float)
for r in B: E[r[3]] += r[2]; W[time.strftime("%G-%V", time.gmtime(r[5]))] += r[2]
e = np.array(sorted(E.values())); c = sum(r[1] for r in B); g = sum(r[2] for r in B); t = e.sum() / math.sqrt((e ** 2).sum()) if len(e) else 0
print(f"\nTHE TEST: {len(B)} purchases (>= 80), {g / c if c else 0:+.0%} of the dollars (>= +15 %), t {t:.1f} (>= 2.0), weeks in plus {sum(v > 0 for v in W.values())} of {len(W)}, without the two best games {g - e[-2:].sum():+.0f}")
print("PASSED" if len(B) >= 80 and g / c >= .15 and t >= 2 and sum(v > 0 for v in W.values()) > len(W) / 2 and g - e[-2:].sum() > 0 else "FAILED")
print("weeks:", " ".join(f"{k[5:]}:{v:+.0f}" for k, v in sorted(W.items())))
