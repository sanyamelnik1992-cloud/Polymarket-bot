import sys, json, glob, pickle; sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/night/cheap")
from concurrent.futures import ProcessPoolExecutor
import collections, math, numpy as np
import jump, jump_an as A
from common import ts
A0, A1 = ts("2026-08-03T00:00:00Z"), ts("2026-08-31T00:00:00Z")
# the games must stay together (a jump in one market is looked for in the others): one process over all files, orders of all kinds
F = sorted(glob.glob("soc/orders/*.pkl")) + sorted(glob.glob("soc/big/orders/*.pkl")); Z = [x for x in jump.work("soc/ev.json", F) if A0 <= x[2] < A1]; pickle.dump(Z, open("soc/jump_aug.pkl", "wb")); print(len(Z))
def weeks(P):
    W = collections.defaultdict(float)
    for x in P: W[int((x[0] - A0) // 604800)] += x[2]
    return [round(W[k]) for k in range(4)]
for name, r in (("third ladder", A.TO), ("30 + 40 c, $5 each", {.30: 5., .40: 5.}), ("middle ladder", A.MI)):
    for mode in ("once", "same"):
        P = A.play(Z, mode, r, 1e5); a, b = [x for x in P if x[5] == 0], [x for x in P if x[5] != 0]; m = "first orders" if mode == "once" else "every order "
        print(f"{name:20s} {m} all            {A.line(P)} {weeks(P)}\n{'':20s} {m} with the jump  {A.line(a)} {weeks(a)}\n{'':20s} {m} the others     {A.line(b)} {weeks(b)}")
P = A.play(Z, "once", A.CH, 1e6); print("cheap ladder first orders: with the jump", A.line([x for x in P if x[5] == 0])); print("cheap ladder first orders: the others   ", A.line([x for x in P if x[5] != 0]))
