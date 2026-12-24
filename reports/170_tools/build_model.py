"""Report 170: builds config/stocks_model.npz for the paper bot of the US stocks. No network.
python3 -W ignore reports/170_tools/build_model.py HIST.pkl MAT.pkl CLOSE.json [OUT.npz]

HIST.pkl  {ticker: {"days": [...], "c" / "h" / "l": days x 390 minute closes / highs / lows}} of 28 US stocks and funds, January 2023 - February 2026: the tables T (close beyond a level) and
          TT (the rest of the day touches a level) by distance in sigmas, time left and kind (0 = stock, 1 = index or fund)
MAT.pkl   {"days", "R": {name: {"M": days x 390 minute closes}}} of the traded stocks up to the last full session: how much each usually moves at each minute
CLOSE.json {name: price at the end of the last session} + "day": the first "up or down" of the bot needs it"""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from pmbot import stocks as S                                  # noqa: E402

ETFS = {"SPY", "QQQ", "IWM", "DIA", "EWY"}
ZG = np.arange(0, 10.01, S.STEP)
NAMES = sorted({S.CURVE.get(u, u) for u in S.STOCKS})


def sigmas(C):
    """days x 390 minute closes -> the size of the move from every minute to the close, by the days before only (the bot's Curve, all minutes at once)"""
    r = np.diff(np.log(C), axis=1, prepend=np.log(C[:, :1]))
    c = np.minimum(r * r, S.CAP).cumsum(axis=1)
    rest, w = c[:, -1:] - c, c.copy()
    w[:, S.W:] = c[:, S.W:] - c[:, :-S.W]
    out, a = np.full(C.shape, np.nan), 0.5 ** (1 / S.HL)
    R, L, n = np.zeros(S.N), np.zeros(S.N), 0.0
    for i in range(len(C)):
        if n > 6:
            with np.errstate(all="ignore"):
                out[i] = np.sqrt(R / n * (w[i] / (L / n)) ** S.G)
        if np.isfinite(C[i]).all():
            R, L, n = R * a + rest[i], L * a + w[i], n * a + 1
    return out, (R, L, n)


def tables(hist):
    acc, tou = {0: [], 1: []}, {0: [], 1: []}
    for s, x in hist.items():
        if s in ("GLD", "SLV", "USO", "UNG"):
            continue
        C = x["c"]
        sg, _ = sigmas(C)
        keep = np.array([d not in FED for d in x["days"]])
        g = int(s in ETFS)
        acc[g].append((np.log(C[:, -1:] / C) / sg)[keep][:, 1:388:3])
        mh = np.maximum.accumulate(x["h"][:, ::-1], axis=1)[:, ::-1]           # extremes from a minute on
        ml = np.minimum.accumulate(x["l"][:, ::-1], axis=1)[:, ::-1]
        up, dn = np.full(C.shape, np.nan), np.full(C.shape, np.nan)
        up[:, :-1] = np.log(mh[:, 1:] / C[:, :-1]) / sg[:, :-1]
        dn[:, :-1] = np.log(C[:, :-1] / ml[:, 1:]) / sg[:, :-1]
        tou[g].append(np.stack([up[keep][:, 1:388:3], dn[keep][:, 1:388:3]]))
    left = S.N - 1 - np.arange(1, 388, 3)
    T, TT = np.zeros((2, len(S.BINS) - 1, len(ZG))), np.zeros((2, len(S.BINS) - 1, len(ZG)))
    for g in (0, 1):
        U, V = np.concatenate(acc[g]), np.concatenate(tou[g], axis=1)
        for b in range(len(S.BINS) - 1):
            k = (left > S.BINS[b]) & (left <= S.BINS[b + 1])
            v = np.sort(np.abs(U[:, k][np.isfinite(U[:, k])]))
            T[g, b] = 0.5 * (1 - np.searchsorted(v, ZG, "right") / len(v))
            v = np.sort(V[:, :, k][np.isfinite(V[:, :, k])])
            TT[g, b] = 1 - np.searchsorted(v, ZG, "left") / len(v)
    return T, TT


# decision days of the Fed in the years of the history
FED = set("2023-02-01 2023-03-22 2023-05-03 2023-06-14 2023-07-26 2023-09-20 2023-11-01 2023-12-13 2024-01-31 2024-03-20 2024-05-01 2024-06-12 2024-07-31 2024-09-18 2024-11-07 2024-12-18 "
          "2025-01-29 2025-03-19 2025-05-07 2025-06-18 2025-07-30 2025-09-17 2025-10-29 2025-12-10".split()) | S.FOMC


def main():
    hist, mat, close = pd.read_pickle(sys.argv[1]), pd.read_pickle(sys.argv[2]), json.load(open(sys.argv[3]))
    out = sys.argv[4] if len(sys.argv) > 4 else os.path.join(os.path.dirname(__file__), "..", "..", "config", "stocks_model.npz")
    T, TT = tables(hist)
    C = [sigmas(mat["R"][u]["M"])[1] for u in NAMES]
    np.savez_compressed(out, T=T.astype(np.float32), TT=TT.astype(np.float32), sym=np.array(NAMES), R=np.array([c[0] for c in C]).astype(np.float32), L=np.array([c[1] for c in C]).astype(np.float32),
                        n=np.array([c[2] for c in C]), close=np.array([close.get(u) or np.nan for u in NAMES]), close_day=np.array(close["day"]), curve_day=np.array(mat["days"][-1]))
    print(out, os.path.getsize(out), "bytes;", len(NAMES), "names; curves up to", mat["days"][-1], "closes of", close["day"])


if __name__ == "__main__":
    main()
