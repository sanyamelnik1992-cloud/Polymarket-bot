"""The quiet pair (15 c + 5 c) with M times the dollars; everything that was sold there is the ceiling. python fx/quiet_grow.py"""
import sys; sys.path.insert(0, "fx")
from pairb import *
import stopq
def jobq(a):
    M, cap = a; r = ((), fx(15. * M, .15, .05), .25); u = vol & (end >= 7) & (best <= .95); NB = places(r); u = u & (NB > 0); ok, m = choose(LIVE, u, NB, 3000); P, k = play(ok, r, cap=cap); g = np.array([p[2] for p in P]); d = np.array([p[1] for p in P])
    return line(f"${30 * M:.0f} a side, at most ${cap:.0f} at once", P, k, f" | worst {g.min():+.0f}")
if __name__ == "__main__":
    with Pool(4) as p:
        for z in p.imap(jobq, [(1, 40.), (1, 1e9), (2, 80.), (2, 1e9), (4, 160.), (4, 1e9), (8, 1e9), (16, 1e9)]): print(z, flush=True)
