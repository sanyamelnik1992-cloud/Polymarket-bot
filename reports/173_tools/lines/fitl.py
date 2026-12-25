"""Chance that the final margin / total beats a line, from the score, the time left and the strength before the tip-off.  python fitl.py spread|total   -> model_<kind>.pkl
fit: men's college games of 2023-24 and 2024-25; checked on 2025-26 (no prices involved)"""
import pickle, sys, time
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/pylib")
import numpy as np
from scipy.special import ndtri
from sklearn.ensemble import HistGradientBoostingClassifier as H
kind = sys.argv[1]; t0 = time.time(); rng = np.random.default_rng(3); EV = "/tmp/claude-0/s/591621585521/scratchpad/night/espn/dl/"
def states(E, step):
    X = []
    for g, e in enumerate(E):
        P = e["plays"]
        if len(P) < 50 or e["hs"] == e["as_"]: continue
        w = P[np.isfinite(P[:, 1]), 1]
        if not len(w): continue
        s = ndtri(np.clip(w[0], .003, .997)); P = P[np.argsort(P[:, 0], kind="stable")]; per = P[:, 4]; left = np.where(per <= 2, (2 - per) * 1200 + P[:, 5], P[:, 5])
        t = np.arange(P[0, 0] + 300, P[-1, 0], step) + rng.random() * step; t = t[t < P[-1, 0]]; j = np.searchsorted(P[:, 0], t, side="right") - 1
        X.append(np.column_stack([np.full(len(t), g), P[j, 2], P[j, 3], left[j], per[j], np.full(len(t), s), np.full(len(t), e["hs"]), np.full(len(t), e["as_"])]))
    return np.concatenate(X)
def rows(S, k, wide):
    """k random lines per state; returns features, outcome, game"""
    S = np.repeat(S, k, axis=0); n = len(S); m, tot, left, ot = S[:, 1] - S[:, 2], S[:, 1] + S[:, 2], S[:, 3], S[:, 4] > 2
    if kind == "spread":
        sd = 1.5 + .42 * np.sqrt(left + 5); d = np.round(rng.normal(0, 1, n) * sd * wide) + .5; y = (S[:, 6] - S[:, 7]) > m - d; X = np.column_stack([d, left, S[:, 5], m, ot])           # home margin has to end above m - d
    else:
        el = np.where(ot, 2400 + (S[:, 4] - 2) * 300 - left, 2400 - left); exp = left * .062; sd = 2.5 + .33 * np.sqrt(left + 5); d = np.round(-exp + rng.normal(0, 1, n) * sd * wide) + .5
        y = (S[:, 6] + S[:, 7]) > tot - d; X = np.column_stack([d, left, tot / np.maximum(el, 60) * 60, np.abs(m), ot])                                                                       # the final total has to end above tot - d
    return X, y.astype(int), S[:, 0]
E = [e for y in ("24", "25") for e in pickle.load(open(EV + f"es_cbb{y}.pkl", "rb"))]; S = states(E, 45.); X, y, g = rows(S, 3, 1.6); k = rng.random(len(X)) < 1.6e6 / len(X); X, y = X[k], y[k]
print(kind, len(E), "games", len(X), "rows", f"{time.time()-t0:.0f} s", flush=True)
mono = [1, 0, 1, 0, 0] if kind == "spread" else [1, 0, 1, 0, 0]
M = H(max_iter=250, learning_rate=.09, max_leaf_nodes=41, min_samples_leaf=400, l2_regularization=5., monotonic_cst=mono, random_state=1, early_stopping=False).fit(X, y); pickle.dump(M, open(f"model_{kind}.pkl", "wb")); print(f"fit {time.time()-t0:.0f} s", flush=True)
E = pickle.load(open(EV + "es_cbb26.pkl", "rb")); S = states(E, 60.); X, y, g = rows(S, 2, 1.6); p = M.predict_proba(X)[:, 1]; fav = np.maximum(p, 1 - p); ok = (p > .5) == (y == 1); left = X[:, 1]
print("check on 2025-26:", len(E), "games")
for lo, hi in ((.5, .7), (.7, .9), (.9, .95), (.95, .97), (.97, .98), (.98, .985), (.985, .99), (.99, .995), (.995, .998), (.998, 1.01)):
    k = (fav >= lo) & (fav < hi)
    print(f"  {lo:.3f}-{hi:.3f}: lost {100*(1-ok[k].mean()):5.2f}% ({100*(1-fav[k].mean()):5.2f}% promised) n {k.sum():7d} | above the line: {100*(1-ok[k&(p>.5)].mean()):5.2f}%  below: {100*(1-ok[k&(p<.5)].mean()):5.2f}% | left > 600 s {100*(1-ok[k&(left>600)].mean()) if (k&(left>600)).any() else -1:5.2f}%  120-600 {100*(1-ok[k&(left>120)&(left<=600)].mean()) if (k&(left>120)&(left<=600)).any() else -1:5.2f}%  < 120 {100*(1-ok[k&(left<=120)].mean()) if (k&(left<=120)).any() else -1:5.2f}%")
print(f"{time.time()-t0:.0f} s")
