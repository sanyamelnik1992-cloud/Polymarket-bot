"""The registered look at June and July 2026 (RULE_JUNE_JULY.md). python jun/test.py"""
import sys; sys.path[:0] = [".", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import glob, collections, math, pickle, os, numpy as np
from concurrent.futures import ProcessPoolExecutor
import slack
from slack_an import USD
from top2 import grp
from common import ts
A0, A1 = ts("2026-06-01T00:00:00Z"), ts("2026-08-03T00:00:00Z"); DAYS = 63
sys.path.insert(0, "soc")
from test_high import play
import test_3040 as T3
def line(P):
    if len(P) < 3: return f"{len(P)} bids"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W, D = (collections.defaultdict(float) for _ in range(3))
    for x in P: E[x[3]] += x[2]; W[int((x[0] - A0) // 604800)] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values())); return f"{len(P):4d} bids ${c / DAYS:6.2f} -> {g / DAYS:+7.2f} a day ({g / max(c, 1e-9):+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.2f}, without the best {(g - max(x[2] for x in P)) / DAYS:+6.2f}, weeks in plus {sum(v > 0 for v in W.values())}/{len(W)} {[round(v) for _, v in sorted(W.items())]}, worst day {min(D.values()):+.0f}"
def j2(a): return T3.job(a)
if __name__ == "__main__":
    J = [(f"jun/evs_{k}.json", sorted(glob.glob(f"jun/{k}/orders/*.pkl"))[i::6]) for k in ("soccer", "esports") for i in range(6)]
    with ProcessPoolExecutor(4) as ex: Z = [x for z in ex.map(slack.job, J) for x in z]
    Z = [x for x in Z if A0 <= x[1] < A1 and x[8] <= .985]; pickle.dump(Z, open("jun/slack.pkl", "wb")); print(len(Z), "rows")
    for modes in ("SW", "S"):
        for g in ("both", "soccer+rest", "esports"):
            X = [x for x in Z if g == "both" or grp(x[5]) == g]; one = play(X, lambda r: 1, modes)
            print(f"{'every' if modes == 'SW' else 'first'} {g:12s} live dollars        {line(list(one.values()))}")
            for nm, f in (("x2 from 60 c", lambda r: 2 if r >= .6 else 1), ("x2 below 60 c", lambda r: 2 if r < .6 else 1)):
                two = play(X, f, modes); D = [(v[0], v[1] - one.get(k, (0, 0, 0))[1], v[2] - one.get(k, (0, 0, 0))[2], *v[3:]) for k, v in two.items()]; D = [d for d in D if abs(d[1]) > 1e-9]
                print(f"{'':18s} {nm:14s} ADDED {line(D)}")
