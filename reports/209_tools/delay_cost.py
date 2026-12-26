"""What do slow pulls cost? The later sales of the recording (so many ms after the fall), each weighted with the chance that our bid still stood then (measured on the exchange's clock by lvl_rec/lvl_an.py).
python delay_cost.py FROM TO [list]"""
import sys, pickle, numpy as np, collections
import ms_load, day_ms
from speed_ms import SKIP
P = pickle.load(open("../lvl_rec/pulls.pkl", "rb")); d = {"cheap": np.sort([x[0] for x in P if x[2] in (.06, .03)]), "mid": np.sort([x[0] for x in P if x[2] == .12])}; d["top"] = d["mid"]
if __name__ == "__main__":
    real = ms_load.load; box = {}
    def once(*a, **k):
        if "x" not in box: box["x"] = real(*a, **k)
        return box["x"]
    ms_load.load = once; day_ms.PULL = 0.; rows = day_ms.main(); typ = {m[0]: m[2] for m in box["x"][0].values()}
    rows = [r for r in rows if not (r[1] == "mid" and typ.get(r[6]) in SKIP) and not (r[1] == "top" and r[5] == "soccer")]
    print({k: f"{len(v)} pulls, median {np.median(v):.0f}, 90 % {np.quantile(v, .9):.0f} ms" for k, v in d.items()})
    still = lambda lad, ms, f: np.mean(f(d[lad]) >= ms); C = {"as measured": lambda v: v, "all 50 ms faster": lambda v: v - 50, "nothing over 200 ms": lambda v: np.minimum(v, 200), "both": lambda v: np.minimum(v - 50, 200), "100 ms slower": lambda v: v + 100}
    for lad in ("cheap", "mid", "top"):
        S = [r for r in rows if r[1] == lad and r[3] is None]; W = [r for r in rows if r[1] == lad and r[3] is not None]
        print(f"{lad:5s} first orders {len(S)} rungs ${sum(r[2] * r[4] for r in S):.1f} -> {sum(r[10] for r in S):+.1f}; later sales {len(W)} rungs ${sum(r[2] * r[4] for r in W):.1f} -> {sum(r[10] for r in W):+.1f};", " | ".join(f"{nm}: {sum(r[10] * still(lad, r[3], f) for r in W):+.1f}" for nm, f in C.items()))
        h = collections.Counter(min(9, int(r[3] // 100)) for r in W); g = collections.Counter()
        for r in W: g[min(9, int(r[3] // 100))] += r[10]
        print("       later sales by 100 ms after the fall:", " ".join(f"{k * 100}+: {h[k]} {g[k]:+.0f}" for k in sorted(h)))
