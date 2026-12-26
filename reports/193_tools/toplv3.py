"""REAL purchases out of a sweep only (one order from 20 c above, or sold 20 c above within 3 seconds): his price against the first price. python toplv3.py"""
import sys
import glob, pickle, numpy as np
from common import t_by
R = pickle.load(open("toplv.pkl", "rb")); K = []
for f in sorted(glob.glob("ar_*.pkl")):
    for r in pickle.load(open(f, "rb")):
        if not r["ok"]: continue
        s, t = r["s"], r["t"]; K.append(max([(p if o == s else round(1 - p, 4)) for tt, o, side, p, n, tx in r["near"] if (side == "BUY") == (o == s) and t - 3 <= tt <= t], default=np.nan))
F = lambda k: np.array([np.nan if r[k] is None else r[k] for r in R], float); p, q, g, top, old, hold = (F(k) for k in ("p", "q", "pnl", "top", "old", "hold")); near = np.array(K); first = np.fmax(top, near)
ev = np.array([r["ev"] for r in R]); w = np.array([r["w"] for r in R]); sp = np.array([r["sp"] for r in R]); die = np.array([r["dies"] == r["s"] if r["dies"] is not None else False for r in R])
sw = (first >= p + .199) & (q >= .05); best = w == "d922ed"; game = sp != "other"; y = np.minimum(g / np.maximum(q, 1e-9), 30.)
def cell(k): return f"{'-':>31s}" if k.sum() < 8 else f"{k.sum():4d} {g[k].sum() / q[k].sum():+5.0%} eq {y[k].mean():+5.0%} t{t_by(y[k], ev[k]):4.1f}".rjust(31)
E = (.2, .3, .4, .5, .6, .7, .8, 1.01)
for nm, S in (("games, nine bots", sw & game & ~best), ("everything, nine bots", sw & ~best), ("everything, the best bot", sw & best)):
    print("==", nm, f"{S.sum()} purchases ${q[S].sum():.0f} {g[S].sum():+.0f} ({g[S].sum() / q[S].sum():+.0%})"); print("his price   " + "".join(f"first {a:g}-{b:g}".rjust(31) for a, b in zip(E, E[1:])))
    for a, b in ((0, .025), (.025, .045), (.045, .075), (.075, .11), (.11, .16), (.16, .3)): print(f"{a:g}-{b:g}".ljust(12) + "".join(cell(S & (p >= a) & (p < b) & (first >= c) & (first < d)) for c, d in zip(E, E[1:])))
def row(nm, k): print(f"  {nm:60s}{k.sum():5d} ${q[k].sum():6.0f} {g[k].sum():+7.0f} ({g[k].sum() / q[k].sum():+5.0%}) | equal stakes {y[k].mean():+5.0%} (t {t_by(y[k], ev[k]):4.1f}), plus {np.mean(g[k] > 0):.0%}")
for nm, S in (("games, nine bots", sw & game & ~best), ("games, all ten", sw & game)):
    print("==", nm); L4 = first >= .399
    row("first price from 40 c", S & L4); row("first price under 40 c", S & ~L4); row("from 40 c, his price <= 6.5 c", S & L4 & (p <= .065)); row("from 40 c, his price 6.5 - 13 c", S & L4 & (p > .065) & (p <= .13)); row("from 60 c, his price 6.5 - 13 c", S & (first >= .599) & (p > .065) & (p <= .13)); row("40 - 60 c, his price 6.5 - 13 c", S & L4 & (first < .599) & (p > .065) & (p <= .13)); row("under 40 c, his price <= 6.5 c", S & ~L4 & (p <= .065))
    row("from 40 c, one event ends it", S & L4 & die); row("from 40 c, other sides", S & L4 & ~die); row("from 40 c, NBA", S & L4 & (hold == 0)); row("from 40 c, a second of hold", S & L4 & (hold == 1))
