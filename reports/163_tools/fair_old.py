"""Every public taker BUY of the last 2 h of the daily 12:00 ET markets ("above K", range buckets; 5 Nov - 22 Dec) against an honest chance of winning:
the empirical distribution of the standardised Binance move to 12:00 ET over 2023-01 .. 2026-10 (4 coins), by minutes left. No model of the tails."""
import sys, os, json, datetime, calendar, time, pickle
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '161_tools'))
import hist
KL, K1S, DD, OUT = sys.argv[1:5]; hist.dl = KL
LAG = 4
SYM = {"bitcoin": "BTCUSDT", "ethereum": "ETHUSDT", "solana": "SOLUSDT", "xrp": "XRPUSDT"}
TB = [(0, 30), (30, 60), (60, 90), (90, 110), (110, 119)]                     # minutes after end-2h
def prep(sym):
    t0, c = hist.load(sym); lc = np.log(c)
    r = np.diff(lc, prepend=np.nan); r2 = np.where(np.isfinite(r), r * r, 0.0); ok = np.isfinite(r).astype(float)
    cs, cn = np.cumsum(r2), np.cumsum(ok)
    def sig(i): return np.maximum(np.sqrt((cs[i] - cs[i - 360]) / np.maximum(cn[i] - cn[i - 360], 1) / 60), 0.87 * np.sqrt((cs[i] - cs[i - 60]) / np.maximum(cn[i] - cn[i - 60], 1) / 60))
    M = []; d = datetime.date(2023, 1, 3)
    while d <= datetime.date(2026, 5, 31):
        E = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=hist.NY).timestamp()); ie = (E - 60 - t0) // 60; idx = ie - np.arange(120, 0, -1)
        if idx[0] - 400 > 0 and np.isfinite(lc[idx]).all() and np.isfinite(lc[ie]):
            M.append((lc[ie] - lc[idx]) / (sig(idx) * np.sqrt(np.arange(7200, 0, -60.0))))
        d += datetime.timedelta(days=1)
    S = {}; d = datetime.date(2026, 6, 1)                                     # sigma of every minute of the sample's last 2 h
    while d <= datetime.date(2026, 11, 4):
        E = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=hist.NY).timestamp()); i0 = (E - 7260 - 60 - t0) // 60
        S[E] = sig(np.arange(i0, i0 + 125)); S[E, "close"] = c[(E - 60 - t0) // 60]
        d += datetime.timedelta(days=1)
    return np.vstack(M), S
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: P = dict(zip(SYM, ex.map(prep, SYM.values())))
    allM = np.vstack([P[c][0] for c in SYM]); print("история: дней x монет", len(allM))
    CDF = [np.sort(allM[:, a:b].ravel()) for a, b in TB]
    mids = np.array([(a + b) / 2 for a, b in TB])
    def cdf(x, m):                                                             # P(standardised move <= x) with m minutes after end-2h
        v = np.array([np.searchsorted(s, x) / len(s) for s in CDF]); return np.array([np.interp(mm, mids, v[:, k]) for k, mm in enumerate(m)])
    rows = []; chk = [0, 0]
    for kind in ("above", "range"):
        T = json.load(open(f"{DD}/{kind}_tr.json"))
        for m in json.load(open(f"{DD}/{kind}.json")):
            tr = T.get(m["cid"]); E = calendar.timegm(time.strptime(m["end"][:19], "%Y-%m-%dT%H:%M:%S")); Sg = P[m["coin"]][1]
            if E not in Sg or not m["win"]: continue
            lo, hi = (m["strike"], np.inf) if kind == "above" else (m["lo"] or 0.0, m["hi"] or np.inf)
            x = Sg[E, "close"]; ins = (x > lo if kind == "above" else lo <= x < hi); chk[int(bool(ins) == (m["win"] == "Yes"))] += 1
            if not tr: continue
            a = np.load(f"{K1S}/{SYM[m['coin']]}-{datetime.datetime.fromtimestamp(E, datetime.timezone.utc).date()}.npy"); sec = {int(q): v for q, v in a}
            for t, side, out, sz, p, w in tr:
                if side != "B" or not 0.02 <= p <= 0.997 or not E - 7200 <= t < E - 5: continue
                s = sec.get(t - LAG)
                if s is None or not s > 0: continue
                rows.append((kind, m["coin"][:3], E, m["cid"], t, out, sz, p, s, Sg[E][(t - LAG - (E - 7260)) // 60], lo, hi, 1 if out == m["win"] else 0, w))
    print("проверка исхода по Binance: верно", chk[1], "неверно", chk[0], "| покупок", len(rows))
    d = pd.DataFrame(rows, columns="kind coin E cid t out sz p S sg lo hi won w".split())
    tau = (d.E - d.t).clip(lower=1); sd = d.sg * np.sqrt(tau); mm = 120 - tau / 60
    with np.errstate(divide="ignore"):
        zl = np.where(d.lo > 0, np.log(np.maximum(d.lo, 1e-9) / d.S) / sd, -np.inf); zh = np.where(np.isfinite(d.hi), np.log(d.hi / d.S) / sd, np.inf)
    F = np.zeros((len(d), 2)); mv = mm.to_numpy()
    for k, z in enumerate((zl, zh)):
        V = np.array([np.searchsorted(s, z) / len(s) for s in CDF])                # tau buckets x trades
        j = np.clip(np.searchsorted(mids, mv) - 1, 0, len(mids) - 2); wt = np.clip((mv - mids[j]) / (mids[j + 1] - mids[j]), 0, 1); n = np.arange(len(d))
        F[:, k] = V[j, n] * (1 - wt) + V[j + 1, n] * wt
    py = np.clip(F[:, 1] - F[:, 0], 0, 1)
    d["fair"] = np.where(d.out == "Yes", py, 1 - py); d["tau"] = tau; d["edge"] = d.fair - d.p - 0.01 * d.p * (1 - d.p); d["pnl"] = d.won - d.p - 0.01 * d.p * (1 - d.p)
    d["zl"], d["zh"] = zl, zh
    d.drop(columns=["w"]).to_pickle(OUT); print("сохранено", len(d))
