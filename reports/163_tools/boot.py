"""The bets of 200 real tape days (rule: chance by history >= F, margin >= E, one bet a level, z rule of the bot) laid on EVERY day since January 2023: how often do bets lose, how many
together, what does a month look like. usage: boot.py KLINES REPORTS161 FAIR_OLD FAIR_NEW F E SHARES OPEN"""
import datetime
import os
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, sys.argv[2])
import hist
hist.dl = sys.argv[1]
SY = {"bit": "BTCUSDT", "eth": "ETHUSDT", "sol": "SOLUSDT", "xrp": "XRPUSDT"}
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "moves120.pkl")


def moves(sym):
    t0, c = hist.load(sym)
    lc = np.log(c)
    r = np.diff(lc, prepend=np.nan)
    r2, ok = np.where(np.isfinite(r), r * r, 0.0), np.isfinite(r).astype(float)
    cs, cn = np.cumsum(r2), np.cumsum(ok)

    def rms(i, w):
        return np.sqrt((cs[i] - cs[i - w]) / np.maximum(cn[i] - cn[i - w], 1) / 60)
    out, d = {}, datetime.date(2023, 1, 3)
    while d <= datetime.date(2026, 12, 22):
        E = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=hist.NY).timestamp())
        ie = (E - 60 - t0) // 60
        i = ie - np.arange(120, 0, -1)
        if np.isfinite(lc[i]).all() and np.isfinite(lc[ie]):
            s = np.maximum(rms(i, 360), .87 * rms(i, 60))
            out[d] = (lc[ie] - lc[i]) / (s * np.sqrt(np.arange(7200, 0, -60.0)))
        d += datetime.timedelta(days=1)
    return out


if __name__ == "__main__":
    F, EM, SH, OPEN = (float(x) for x in sys.argv[5:9])
    if os.path.exists(CACHE):
        M = pickle.load(open(CACHE, "rb"))
    else:
        with ProcessPoolExecutor(4) as ex:
            M = dict(zip(SY, ex.map(moves, SY.values())))
        pickle.dump(M, open(CACHE, "wb"))
    days = sorted(set.intersection(*(set(m) for m in M.values())))
    X = {c: np.array([M[c][d] for d in days]) for c in SY}
    bets = []
    nd = 0
    for f in sys.argv[3:5]:
        d = pd.read_pickle(f)
        nd += d.E.nunique()
        z = np.minimum(np.abs(d.zl), np.abs(d.zh))
        d = d[(d.p >= .95) & (d.p <= .9901) & (d.fair >= F) & (d.edge >= EM) & (d.tau > 60) & (z >= np.where(d.kind == "above", 3.0, 2.5))].sort_values("t").drop_duplicates(["cid", "out"])
        for E, g in d.groupby("E"):
            used, spent, b = set(), 0.0, []
            for x in g.itertuples():
                yes_side = x.out == "Yes"
                inside = x.zl <= 0 < x.zh
                L = {(x.coin, float(v)) for v in (x.lo, x.hi) if v and np.isfinite(float(v)) and (yes_side or inside or (float(v) == float(x.lo)) == (x.zl > 0))}
                if L & used or spent + SH * x.p > OPEN + 1:
                    continue
                used |= L
                spent += SH * x.p
                b.append((x.coin, int(np.clip(120 - x.tau / 60, 0, 119)), x.zl, x.zh, yes_side, x.p, x.won))
            bets.append(b)
    nb = sum(len(b) for b in bets)
    real = sum(SH * (b[6] - b[5] - .01 * b[5] * (1 - b[5])) for bb in bets for b in bb)
    print(f"tape days {nd}, days with bets {len(bets)}, bets {nb}, lost on the tape {sum(b[6] < .5 for bb in bets for b in bb)}, result {real:+.1f}$ = {30*real/nd:+.1f}$ a month")
    P = np.zeros((len(days), nd))                    # days without a bet stay 0
    L = np.zeros((len(days), nd), int)
    for j, bb in enumerate(bets):
        for coin, m, zl, zh, yes, p, _ in bb:
            x = X[coin][:, m]
            won = ((x >= zl) & (x < zh)) == yes
            P[:, j] += SH * (won - p - .01 * p * (1 - p))
            L[:, j] += ~won
    yr = np.array([d.year for d in days])
    print(f"on every day of {days[0]} .. {days[-1]} ({len(days)} days x {nd} tape days): a bet loses {100*L.sum()/(nb*len(days)):.3f} % (1 in {nb*len(days)/max(1, L.sum()):.0f}); mean {30*P.mean():+.2f}$ a month")
    print("  by year:", {int(y): f"{30*P[yr == y].mean():+.1f}$/month, lost 1 in {nb*(yr == y).sum()/max(1, L[yr == y].sum()):.0f}" for y in sorted(set(yr))})
    print("  days with a loss: %.2f %%, with 2+ losses %.3f %%, 3+ %.3f %%" % tuple(100 * (L >= k).mean() for k in (1, 2, 3)))
    print("  worst day of all combinations %.0f$; 1 in 1000 days: %.0f$; 1 in 100: %.1f$" % (P.min(), np.quantile(P, .001), np.quantile(P, .01)))
    rng = np.random.default_rng(1)
    # months: 30 consecutive historical days, each with a random tape day
    k = rng.integers(0, len(days) - 30, 20000)
    q = np.array([P[a + np.arange(30), rng.integers(0, nd, 30)].sum() for a in k])
    print(f"  a month: mean {q.mean():+.1f}$, median {np.median(q):+.1f}$, 5 % worst below {np.quantile(q, .05):+.1f}$, 1 % below {np.quantile(q, .01):+.1f}$, negative {100*(q < 0).mean():.0f} %")
    w = np.array([P[a + np.arange(30), rng.integers(0, nd, 30)].cumsum() for a in k[:4000]])
    dd = (np.maximum.accumulate(np.c_[np.zeros(len(w)), w], 1)[:, 1:] - w).max(1)
    print(f"  deepest fall within a month: median {np.median(dd):.0f}$, 5 % above {np.quantile(dd, .95):.0f}$, 1 % above {np.quantile(dd, .99):.0f}$")
