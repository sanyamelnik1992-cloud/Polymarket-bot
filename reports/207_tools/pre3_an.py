import pickle, collections, math, numpy as np
from pre2_an import play
from top2 import grp
Z = pickle.load(open("pre2.pkl", "rb")); LIVE = {.15: 10., .05: 10.}
def by_event(P):
    E = collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]
    return E
A, B = play(Z, LIVE, .25, "old bid", purse=40., per_event=2), play(Z, LIVE, .25, "offer", purse=40., per_event=2)
a, b = by_event(A), by_event(B); d = np.array([b.get(k, 0) - a.get(k, 0) for k in set(a) | set(b)]); print("offer minus old bid, $ a day", round(d.sum() / 109, 2), "t by event", round(d.sum() / math.sqrt((d ** 2).sum()), 2), "events", len(d), "better/worse", (d > .01).sum(), (d < -.01).sum())
W = collections.defaultdict(float); T = {}
for P, s in ((A, -1), (B, 1)):
    for x in P: W[int(x[0] // 604800)] += s * x[2]
print("weeks better", sum(v > 0 for v in W.values()), "of", len(W), [round(v) for _, v in sorted(W.items())])
for floor in (.2, .3, .5, .7, .9): P = play(Z, LIVE, .25, "offer", floor=floor, purse=40., per_event=2); print("floor", floor, round(sum(x[2] for x in P) / 109, 2), "won", round(np.mean([x[2] > 0 for x in P]), 2), "median min", round(np.median([x[7] for x in P]) / 60))
print("by sport: live rule / offer")
for g, n in collections.Counter(grp(x[4]) for x in A).most_common(9): print(f"  {g:14s} {n:4d}  {sum(x[2] for x in A if grp(x[4]) == g) / 109:+7.2f}  {sum(x[2] for x in B if grp(x[4]) == g) / 109:+7.2f}")
import datetime
print("last two weeks"); 
for x in A:
    if x[0] > 1796900000: print("  ", datetime.datetime.fromtimestamp(x[0], datetime.UTC).strftime("%d %b %H:%M"), x[4], x[6], f"ref {x[5]:.2f} cost {x[1]:.1f} gain {x[2]:+.1f} held {x[7] / 60:.0f} min, {x[8] / 3600:.1f} h before")
