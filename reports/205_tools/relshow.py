import collections, math, pickle, sys
import numpy as np
Z = pickle.load(open("relall.pkl", "rb")); K = ("w", "speed", "D", "t", "c", "g", "g5", "eid", "cid", "s", "sp", "typ", "cum", "min", "ref", "p", "vol"); wid = np.concatenate([np.full(len(z), i) for i, z in enumerate(Z)])
A = [x for z in Z for x in z]; num = {k: np.array([x[i] for x in A], float) for i, k in enumerate(K[1:]) if k not in ("eid", "cid", "sp", "typ")}; num["w"] = wid
u = {k: np.unique(np.array([str(x[K.index(k) - 1]) for x in A]), return_inverse=True) for k in ("eid", "typ", "sp")}; ev = u["eid"][1]; DAYS = 109
def line(m, days=DAYS):
    if m.sum() < 30: return "-"
    c, g, g5 = num["c"][m].sum(), num["g"][m], num["g5"][m]; e = np.bincount(ev[m], g); e5 = np.bincount(ev[m], g5); return f"{m.sum() / days:7.1f} a day ${c / days:6.0f} -> {g.sum() / days:+6.0f} {g.sum() / c:+6.1%} t {g.sum() / math.sqrt((e ** 2).sum()):+5.1f} | 5 min later {g5.sum() / c:+6.1%} t {g5.sum() / math.sqrt((e5 ** 2).sum()):+5.1f}"
np.savez("relall.npz", **num, ev=ev, typ=u["typ"][1], sp=u["sp"][1]); pickle.dump((u["typ"][0], u["sp"][0]), open("relall_names.pkl", "wb"))
for sp, nm in ((0, "at once"), (1, "same second")):
    print(nm)
    for D in (3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40): print(f"  {D:2d} c under {line((num['speed'] == sp) & (num['D'] == D))}")
for D in (5, 10, 20):
    for sp in (0, 1):
        b = (num["speed"] == sp) & (num["D"] == D); print(f"\n{D} c under, {'same second' if sp else 'at once'}: by shares traded so far")
        for lo, hi in ((0, 1), (1, 300), (300, 1000), (1000, 3000), (3000, 10000), (10000, 50000), (50000, 1e9)): print(f"   {lo:6.0f} - {hi:9.0f} {line(b & (num['cum'] >= lo) & (num['cum'] < hi))}")
