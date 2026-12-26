"""What the purchases in the weather markets look like. python w1.py [from] [to]"""
import pickle, collections, time, sys, re, numpy as np
P = pickle.load(open("P_weather.pkl", "rb")); lo, hi = (sys.argv + ["2026-01-01", "2027-01-01"])[1:3] if len(sys.argv) > 2 else ("2026-01-01", "2027-01-01")
D = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))
P = [p for p in P if lo <= D(p[0]) < hi]; print(len(P))
def show(nm, key):
    g = collections.defaultdict(list)
    for p in P: g[key(p)].append(p)
    for k in sorted(g): x = g[k]; c, y = sum(p[1] for p in x), sum(p[2] for p in x); print(f"{nm:10s} {str(k):22s} n {len(x):4d}  in ${c:7.1f}  gain ${y:+8.1f} ({y / c:+.0%})  plus {np.mean([p[2] > 0 for p in x]):.0%}")
show("side", lambda p: "Yes" if p[7][-1] == "0" else "No"); show("old price", lambda p: int(p[8] * 10) / 10); show("hours left", lambda p: [6, 12, 18, 24, 36, 48, 72, 999][next(i for i, h in enumerate((6, 12, 18, 24, 36, 48, 72, 999)) if p[6] / 3600 < h)]); show("price", lambda p: p[9]); show("hour UTC", lambda p: time.gmtime(p[0]).tm_hour // 4 * 4)
for p in sorted(P, key=lambda p: -abs(p[2]))[:14]: print(time.strftime("%d %b %H:%M:%S", time.gmtime(p[0])), f"${p[1]:.1f} -> {p[2]:+.1f} (held {p[3]:+.1f}) old {p[8]:.2f} at {p[9]} left {p[6] / 3600:.1f} h {p[7]}")
