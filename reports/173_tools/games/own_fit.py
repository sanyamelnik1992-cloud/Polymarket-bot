"""Fit the own chance: per time-left bin a logistic regression of "home wins" on margin and the pre-game strength, then a tail calibration.
python -I own_fit.py OUT.npz FIT.pkl [FIT.pkl ...]      pre-game strength = probit of ESPN's chance BEFORE the first play (known at tip-off)."""
import pickle, sys
import numpy as np
from scipy.special import ndtri, expit, logit
EDGE = np.r_[0, 5, 10, 15, 20, 30, 40, 50, 60, 75, 90, 105, 120, 150, 180, 210, 240, 300, 360, 420, 480, 600, 720, 840, 960, 1200, 1440, 1680, 1920, 2160, 2401]
CEN = (EDGE[:-1] + EDGE[1:]) / 2

def p0_of(e):
    P = e["plays"]; w = P[np.isfinite(P[:, 1]), 1]
    return float(np.clip(w[0], .003, .997)) if len(w) else np.nan

def states(E, step=20.):
    X = []
    for g, e in enumerate(E):
        P = e["plays"]
        if len(P) < 50 or e["hs"] == e["as_"]:
            continue
        p0 = p0_of(e)
        if not np.isfinite(p0):
            continue
        P = P[np.argsort(P[:, 0], kind="stable")]; per = P[:, 4]; left = np.where(per <= 2, (2 - per) * 1200 + P[:, 5], P[:, 5]); mar = P[:, 2] - P[:, 3]
        t = np.arange(P[0, 0] + 30, P[-1, 0], step); j = np.searchsorted(P[:, 0], t, side="right") - 1
        wp = P[:, 1].copy(); 
        X.append(np.column_stack([np.full(len(t), g), mar[j], left[j], per[j] > 2, np.full(len(t), ndtri(p0)), np.full(len(t), e["hs"] > e["as_"]), wp[j]]))
    return np.concatenate(X)

def fit_bin(m, s, y, ridge=1e-3):
    A = np.column_stack([np.ones(len(m)), m, s]); b = np.array([0., .2, 1.])
    for _ in range(40):
        p = expit(A @ b); W = p * (1 - p) + 1e-9; H = (A * W[:, None]).T @ A + ridge * np.eye(3); d = np.linalg.solve(H, A.T @ (y - p) - ridge * b); b = b + np.clip(d, -2, 2)
        if np.abs(d).max() < 1e-7:
            break
    return b

def fit(S):
    B = np.zeros((len(CEN), 3))
    for i, (a, c) in enumerate(zip(EDGE[:-1], EDGE[1:])):
        k = (S[:, 2] >= a) & (S[:, 2] < c); B[i] = fit_bin(S[k, 1], S[k, 4], S[k, 5])
    return B

def raw(B, mar, left, s):
    x = np.clip(left, CEN[0], CEN[-1]); b = [np.interp(x, CEN, B[:, i]) for i in range(3)]
    return b[0] + b[1] * mar + b[2] * s                    # logit of the home side

def calib(x, y, w=None):
    """monotone map |logit| -> chance of the favoured side (pool adjacent violators on 400 quantile bins, tails only smoothed by counts)"""
    a = np.abs(x); f = (x > 0) == (y > .5); o = np.argsort(a); a, f = a[o], f[o].astype(float); n = len(a); Q = np.array_split(np.arange(n), 400)
    c = [[a[q].mean(), (1 - f[q]).sum() + .02, len(q)] for q in Q]; st = []
    for v in c:
        st.append(v[:] + [[v[0]]])
        while len(st) > 1 and st[-2][1] / st[-2][2] < st[-1][1] / st[-1][2]:
            b_ = st.pop(); a_ = st.pop(); st.append([a_[0], a_[1] + b_[1], a_[2] + b_[2], a_[3] + b_[3]])
    xs, ys = [], []
    for v in st:
        xs += [v[3][0], v[3][-1]]; ys += [v[1] / v[2]] * 2
    return np.array(xs) + np.arange(len(xs)) * 1e-9, np.array(ys)

def chance(M, mar, left, s):
    x = raw(M["B"], mar, left, s); loss = np.exp(np.interp(np.abs(x), M["cx"], np.log(M["cy"]))); return np.where(x > 0, 1 - loss, loss)

if __name__ == "__main__":
    out = sys.argv[1]; SS = [states(pickle.load(open(f, "rb"))) for f in sys.argv[2:]]
    X, Y = [], []                                             # cross-fitted logits for the calibration
    for i in range(len(SS)):
        tr = np.concatenate([S for j, S in enumerate(SS) if j != i]); B = fit(tr); S = SS[i]; X.append(raw(B, S[:, 1], S[:, 2], S[:, 4])); Y.append(S[:, 5])
    cx, cy = calib(np.concatenate(X), np.concatenate(Y)); B = fit(np.concatenate(SS)); np.savez(out, B=B, cx=cx, cy=cy)
    print("states", [len(S) for S in SS], "smallest loss share in the calibration %.5f" % cy.min()); print("coefficients by seconds left:")
    for c, b in list(zip(CEN, B))[::3]:
        print("  %6.0f  const %+.3f  a point %.3f  strength %.3f" % (c, *b))
