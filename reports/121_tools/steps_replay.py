"""reports/121: the «Ступени» rule (the live 15m rule, config/lock15_tier.toml) replayed on the LAST MINUTE of any Up/Down window
length, on public data. Same method as reports/97_tools/swing15.py, generalised:

  python steps_replay.py TAPE_DIR BN.npz OUT.json [config/lock15_tier.toml] [--assets btc,eth,...] [--lag 2] [--shares 10]

TAPE_DIR from fetch_last.py (windows.json with Gamma winners + trades.json with the taker rows of the last minutes), BN.npz from
reports/107_tools/bn_fetch.py (Binance 1 s closes, one day before the first window). The decision is the production code
(pmbot.bot.lock.decide_state + tier_limit with the config's tiers, sigma floor, floor_free_p, shock pause and Binance guards) at each
second s in [240, 296] of the closing 5 minutes (anchor = end - 300 for every length). Binance 1 s closes stand in for Chainlink
(no Chainlink history here): the strike is the mean of [start - 62, start - 3], the print of second x is known at x + 1.2 s, sigma is
the production ClSigma (EWMA of 1 s squared returns, half-life 900 s). The OUTCOME is the exchange's (Gamma).

Fills: a FAK sent at s + 0.5 meets the asks the tape shows in seconds s+1 and s+2 AFTER moving the tape back by --lag seconds (the
data API stamps a trade with its block time, 2-3 s after the match: reports/110). Asks = taker BUYs of our side at <= the tier's
limit and taker SELLs of the other side at q (a bid there = our ask at 1 - q). One entry a window, the first second that fills
`shares`. With --signals: the first signal of each window whatever the tape shows, priced at the tier's limit (the model's own
calibration, no fill model). Fee: 0.07 p (1 - p) a share (the bots' conservative CRYPTO_FEE_RATE; the exchange charges 0.05 on 5m / 15m, less on 1h)."""
import argparse
import json
import os
import sys
from collections import defaultdict

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, REPO)
from pmbot.bot.lock import bn_shock_bp, decide_state, load_lock_config, tier_limit  # noqa: E402
from pmbot.fees import fee_per_share  # noqa: E402
from pmbot.lockmodel import Tables  # noqa: E402

SYM = {"btc": "BTCUSDT", "eth": "ETHUSDT", "sol": "SOLUSDT", "xrp": "XRPUSDT", "bnb": "BNBUSDT", "doge": "DOGEUSDT",
       "hype": "HYPEUSDT"}


