"""Dollars a day of the frozen rule at N shares a signal: entry = S-ask prints in [.65, .85) within an hour from the entry until N shares are collected, exit = resting ask at .93 filled when N shares were printed above it, else payout.
python3 -I money.py SET(75|f)   -> pickles money_<per>_<N>.pkl"""
import os, sys, pickle; os.environ["PACK"] = sys.argv[1]; sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/night/agents/deadline/")
import engine as e, pandas as pd, numpy as np, datetime as dt
from engine import *
OCT = dt.datetime(2026, 10, 1, tzinfo=dt.timezone.utc).timestamp()
bk = pickle.load(open(e.D + "books_1630.pkl", "rb")); B, NOW = bk["B"], bk["t"]


def trades(x, N, target=.93):
    out = []
    for r in x.itertuples():
        a, b = off[r.i], off[r.i + 1]; t, ps, kd, sz = t_[a:b], p_[a:b], k_[a:b], s_[a:b]
        z0, z1 = np.searchsorted(t, r.te), np.searchsorted(t, r.te + 3600, side="right")
        j = z0 + np.where((kd[z0:z1] == 1) & (ps[z0:z1] >= .65) & (ps[z0:z1] < .85))[0]
        c = np.cumsum(sz[j]); g = np.minimum(sz[j], np.maximum(0, N - (c - sz[j]))); g = np.floor(g + 1e-6)
        sh = g.sum()
        if sh < 5: j, g, sh = np.array([r.row - a]), np.array([5.]), 5.
        px = (g * ps[j]).sum() / sh; tl = t[j[g > 0][-1]]
        fee = (g * r.feer * ps[j] * (1 - ps[j])).sum()
        z = np.searchsorted(t, tl + 5)
        q = np.cumsum(np.where((kd[z:] == 1) & (ps[z:] > target + .0005), sz[z:], 0.)); i = np.searchsorted(q, sh)
        op = np.isnan(r.happened) if r.happened == r.happened or True else False
        if i < len(q): got, to, how = target, t[z + i], "T"
        elif not (r.happened != r.happened): got, to, how = 1. - r.happened, max(r.closedTs, tl + 600), "H"
        else:
            bb = B.get((r.id, 0 if r.inv else 1)); bid = bb["bids"][0][0] if bb and bb["bids"] else 0.
            got, to, how = bid - r.feer * bid * (1 - bid), NOW, "O"
        cost = sh * px + fee
        out.append(dict(te=r.te, tout=to, sh=sh, px=px, cost=cost, pnl=sh * got - cost, how=how, theme=r.theme[:40], topic=r.topic, per=r.per, q=r.q, T=r.T, h=r.h))
    return pd.DataFrame(out)


def limit(d, kt=6):
    """one open position per theme, at most kt per topic"""
    d = d.sort_values("te"); keep, op = [], []
    for r in d.itertuples():
        op = [o for o in op if o[0] > r.te]
        if any(o[1] == r.theme for o in op) or sum(o[2] == r.topic for o in op) >= kt: continue
        op.append((r.tout, r.theme, r.topic)); keep.append(r.Index)
    return d.loc[keep]


def rep(nm, d, t0, t1, N):
    days = (t1 - t0) / DAY; f = lambda a, s: dt.datetime.fromtimestamp(a, dt.timezone.utc).strftime(s)
    ev = sorted([(a, c) for a, c in zip(d.te, d.cost)] + [(a, -c) for a, c in zip(d.tout, d.cost)]); cur = mx = area = 0.; last = ev[0][0]
    for a, c in ev: area += cur * (a - last); cur += c; mx = max(mx, cur); last = a
    big = d.pnl < -.5 * d.cost
    da, wk, mo = (d.groupby([f(a, s) for a in d.tout]).pnl.sum() for s in ("%Y-%m-%d", "%G-%V", "%Y-%m"))
    e_ = 100 * d.pnl.sum() / d.sh.sum()
    print(f"{nm:22s} N {N:3d}: {len(d):4d} trades ({len(d)/days:.2f} a day), {int(big.sum()):3d} full losses, mean {d.sh.mean():5.1f} sh, {e_:5.2f} c a share, {100*d.pnl.sum()/d.cost.sum():5.1f} % | ${d.pnl.sum():7.0f} = ${d.pnl.sum()/days:5.2f} a day | tied ${area/(t1-t0):5.0f} on average, ${mx:5.0f} at most, {((d.tout-d.te)*d.cost).sum()/d.cost.sum()/DAY:.1f} d | worst day ${da.min():.0f} ({da.idxmin()}), week ${wk.min():.0f}, month ${mo.min():.0f}; months plus {int((mo>0).sum())}/{len(mo)}")


if __name__ == "__main__":
    ts = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp()
    P = {"A": (ts(2024, 10, 1), ts(2026, 4, 30)), "B": (ts(2026, 5, 1), ts(2026, 9, 30)), "C": (ts(2026, 10, 1), ts(2026, 12, 23)), "F": (ts(2026, 10, 1), NOW)}
    for k in ("ABC" if sys.argv[1] == "75" else "F"):
        x = e.dip(e.rows(k), 75, 3, .65, .85, .9, lag=60)
        if k in "CF": x = x[x.te >= OCT]
        for N in (10, 50):
            d = trades(x, N); d.to_pickle(e.D + f"money_{k}_{N}.pkl")
            rep(k + " all signals", d, *P[k], N); rep(k + " one a theme, 6 a topic", limit(d), *P[k], N)
