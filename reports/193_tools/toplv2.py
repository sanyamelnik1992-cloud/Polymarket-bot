"""The strangers' purchases by the way they were hit: one order that started far above their bid, the price far above within the last seconds, or their bid standing alone. python toplv2.py"""
import sys
import collections, glob, pickle
import numpy as np
from common import t_by
R = pickle.load(open("toplv.pkl", "rb")); K = []
for f in sorted(glob.glob("ar_*.pkl")):
    for r in pickle.load(open(f, "rb")):
        if not r["ok"]: continue
        s, t = r["s"], r["t"]; near = [(p if o == s else round(1 - p, 4)) for tt, o, side, p, n, tx in r["near"] if (side == "BUY") == (o == s) and t - 3 <= tt <= t]
        hi10 = [p if o == s else 1 - p for tt, o, side, p, n, tx in r["path"] if t - 10 <= tt < t]; K.append((max(near, default=np.nan), max(hi10, default=np.nan)))
assert len(K) == len(R)
A = lambda k: np.array([r[k] for r in R], float); p, q, g, top, old, age, hold = (A(k) for k in ("p", "q", "pnl", "top", "old", "age", "hold")) if all(r["hold"] is not None for r in R) else (np.array([np.nan if r[k] is None else r[k] for r in R], float) for k in ("p", "q", "pnl", "top", "old", "age", "hold"))
ev = np.array([r["ev"] for r in R]); w = np.array([r["w"] for r in R]); sp = np.array([r["sp"] for r in R]); die = np.array([0 if r["dies"] is None else 1 if r["dies"] == r["s"] else -1 for r in R]); near = np.array([k[0] for k in K]); h10 = np.array([k[1] for k in K])
best = w == "d922ed"; ok = q >= .05; y = np.minimum(g / np.maximum(q, 1e-9), 20.); game = sp != "other"
def row(nm, k):
    k = k & ok
    if k.sum() < 12: return print(f"  {nm:58s}{k.sum():5d}")
    print(f"  {nm:58s}{k.sum():5d} ${q[k].sum():6.0f} {g[k].sum():+7.0f} ({g[k].sum() / q[k].sum():+5.0%}) | equal stakes {y[k].mean():+5.0%} (t {t_by(y[k], ev[k]):4.1f}), plus {np.mean(g[k] > 0):.0%}, median price before {np.nanmedian(old[k]):.2f}, his {np.median(p[k]):.3f}")
one = top >= p + .199; sec = ~one & (near >= p + .199); ten = ~one & ~sec & (h10 >= p + .199); alone = ~one & ~sec & ~ten
for nm, S in (("ALL without the best", ~best), ("the best", best), ("GAMES without the best", game & ~best), ("NOT GAMES without the best", ~game & ~best)):
    print("==", nm); row("one order from 20 c and more above him", S & one); row("sold 20 c above within the same 3 seconds, another order", S & sec); row("traded 20 c above within 10 seconds", S & ten); row("his bid alone near the top (none of these)", S & alone)
    row("  alone, last trade >= 20 c above him", S & alone & (old >= p + .199)); row("  alone, last trade from 50 c", S & alone & (old >= .5)); row("  alone, last trade nearer than 20 c", S & alone & (old < p + .199))
    for a, b in ((.2, .35), (.35, .5), (.5, .7), (.7, 1)): row(f"one order, its first price {a:g} - {b:g}", S & one & (top >= a) & (top < b))
    row("one order, one event ends it", S & one & (die == 1)); row("one order, other sides", S & one & (die != 1)); row("one order, from 50 c, other sides", S & one & (die != 1) & (top >= .5)); row("one order, NBA", S & one & (hold == 0))
