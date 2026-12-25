"""Trees of model_spread.pkl / model_total.pkl -> one npz of plain arrays (no scikit-learn needed to use them).  python3 export.py OUT.npz"""
import pickle, sys, time
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/pylib")
import numpy as np
out = {}
for kind in ("spread", "total"):
    M = pickle.load(open(f"model_{kind}.pkl", "rb")); T = [p[0].nodes for p in M._predictors]; n = max(len(t) for t in T); k = len(T)
    f, th, l, r, v = np.zeros((k, n), np.int8), np.zeros((k, n), np.float32), np.zeros((k, n), np.int16), np.zeros((k, n), np.int16), np.zeros((k, n), np.float32)
    for i, t in enumerate(T):
        m = len(t); leaf = t["is_leaf"].astype(bool); ix = np.arange(m)
        f[i, :m] = np.where(leaf, 0, t["feature_idx"]); th[i, :m] = np.where(leaf, 0, t["num_threshold"]); l[i, :m] = np.where(leaf, ix, t["left"]); r[i, :m] = np.where(leaf, ix, t["right"]); v[i, :m] = np.where(leaf, t["value"], 0)
        assert not t["is_categorical"].any() and m < 32000
    depth = max(int(t["depth"].max()) for t in T)
    out |= {f"{kind}_f": f, f"{kind}_th": th, f"{kind}_l": l, f"{kind}_r": r, f"{kind}_v": v, f"{kind}_base": np.float64(np.ravel(M._baseline_prediction)[0]), f"{kind}_depth": depth}
    print(kind, k, "trees", n, "nodes", "depth", depth)
np.savez_compressed(sys.argv[1], **out)
class LM:
    def __init__(s, path):
        z = np.load(path); s.m = {k: tuple(z[f"{k}_{x}"] for x in ("f", "th", "l", "r", "v", "base", "depth")) for k in ("spread", "total")}
    def p(s, kind, X):
        f, th, l, r, v, base, depth = s.m[kind]; X = np.asarray(X, np.float32); n, k = len(X), len(f); T = np.arange(k)[None, :]; i = np.zeros((n, k), int); R = np.arange(n)[:, None]
        for _ in range(int(depth)):
            i = np.where(X[R, f[T, i]] <= th[T, i], l[T, i], r[T, i])
        return 1 / (1 + np.exp(-(float(base) + v[T, i].sum(1, dtype=np.float64))))
L = LM(sys.argv[1]); g = np.random.default_rng(0); n = 20000
for kind in ("spread", "total"):
    M = pickle.load(open(f"model_{kind}.pkl", "rb"))
    d = np.round(g.normal(0, 12, n)) + .5; left = np.round(g.random(n) * 2400); ot = (g.random(n) < .05) & (left <= 300)
    X = np.column_stack([d, left, g.normal(0, 1, n), np.round(g.normal(0, 10, n)), ot]) if kind == "spread" else np.column_stack([d, left, 3 + g.random(n) * 2, np.abs(np.round(g.normal(0, 10, n))), ot])
    a, b = M.predict_proba(X)[:, 1], np.concatenate([L.p(kind, X[i:i + 1000]) for i in range(0, n, 1000)]); print(kind, "largest difference", np.abs(a - b).max(), "in logit", np.abs(np.log(a / (1 - a)) - np.log(b / (1 - b))).max())
t = time.perf_counter()
for _ in range(100): L.p("spread", X[:40])
print("40 lines:", round((time.perf_counter() - t) * 10, 2), "ms")
