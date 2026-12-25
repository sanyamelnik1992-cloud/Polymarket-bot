"""Rules A and C with the OWN chance (score, clock, pre-game strength; fitted on 2023-24 and 2024-25 only).  python -I own_eval.py own.npz LAG R1.pkl [R2.pkl]"""
import pickle, sys
import numpy as np
from scipy.special import ndtri
import importlib.util
sp = importlib.util.spec_from_file_location("own_fit", __file__.replace("own_eval.py", "own_fit.py")); of = importlib.util.module_from_spec(sp); sp.loader.exec_module(of)
M = dict(np.load(sys.argv[1])); lag = float(sys.argv[2]); FEE = .05
R = {"A": (.98, .01, .90, .985), "C": (.99, .005, .95, .995), "B": (.95, .02, .80, .97)}
rows = []
for f in sys.argv[3:]:
    rows += pickle.load(open(f, "rb"))
def own(r):
    sgn = 1 if r["home0"] else -1; p0 = r["ph"][0] if r["home0"] else 1 - r["ph"][0]; p0 = float(np.clip(p0, .003, .997))
    x = of.chance(M, sgn * r["mar"], r["left"], ndtri(p0)); return x if r["home0"] else 1 - x
# calibration on the unseen seasons: one state a minute of wall clock
P, E, Y = [], [], []
for r in rows:
    o = own(r); r["po"] = o; t = np.arange(r["w"][0] + 30, r["w"][-1], 60.); j = np.searchsorted(r["w"], t, side="right") - 1
    y = r["win"] == 0; P.append(o[j]); E.append(r["ph"][j]); Y.append(np.full(len(t), y))
P, E, Y = map(np.concatenate, (P, E, Y))
def tab(p, name):
    q = np.maximum(p, 1 - p); l = np.where(p > .5, ~Y, Y); s = []
    for a, b in ((.95, .97), (.97, .98), (.98, .985), (.985, .99), (.99, .995), (.995, .999), (.999, 1.01)):
        k = (q >= a) & (q < b); s.append(f"{a:.3f}: {100*(1-q[k]).mean():.2f}->{100*l[k].mean():.2f}% n{k.sum()}")
    print(name, " | ".join(s)); eps = 1e-6; pp = np.clip(p, eps, 1 - eps); print("   log loss %.5f" % -np.mean(np.where(Y, np.log(pp), np.log(1 - pp))))
tab(E, "ESPN"); tab(P, "OWN "); tab((P + E) / 2, "MEAN")
def bets(key, names):
    B = []
    for r in rows:
        j = np.searchsorted(r["w"], r["t"] - lag, side="right") - 1; ok = (j >= 0) & (r["t"] < r["w"][-1]); j = np.maximum(j, 0)
        c = {"espn": r["ph"], "own": r["po"], "mean": (r["po"] + r["ph"]) / 2, "min": None}[key]
        if key == "min":
            a, b = r["ph"][j], r["po"][j]; f0 = np.where(r["side"] == 0, np.minimum(a, b), np.minimum(1 - a, 1 - b))
        else:
            f0 = np.where(r["side"] == 0, c[j], 1 - c[j])
        px = r["px"]; net = f0 - px - FEE * px * (1 - px); k = np.zeros(len(px), bool)
        for n in names:
            F, m, lo, hi = R[n]; k |= ok & (f0 >= F) & (px >= lo) & (px <= hi) & (net >= m)
        if k.any():
            i = int(np.argmax(k)); x = r["side"][i] == r["win"]; p = px[i]; B.append((float(x) - p - FEE * p * (1 - p), x, 1 - f0[i], p, r["day"], r["slug"]))
    return B
for key in ("espn", "own", "mean", "min"):
    for names in (("A",), ("C",), ("A", "C"), ("B",)):
        B = bets(key, names); p = np.array([b[0] for b in B]); l = sum(not b[1] for b in B); t = p.mean() / (p.std(ddof=1) / len(p) ** .5)
        print(f"LAG {lag:.0f} {key:5s} {'+'.join(names):4s} {len(B):5d} bets {l:3d} lost (promised {sum(b[2] for b in B):5.1f}, price {sum(1-b[3] for b in B):5.1f}) {100*p.mean():+5.2f} c t {t:+5.1f}")
