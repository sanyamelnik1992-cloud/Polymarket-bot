"""Question 2 of RULE_ALARM_N.md: June - July 2026, soccer, public trades, every order counted. One look."""
import sys, collections, math, pickle, numpy as np
sys.argv = ["alarm_hist.py", "jun/jump_jun.pkl", "63"]
exec(open("alarm_hist.py").read())
def play(lad):
    RU, cap = LAD[lad]; X = sorted((x for x in Z if x[0] == "same" and x[1] in RU and x[11] < cap), key=lambda x: x[2]); busy = {}; P = []
    for x in X:
        k = (x[7], x[8], x[1])
        if busy.get(k, 0) > x[2]: continue
        n = min(max(5, math.floor(RU[x[1]] / x[1] + 1e-9)), x[3])
        if n < 1: continue
        busy[k] = x[10]; P.append((x[14] == 0, n * x[1], n * (x[4] - x[1]), x[5], x[2]))
    return P
def st(P):
    E, W = collections.defaultdict(float), collections.defaultdict(float)
    for r in P: E[r[3]] += r[2]; W[int(r[4] // 604800)] += r[2]
    e = np.array(list(E.values())); c = sum(r[1] for r in P); return len(P), c, sum(r[2] for r in P), e.sum() / math.sqrt((e ** 2).sum()), sum(v > 0 for v in W.values()), len(W)
n, c, g, t, up, wk = st([r for r in play("top") if not r[0]]); n2, c2, g2, *_ = st([r for r in play("mid") if r[0]])
print(f"\nTHE TEST: upper ladder without a jump in the same second: {n} purchases, ${c / 63:.1f} -> {g / 63:+.1f} a day, {g / c:+.0%} (>= +15 %), t {t:.1f} (>= 3), weeks in plus {up} of {wk} (> 6 of 9); middle ladder with a jump in the same second: {n2}, {g2 / c2:+.0%} (< +25 %)")
print("PASSED" if g / c >= .15 and t >= 3 and up > 6 and g2 / c2 < .25 else "FAILED")
