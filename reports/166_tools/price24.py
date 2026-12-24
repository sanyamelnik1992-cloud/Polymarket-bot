"""Every public purchase of the last 24 h of the daily 12:00 ET markets against the chance by history. Table: 2023-01-10 .. 2026-05-31 (before both samples), by time left; sigma = the geometric
mean of the 1 h, 6 h, 24 h and 7 d minute-return sigmas (chosen on the history alone, hist24.py). The Binance price is the last CLOSED minute at least 5 s before the trade's stamp (on average 35 s old).
usage: price24.py KLINES REPORTS161 HISTPKL OUT.pkl EVENTS.json TRADES.json KIND [EVENTS TRADES KIND ...]"""
import calendar
import json
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
sys.path.insert(0, sys.argv[2])
import hist
hist.dl = sys.argv[1]
SY = {"bitcoin": "BTCUSDT", "ethereum": "ETHUSDT", "solana": "SOLUSDT", "xrp": "XRPUSDT"}
EDGES = [0, 30, 60, 90, 120, 180, 240, 360, 480, 720, 960, 1200, 1441]


def sig(sym):
    t0, c = hist.load(sym)
    lc = np.log(c)
    r = np.diff(lc, prepend=np.nan)
    r2, ok = np.where(np.isfinite(r), r * r, 0.0), np.isfinite(r).astype(float)
    cs, cn = np.cumsum(r2), np.cumsum(ok)
    i = np.arange(10080, len(c))
    g = np.ones(len(i))
    for w in (60, 360, 1440, 10080):
        g *= (cs[i] - cs[i - w]) / np.maximum(cn[i] - cn[i - w], 1) / 60
    s = np.full(len(c), np.nan)
    s[i] = g ** (1 / 8)
    return t0, c, s


if __name__ == "__main__":
    H = pickle.load(open(sys.argv[3], "rb"))
    cut = pd.Timestamp("2026-06-01").toordinal()
    x, mn = [], []
    for s in SY.values():
        mv, sg, m, dd = H[s]
        k = dd < cut
        x.append(mv[k] / (np.prod(sg[k], 1) ** .25 * np.sqrt(m[k] * 60.0)))
        mn.append(m[k])
    x, mn = np.concatenate(x), np.concatenate(mn)
    CDF = [np.sort(x[(mn >= a) & (mn < b)]) for a, b in zip(EDGES, EDGES[1:])]
    MID = np.array([np.mean(mn[(mn >= a) & (mn < b)]) for a, b in zip(EDGES, EDGES[1:])])
    print("table: moves by bucket", [len(c) for c in CDF], "mid minutes", MID.round().tolist(), flush=True)
    with ProcessPoolExecutor(4) as ex:
        B = dict(zip(SY, ex.map(sig, SY.values())))
    rows, chk = [], [0, 0]
    a = sys.argv[5:]
    for ev, tr, kind in zip(a[0::3], a[1::3], a[2::3]):
        T = json.load(open(tr))
        for m in json.load(open(ev)):
            if not m["win"] or not T.get(m["cid"]):
                continue
            E = calendar.timegm(time.strptime(m["end"][:19], "%Y-%m-%dT%H:%M:%S"))
            t0, c, s = B[m["coin"]]
            if (E - 60 - t0) // 60 >= len(c):
                continue
            lo, hi = (m["strike"], np.inf) if kind == "above" else (m["lo"] or 0.0, m["hi"] or np.inf)
            cl = c[(E - 60 - t0) // 60]
            chk[int((cl > lo if kind == "above" else lo <= cl < hi) == (m["win"] == "Yes"))] += 1
            for t, side, out, sz, p, w in T[m["cid"]]:
                if side != "B" or not 0.02 <= p <= 0.997 or not E - 86400 <= t < E - 30:
                    continue
                i = (t - 5 - t0) // 60 - 1
                rows.append((kind, m["coin"][:3], E, m["cid"], t, out, sz, p, c[i], s[i], lo, hi, 1 if out == m["win"] else 0, w))
    print("outcome by Binance right", chk[1], "wrong", chk[0], "purchases", len(rows), flush=True)
    d = pd.DataFrame(rows, columns="kind coin E cid t out sz p S sg lo hi won w".split())
    tau = (d.E - d.t).clip(lower=1).to_numpy(float)
    sd = d.sg.to_numpy() * np.sqrt(tau)
    with np.errstate(divide="ignore"):
        zl = np.where(d.lo > 0, np.log(np.maximum(d.lo, 1e-9) / d.S) / sd, -np.inf)
        zh = np.where(np.isfinite(d.hi), np.log(d.hi / d.S) / sd, np.inf)
    mm = tau / 60
    j = np.clip(np.searchsorted(MID, mm) - 1, 0, len(MID) - 2)
    wt = np.clip((mm - MID[j]) / (MID[j + 1] - MID[j]), 0, 1)
    n = np.arange(len(d))
    F = []
    for z in (zl, zh):
        V = np.array([np.searchsorted(c, z) / len(c) for c in CDF])
        F.append(V[j, n] * (1 - wt) + V[j + 1, n] * wt)
    py = np.clip(F[1] - F[0], 0, 1)
    d["fair"] = np.where(d.out == "Yes", py, 1 - py)
    d["tau"], d["zl"], d["zh"] = tau, zl, zh
    d["edge"] = d.fair - d.p - .01 * d.p * (1 - d.p)
    d["pnl"] = d.won - d.p - .01 * d.p * (1 - d.p)
    d.to_pickle(sys.argv[4])
    print("saved", len(d), "days", d.E.nunique())
