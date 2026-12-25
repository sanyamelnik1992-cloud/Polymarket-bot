"""Chance of the chasing side by runs needed, balls left and wickets in hand (20-over matches; 50-over ones apart).
python -I fit.py dl_sheet.npz OUT.npz TRAIN_BEFORE(yyyymm) OVERS     -> grid table P[r, b, w] for men and women, checked on the matches from TRAIN_BEFORE on"""
import sys, time
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/pylib")
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier as H
A = np.load(sys.argv[1])["A"]; OUT, cut, OV = sys.argv[2], int(sys.argv[3]), int(sys.argv[4]); t0 = time.time()
A = A[(A[:, 5] == OV) & (A[:, 9] == 0)]                                     # without rain rules
m, r, b, w, y, fem, ym = A[:, 0], A[:, 1], A[:, 2], A[:, 3], A[:, 4], A[:, 6], A[:, 7]
live = (r > 0) & (b > 0) & (w > 0)
def X(r, b, w, fem):
    r, b, w = r.astype(float), b.astype(float), w.astype(float); rpb = r / np.maximum(b, 1)
    return np.column_stack([r, b, w, rpb, (r - 1.25 * b) / np.sqrt(np.maximum(b, 1)), fem])
tr = live & (ym < cut); te = live & (ym >= cut)
M = H(max_iter=160, learning_rate=.09, max_leaf_nodes=31, min_samples_leaf=800, l2_regularization=5., monotonic_cst=[-1, 1, 1, -1, -1, 0], random_state=1, early_stopping=False)
rng = np.random.default_rng(1); s = np.nonzero(tr)[0]; s = s[rng.random(len(s)) < .3]; M.fit(X(r[s], b[s], w[s], fem[s]), y[s])
p = M.predict_proba(X(r[te], b[te], w[te], fem[te]))[:, 1]; yy, mm = y[te], m[te]
print(f"train matches {len(np.unique(m[tr]))} test {len(np.unique(mm))} rows {tr.sum()} / {te.sum()}  {time.time()-t0:.0f} s")
fav = np.maximum(p, 1 - p); ok = (p > .5) == (yy == 1)
print("test, every ball: chance of the favourite -> lost %  (promised %) balls / matches; first ball of a match in the band")
for lo, hi in ((.5, .7), (.7, .9), (.9, .95), (.95, .97), (.97, .98), (.98, .985), (.985, .99), (.99, .995), (.995, .998), (.998, 1.01)):
    k = (fav >= lo) & (fav < hi)
    if k.any():
        i = np.nonzero(k)[0]; _, f = np.unique(mm[i], return_index=True); j = i[f]
        print(f"  {lo:.3f}-{hi:.3f}: {100*(1-ok[k].mean()):5.2f}% ({100*(1-fav[k].mean()):5.2f}%) {k.sum():7d} / {len(j):5d} | first: {100*(1-ok[j].mean()):5.2f}% ({100*(1-fav[j].mean()):5.2f}%) lost {int((1-ok[j]).sum())} | chasing side fav: {100*(1-ok[k & (p > .5)].mean()) if (k & (p > .5)).any() else -1:5.2f}%  defending: {100*(1-ok[k & (p < .5)].mean()) if (k & (p < .5)).any() else -1:5.2f}%")
rr, bb, ww = np.meshgrid(np.arange(0, 301 if OV == 20 else 451), np.arange(0, OV * 6 + 1), np.arange(0, 11), indexing="ij"); T = []
for fe in (0, 1):
    q = M.predict_proba(X(rr.ravel(), bb.ravel(), ww.ravel(), np.full(rr.size, fe)))[:, 1].reshape(rr.shape); q[0] = 1.; q[1:, 0] = 0.; q[1:, :, 0] = 0.; T.append(q)
np.savez_compressed(OUT, P=np.array(T, dtype=np.float32)); print(OUT, np.array(T).shape, f"{time.time()-t0:.0f} s")
