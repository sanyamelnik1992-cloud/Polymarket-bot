"""Hand-picked splits, both halves of the 16 weeks, three ways of catching. python alloc2.py"""
from alloc import *
CH = {.06: 10., .03: 8., .02: 6.}
S = {"cheap (live)": CH, "cheap + 20/12 (live now)": {**CH, .20: 5., .12: 5.}, "cheap + 12": {**CH, .12: 5.}, "cheap + 12 $10": {**CH, .12: 10.}, "cheap + 10": {**CH, .10: 5.}, "cheap + 12/8": {**CH, .12: 5., .08: 5.}, "cheap + 12/10/8": {**CH, .12: 5., .10: 5., .08: 5.},
     "cheap + 15/10": {**CH, .15: 5., .10: 5.}, "cheap + 20/10": {**CH, .20: 5., .10: 5.}, "cheap + 20/12/8": {**CH, .20: 5., .12: 5., .08: 5.}, "cheap x1.5": {p: 1.5 * v for p, v in CH.items()}, "cheap x2": {p: 2 * v for p, v in CH.items()},
     "2c x3": {.06: 10., .03: 8., .02: 18.}, "2c x3 + 12": {.06: 10., .03: 8., .02: 18., .12: 5.}, "2c+3c x2 + 12": {.06: 10., .03: 16., .02: 12., .12: 5.}, "cheap x2 + 12 $10": {.06: 20., .03: 16., .02: 12., .12: 10.}}
if __name__ == "__main__":
    J = [(n, r, lo, hi, sh, k) for n, r in S.items() for lo, hi in ((0, CUT), (CUT, 9e18)) for sh, k in ((1., 1.), (.5, .7), (.3, .5))]
    with ProcessPoolExecutor(4) as ex: R = dict(zip([(j[0], j[2], j[4]) for j in J], ex.map(score, [j[1:] for j in J])))
    print(f"{'':26s} | {'all caught':^40s} | {'50 %, 0.7 of a gain':^40s} | {'30 %, half of a gain':^40s}")
    for n in S:
        o = []
        for sh in (1., .5, .3):
            a, b = R[n, 0, sh], R[n, CUT, sh]; o.append(f"{(a[0] + b[0]) / 2:+6.1f} ({a[0]:+4.0f} {b[0]:+4.0f}) fall {max(a[2], b[2]):4.0f} in {max(a[3], b[3]):4.0f}")
        print(f"{n:26s} | " + " | ".join(f"{x:40s}" for x in o))
