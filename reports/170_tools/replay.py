"""Report 170: the code of the paper bot (pmbot/stocks.py) on the public trades of 1 May - 23 Dec 2026. No network.
python3 -W ignore reports/170_tools/replay.py DATA_DIR MODE [LAG]      DATA_DIR: out/markets.json, dl/mat.pkl, dl/tr/trades.pkl, dl/bn/<SYMBOL>.npy

MODE perp   price and minute path from Binance's stock perpetuals moved onto yesterday's last regular price, LAG (60) seconds old = the study's own check
     mixed  price as before, minute path and usual day from the stock itself = the live bot with a bad price
     real   price and path of the stock itself, the last finished minute = the live bot (also the S&P 500 index and its fund, which have no perpetual here)
Every offer = the first public purchase of a side at a price the rule accepts; one a market and group ("main" = asks 0.95-0.99, "cheap" = 0.50-0.95)."""
import json
import multiprocessing as mp
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from pmbot import stocks as S                                  # noqa: E402

D, MODE = sys.argv[1], sys.argv[2]
LAG = int(sys.argv[3]) if len(sys.argv) > 3 else (60 if MODE != "real" else 2)
C = S.Cfg()
NAME = {"spx": "spx", "spy": "usa500-etf", "usa500": "usa500", "usa500-etf": "usa500-etf"}


def bars(u, X):
    """(price as seen, path for the usual day) days x 390"""
    M = X["R"][{"usa500": "spx", "usa500-etf": "spy"}.get(u, u)]["M"]
    if MODE == "real":
        return M, M
    x = np.load(os.path.join(D, "dl/bn", u.upper() + ".npy"))
    t, p = x[:, 0] / 1000 + 60, x[:, 4]
    q = (np.asarray(X["opens"])[:, None] + 60 * (np.arange(S.N) + 1)).astype(float)
    j = np.searchsorted(t, q, "right") - 1
    P = np.where((j >= 0) & (q - t[np.maximum(j, 0)] < 300), p[np.maximum(j, 0)], np.nan)
    O = np.full(P.shape, np.nan)
    O[1:] = M[:-1, 389:390] * P[1:] / P[:-1, 389:390]
    return O, (P if MODE == "perp" else M)


def one(u):
    X = pd.read_pickle(os.path.join(D, "dl/mat.pkl"))
    days = X["days"]
    O, P = bars(u, X)
    M = X["R"][{"usa500": "spx", "usa500-etf": "spy"}.get(u, u)]["M"]
    mk = {}
    for m in MK:
        if m["u"] == u and m["f"] in S.EXAM_F and m["win"] in (0, 1) and TR.get(m["cid"]):
            mk.setdefault(time.strftime("%Y-%m-%d", time.gmtime(m["end"])), []).append(m)
    model, cur, out = S.Model(C.model), S.Curve(np.zeros(S.N), np.zeros(S.N), 0.0), []
    err = (C.err_bp if u.upper() not in ("SPY", "SPX", "USA500", "USA500-ETF", "NFLX") else C.err1_bp) / 1e4
    for i, day in enumerate(days):
        full = np.isfinite(P[i]).all()
        if i >= 12 and full and S.traded(day):
            o, T = S.session(day)
            sig = {}
            for m in mk.get(day, ()):
                if m["end"] != T:
                    continue
                q = {"u": NAME.get(u, u), "f": m["f"], "lo": m["lo"] or None, "hi": m["hi"] if m["f"] == "hit" or (m["hi"] or 1e18) < 1e17 else None}
                if m["f"] == "ud":
                    q["lo"] = q["hi"] = None
                memo, got = {}, set()
                for t, buy, k, n, p, *_ in sorted(TR[m["cid"]], key=lambda x: x[0]):
                    if not o + C.first_s + LAG < t < T - C.last_s:
                        continue
                    side, ask = (k, p) if buy > 0 else (1 - k, 1 - p)
                    g = S.group(round(ask, 4), C)
                    if not g or g in got or ask > C.ask_hi + 1e-9 or (m["f"] in S.HIT and side == 0):
                        continue
                    mi = int((t - LAG - o) // 60) - 1
                    if mi not in memo:
                        if mi not in sig:
                            sig[mi] = (O[i, mi] * 1.0, np.hypot(cur.sigma(P[i, :mi + 1]), err))
                        s, sg = sig[mi]
                        memo[mi] = model.chance(q, s, sg, S.N - 1 - mi, M[i - 1, 389]) if np.isfinite(s) and np.isfinite(sg) else None
                    if memo[mi] is None:
                        continue
                    ch = memo[mi][0] if side == 0 else 1 - memo[mi][0]
                    if S.worth(ch, round(ask, 4), S.FEE, C):
                        fee = S.FEE * ask * (1 - ask)
                        out.append((m["cid"], m["ev"], m["f"], u, day, t, T - t, side, round(ask, 4), n, ch, int(side == m["win"]), fee, memo[mi][1], g))
                        got.add(g)
        if full:
            cur.add(P[i])
    return out


def stat(b, nm):
    if not len(b):
        return
    g = 100 * (b.won - b.ask - b.fee)
    d = g.groupby(b.day).sum()
    n, bad, mu = len(b), int((b.won == 0).sum()), g.mean()
    se = np.sqrt(((d - mu * b.groupby("day").size()) ** 2).sum()) / n
    print(f"{nm:44s} n {n:5d}  lost {bad:3d} ({100 * bad / n:.2f} %, model {100 * (1 - b.ch).mean():.2f}, priced {100 * (1 - b.ask - b.fee).mean():.2f})  {mu:+.2f} c  t {mu / se:+.1f}  plus days {(d > 0).mean():.0%}")


if __name__ == "__main__":
    t0 = time.time()
    MK = json.load(open(os.path.join(D, "out/markets.json")))
    TR = pickle.load(open(os.path.join(D, "dl/tr/trades.pkl"), "rb"))
    us = [u for u in S.STOCKS if u not in ("usa500", "usa500-etf", "spx")] + (["spx", "spy", "usa500", "usa500-etf"] if MODE == "real" else [])
    with mp.get_context("fork").Pool(4) as pool:
        r = [x for y in pool.imap_unordered(one, us) for x in y]
    b = pd.DataFrame(r, columns="cid ev f u day t left side ask size ch won fee dir g".split()).sort_values("t")
    b.to_pickle(os.environ.get("OUT", f"/tmp/replay_{MODE}.pkl"))
    for nm, x in (("May - Aug", b[b.day < "2026-09-01"]), ("1 Sep - 23 Dec", b[b.day >= "2026-09-01"])):
        x, cheap = x[x.g == "main"], x[x.g == "cheap"]
        stat(x, f"{MODE}, LAG {LAG} | {nm}")
        if nm[0] == "1" or MODE == "real":
            for f in S.EXAM_F:
                stat(x[x.f == f], "   " + f)
            if MODE == "real":
                stat(x[x.u.isin(["spx", "spy", "usa500", "usa500-etf"])], "   S&P 500 and its fund")
                stat(x[~x.u.isin(["spx", "spy", "usa500", "usa500-etf"])], "   stocks")
        stat(cheap, "   apart: cheap, asks 0.50 - 0.95")
    print(round(time.time() - t0), "s")
