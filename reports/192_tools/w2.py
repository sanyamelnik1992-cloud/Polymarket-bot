"""Winter purchases by kind (exploration for a third rule; April - October 2026 stay closed)."""
import pickle, collections, time, numpy as np, sys
sys.path[:0] = ["/home/user/Polymarket-bot/reports/191_tools"]
from common import t_by
O = [x for x in pickle.load(open("wxbk.pkl", "rb")) if x[0] == .15]; ST = {}
import glob
for f in glob.glob("t_wxold_*.pkl"):
    for m in pickle.load(open(f, "rb"))[0]: ST[m["slug"]] = (m["start"], m["end"], m["closed"], m["vol"])
def show(nm, key, P):
    g = collections.defaultdict(list)
    for p in P: g[key(p)].append(p)
    for k in sorted(g):
        x = g[k]; c, y = sum(p[3] for p in x), np.array([p[4] for p in x]); print(f"  {nm:26s} {str(k):14s} n {len(x):4d}  in ${c:7.1f}  gain ${y.sum():+8.1f} ({y.sum() / c:+.0%}, t {t_by(y, [p[6] for p in x]):4.1f})  plus {np.mean(y > 0):.0%}")
for sd, nm in (("0", "YES"), ("1", "NO")):
    P = [x for x in O if x[7][-1] == sd]; print(nm, len(P)); 
    show("h to the listed end", lambda p: next(h for h in (0, 6, 12, 18, 24, 36, 48, 72, 999) if (ST[p[7][:-1]][1] - p[2]) / 3600 < h), P)
    show("h since the opening", lambda p: next(h for h in (.5, 1, 2, 6, 12, 24, 48, 999) if (p[2] - ST[p[7][:-1]][0]) / 3600 < h), P)
    show("old price", lambda p: int(p[8] * 10) / 10, P)
    show("volume of the market k$", lambda p: next(h for h in (1, 3, 10, 30, 100, 1e9) if ST[p[7][:-1]][3] / 1000 < h), P)
    show("shares bought", lambda p: next(h for h in (10, 20, 50, 100, 200, 1e9) if p[3] / p[1] < h), P)
print("kinds", collections.Counter(p[7].split("-on-")[0] for p in O).most_common(12))
for p in sorted(O, key=lambda p: -p[4])[:12]: print(time.strftime("%d %b %y %H:%M:%S", time.gmtime(p[2])), f"${p[3]:.1f} -> {p[4]:+.1f} (held {p[5]:+.1f}) old {p[8]:.2f} at {p[1]} back {p[10] and round(p[10])} s left {(ST[p[7][:-1]][1] - p[2]) / 3600:.1f} h opened {(p[2] - ST[p[7][:-1]][0]) / 3600:.1f} h ago {p[7]}")
