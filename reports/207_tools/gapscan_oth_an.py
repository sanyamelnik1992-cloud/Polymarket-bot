import pickle, sys
import gapscan_an as A
from top2 import grp
Z = pickle.load(open("gapscan_oth.pkl", "rb")); GS = (.10, .15, .20, .25, .30)
for nm, f in (("esports", lambda sp: grp(sp) == "esports"), ("the other sports", lambda sp: grp(sp) != "esports")):
    Y = [x[:12] for x in Z if f(x[12])]
    for mode in ("every", "first"):
        print(f"\n== {nm}, {mode}: return a dollar (t) [$ a day], 5 shares, the whole game"); print("       " + "".join(f"{g:>20.2f}" for g in GS))
        for p in [round(.05 * k, 2) for k in range(2, 17)]:
            r = [A.st(A.play({p}, g, mode, Z=Y)) for g in GS]
            print(f"  {p:.2f} " + "".join(f"{'-':>20s}" if x is None else f"{x[3]:+7.0%} ({x[4]:+4.1f}) [{x[2]:4.1f}]" for x in r))
    for g in (.15, .20, .30):
        for n2, ps in (("60 50 40 30", {.6, .5, .4, .3}), ("80 ... 10 every 5", {round(.05 * k, 2) for k in range(2, 17)})):
            a, b = A.st(A.play(ps, g, Z=Y)), A.st(A.play(ps, g, "first", Z=Y)); print(f"gap {g:.2f} {n2:20s} every {a[0]:5d} ${a[1]:6.2f} -> {a[2]:+6.2f} ({a[3]:+4.0%}) t {a[4]:+5.1f} weeks {a[5]}/{a[6]} | first {b[0]:5d} ${b[1]:6.2f} -> {b[2]:+6.2f} ({b[3]:+4.0%}) t {b[4]:+5.1f} weeks {b[5]}/{b[6]}")
