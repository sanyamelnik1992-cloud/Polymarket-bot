"""The upper ladder (five shares at 60 / 50 / 40 / 30 cents, gap 20) in the sports it leaves out, by minute after the listed start, every order of the second counted. python until_other.py SPORT... -- JOINT.pkl..."""
import sys, math, pickle, collections, numpy as np
a = sys.argv[1:]; i = a.index("--"); SP, JO = a[:i], a[i + 1:]
PR = (.60, .55, .50, .45, .40, .35, .30, .25, .20, .17, .15, .12, .10, .08, .06, .03, .02); RU = (.60, .50, .40, .30)
Z = sorted((x for f in JO for x in pickle.load(open(f, "rb"))), key=lambda x: x[0]); print("sports in the table:", dict(collections.Counter(x[3] for x in Z).most_common(20)))
def buys(sp):
    B, busy = [], {}
    for x in Z:
        if x[3] != sp or x[9] >= 1e5 or x[6] < .50 - 1e-9 or x[6] > .985: continue
        used = 0.
        for p in RU:
            if x[6] < p + .20 - 1e-9 or busy.get((x[1], x[2], p), 0) > x[0]: continue
            k = min(5., x[12][PR.index(p)] - used)
            if k < 1: continue
            used += k; busy[x[1], x[2], p] = x[8]; B.append((x[4], k * p, k * (x[10] - p), x[11], x[7] >= p + .20 - 1e-9, x[0], x[5]))
    return B
def show(nm, z):
    if not z: return
    E = collections.defaultdict(float)
    for r in z: E[r[3]] += r[2]
    e = np.array(list(E.values())); c = sum(r[1] for r in z); f = [r for r in z if r[4]]; cf = sum(r[1] for r in f) or 1
    print(f"   {nm:16s} {len(z):5d} ${c:7.0f} -> {sum(r[2] for r in z):+7.0f} ({sum(r[2] for r in z) / c:+5.0%}, t {e.sum() / math.sqrt((e ** 2).sum()):+.1f}, {len(E)} games) | first {len(f):4d} ({sum(r[2] for r in f) / cf:+5.0%}) later {len(z) - len(f):4d} ({(sum(r[2] for r in z) - sum(r[2] for r in f)) / ((c - cf) or 1):+5.0%})")
for sp in SP:
    B = buys(sp); print(f"\n{sp}: {len(B)} purchases"); show("all", B)
    for lo, hi in ((0, 30), (30, 60), (60, 90), (90, 120), (120, 150), (150, 180), (180, 240), (240, 900)): show(f"{lo}-{hi}", [r for r in B if lo <= r[0] < hi])
