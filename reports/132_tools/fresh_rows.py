"""reports/132 (copy of reports/107_tools/early_rows.py; Binance taken LAG seconds before the trade, env LAG, default 4 like
reports/127): candidate entries of the "decided outcome" rule (reports 80 / 81) on any coin and any window length, public data only.

  LAG=4 python fresh_rows.py OUT.parquet BN.npz TAPE_DIR [TAPE_DIR ...]

TAPE_DIR from `fetch_tape.py` (windows.json with the Gamma winners, trades.json with the public taker rows), BN.npz from
`bn_fetch.py` (Binance 1 s closes, forward-filled; the keys are the symbols). One row per public trade of the last LOOK seconds of a
window that is a PURCHASE of an outcome: a taker BUY of an outcome at p, or a taker SELL of the other outcome at q (the two books
mirror each other: a bid of q on the other side is an ask of 1 - q on this one, the same liquidity as in reports/97_tools/swing15.py).
Features, all known LAG seconds before the trade (t = trade second - LAG; the tape time is the chain time, ~2-3 s after the match):
  lead_bp   Binance close at t over the strike (the mean of [start - 62, start - 3]), in bp, + = Up
  sigma_bp  root of the mean squared 1 s return over the last 3600 s (bp)
  z         |lead| / (sigma * sqrt((end - 62 - t) + 59 / 3))        (reports/80: the 1 h sigma, the closing TWAP average counted once)
  lead      the leading outcome at t ("Up" / "Down"); lead_ok = the purchase is on the leading outcome
  won       the purchased outcome is the Gamma winner
Rows are kept only for lead_ok purchases with z >= ZKEEP; the analysis (`early_grid.py`) picks the entries from them.
The Chainlink prints that decide the real markets are not in public data: Binance stands in (Chainlink's 1 s sigma is ~14 % below
Binance's, so a live Chainlink z of 4 is about a Binance z of 3.5, report 81)."""
import json
import os
import sys

import numpy as np
import pandas as pd

SYM = {"btc": "BTCUSDT", "eth": "ETHUSDT", "sol": "SOLUSDT", "xrp": "XRPUSDT", "doge": "DOGEUSDT", "bnb": "BNBUSDT",
       "hype": "HYPEUSDT", "zec": "ZECUSDT"}
LOOK = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}      # how far back from the end the rows go (seconds)
ZKEEP = 2.5
LAG = int(os.environ.get("LAG", "4"))
SIG_N = 3600


def main(out, bn, tapes):
    B = np.load(bn)
    T0 = int(B["t0"])
    PX, CS = {}, {}
    for a, s in SYM.items():
        if s in B.files:
            p = B[s].astype(float)
            r = np.diff(np.log(p), prepend=np.log(p[0])) * 1e4
            r = np.nan_to_num(r)
            PX[a] = p
            CS[a] = np.concatenate([[0.0], np.cumsum(r * r)])
    rows = []
    nwin = 0
    for tape in tapes:
        W = [w for w in json.load(open(os.path.join(tape, "windows.json"))) if w.get("win") in ("Up", "Down")]
        TR = json.load(open(os.path.join(tape, "trades.json")))
        for w in W:
            a = w["asset"]
            if a not in PX:
                continue
            tr = TR.get(w["slug"])
            if not tr:
                continue
            start, end = w["start"], w["end"]
            i0 = start - 62 - T0
            if i0 - SIG_N < 0 or end - T0 >= len(PX[a]):
                continue
            K = PX[a][i0: i0 + 60].mean()
            if not np.isfinite(K):
                continue
            nwin += 1
            ts = np.array([r[0] for r in tr], dtype=np.int64)
            sd = np.array([r[1] for r in tr])
            oc = np.array([r[2] for r in tr])
            sz = np.array([r[3] for r in tr], dtype=float)
            pr = np.array([r[4] for r in tr], dtype=float)
            keep = ts >= end - LOOK[w["kind"]]
            keep &= ts < end
            if not keep.any():
                continue
            ts, sd, oc, sz, pr = ts[keep], sd[keep], oc[keep], sz[keep], pr[keep]
            buy = sd == "B"
            side = np.where(buy, oc, np.where(oc == "Up", "Down", "Up"))     # the outcome the purchase gets
            price = np.where(buy, pr, 1.0 - pr)
            t = ts - LAG
            i = t - T0
            lead = np.log(PX[a][i] / K) * 1e4
            sig = np.sqrt((CS[a][i] - CS[a][i - SIG_N]) / SIG_N)
            tau = (end - 62 - t) + 59.0 / 3.0
            ok_t = tau > 0
            z = np.abs(lead) / (sig * np.sqrt(np.where(ok_t, tau, 1.0)) + 1e-9)
            lead_side = np.where(lead > 0, "Up", "Down")
            m = ok_t & (side == lead_side) & (z >= ZKEEP) & np.isfinite(z)
            for j in np.nonzero(m)[0]:
                rows.append((w["slug"], w["kind"], a, start, end, int(ts[j]), end - int(ts[j]), side[j], float(price[j]), float(sz[j]),
                             float(lead[j]), float(sig[j]), float(z[j]), side[j] == w["win"]))
    df = pd.DataFrame(rows, columns=["slug", "kind", "asset", "start", "end", "tb", "x", "side", "price", "size", "lead_bp", "sigma_bp", "z", "won"])
    df.to_parquet(out)
    print("windows", nwin, "rows", len(df), "->", out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