def ewma_sigma(px, halflife=900.0):
    alpha = 1 - 0.5 ** (1 / halflife)
    r = np.zeros(len(px))
    r[1:] = np.log(px[1:] / px[:-1])
    r = np.nan_to_num(r)
    out = np.full(len(px), np.nan)
    num = den = 0.0
    for i in range(1, len(px)):
        num = num * (1 - alpha) + r[i] * r[i]
        den = den * (1 - alpha) + 1.0
        if i >= 120:
            out[i] = (num / den) ** 0.5
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tape")
    ap.add_argument("bn")
    ap.add_argument("out")
    ap.add_argument("config", nargs="?", default="config/lock15_tier.toml")
    ap.add_argument("--assets", default=None)
    ap.add_argument("--lag", type=int, default=2)
    ap.add_argument("--shares", type=float, default=10.0)
    ap.add_argument("--signals", action="store_true", help="the first signal of a window, no fill needed (px = the tier limit)")
    a_ = ap.parse_args()
    cfg = load_lock_config(os.path.join(REPO, a_.config))
    c = cfg.lock
    tables = Tables(os.path.join(REPO, c.tables))
    B = np.load(a_.bn)
    T0 = int(B["t0"])
    W = [w for w in json.load(open(os.path.join(a_.tape, "windows.json"))) if w.get("win") in ("Up", "Down")]
    TR = json.load(open(os.path.join(a_.tape, "trades.json")))
    assets = a_.assets.split(",") if a_.assets else list(c.assets)
    res, nwin = [], defaultdict(int)
    for a in assets:
        if SYM.get(a) not in B.files:
            print("no Binance series for", a)
            continue
        px = B[SYM[a]].astype(float)
        ok = np.isfinite(px)
        idx = np.where(ok, np.arange(len(px)), 0)
        np.maximum.accumulate(idx, out=idx)
        px = px[idx]
        sig = ewma_sigma(px)

        def at(sec):
            i = int(sec) - T0
            return float(px[i]) if 0 <= i < len(px) else None

        def bn_at(ms):
            return at(ms // 1000 - 1)
        for w in sorted((w for w in W if w["asset"] == a), key=lambda w: w["start"]):
            ws, we, win = w["start"], w["end"], w["win"]
            Tc = we - 300
            if w["slug"] not in TR or ws - 62 - T0 < 4000 or we - T0 >= len(px):
                continue
            nwin[a] += 1
            K = float(np.mean(px[ws - 62 - T0: ws - 2 - T0]))
            asks = {}
            for ts, sd, o, n, p, _wal in TR[w["slug"]]:
                u = ts - a_.lag - Tc
                if not (240 <= u <= 299):
                    continue
                o2, p2 = (o, p) if sd == "B" else ("Down" if o == "Up" else "Up", 1.0 - p)
                asks.setdefault(("U" if o2 == "Up" else "D", u), []).append((p2, n))
            for s in range(240, 297):
                t = (Tc + s) * 1000 + 500
                last_sec = Tc + s - 1
                cl_by_sec = {x: at(x) for x in range(Tc + 238, last_sec + 1)}
                cl_last = (at(last_sec), last_sec * 1000, last_sec * 1000 + 1200)
                sg = sig[last_sec - T0]
                side, p, ctx = decide_state(c, tables, a, Tc, K, t, cl_by_sec, cl_last, sg if np.isfinite(sg) else None,
                                            bn_at(t), bn_at(last_sec * 1000 + 999), bn_at(t - 1000), bn_at(t - 3000),
                                            shock=lambda t=t: bn_shock_bp(bn_at, t, c.shock_s))
                if side is None:
                    continue
                lim = tier_limit(c, p, s)
                if lim is None:
                    continue
                if a_.signals:
                    price = lim
                else:
                    fills = sorted(f for u in (s + 1, s + 2) for f in asks.get((side, u), []) if c.a_min - 1e-9 <= f[0] <= lim + 1e-9)
                    if sum(q for _, q in fills) < a_.shares - 1e-9:
                        continue
                    got = cost = 0.0
                    for pp, q in fills:
                        x = min(q, a_.shares - got)
                        got, cost = got + x, cost + x * pp
                        if got >= a_.shares - 1e-9:
                            break
                    price = cost / got
                won = (side == "U") == (win == "Up")
                res.append({"a": a, "dur": we - ws, "ws": ws, "s": s, "side": side, "p": round(p, 5), "limit": lim,
                            "px": round(price, 4), "won": won, "day": (ws - T0) // 86400,
                            "pnl_sh": round((1.0 if won else 0.0) - price - fee_per_share(price), 5),
                            "sigma_bp": ctx.get("sigma_bp"), "dist_bp": ctx.get("dist_bp")})
                break
        print(a, "windows", nwin[a], "entries so far", len(res), flush=True)
    json.dump({"windows": dict(nwin), "entries": res, "config": a_.config, "lag": a_.lag, "shares": a_.shares}, open(a_.out, "w"))
    summary(res, nwin)


def summary(res, nwin):
    def line(name, rs, nw=None):
        if not rs:
            print(f"  {name:<14} 0 entries")
            return
        n, lost = len(rs), sum(not r["won"] for r in rs)
        px = np.mean([r["px"] for r in rs])
        be = np.mean([r["px"] + fee_per_share(r["px"]) for r in rs])
        ev = np.mean([r["pnl_sh"] for r in rs])
        sd = np.std([r["pnl_sh"] for r in rs], ddof=1) if n > 1 else 0.0
        t = ev / (sd / n ** 0.5) if sd > 0 else 0.0
        days = len({r["day"] for r in rs})
        print(f"  {name:<14} {n:4d} entries" + (f" of {nw:5d} windows" if nw else "") +
              f"  lost {lost:3d} ({100 * lost / n:4.1f} % vs {100 * (1 - be):4.1f} % priced)  avg px {px:.3f}"
              f"  {100 * ev:+.2f} c/share  t {t:+.2f}  days {days}")
    print("all:")
    line("all", res, sum(nwin.values()))
    for a in sorted({r["a"] for r in res} | set(nwin)):
        line(a, [r for r in res if r["a"] == a], nwin.get(a))
    for lo, hi in ((0.99, 2), (0.97, 0.99), (0.95, 0.97), (0.93, 0.95), (0.0, 0.93)):
        line(f"p {lo:.2f}-{min(hi, 1):.2f}", [r for r in res if lo <= r["p"] < hi])
    for s0, s1 in ((240, 260), (260, 280), (280, 297)):
        line(f"s {s0}-{s1}", [r for r in res if s0 <= r["s"] < s1])


if __name__ == "__main__":
    main()
