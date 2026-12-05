"""Calibration + rule returns on resolved daily 'above' ladders (BTC, ETH) from CLOB prices-history, clustered by expiry date."""
import json, os, sys, math, collections, datetime as dt
import numpy as np
from scipy.stats import norm
D = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto/"
ev = json.load(open(D + "cache/hist_events.json"))
KL = {}
for coin, sym in (("bitcoin", "BTCUSDT"), ("ethereum", "ETHUSDT")):
    a = np.array(json.load(open(D + f"cache/kl1h_{sym}.json")))
    KL[coin] = a
def spot_vol(coin, te, lam_h=48.0, look=336):
    a = KL[coin]; t = a[:, 0] / 1000.0
    i = np.searchsorted(t, te, side="right") - 1          # candle opening at <= te
    if t[i] != te: return None
    S = a[i, 1]                                           # open of candle starting at te = price at te
    c = a[max(0, i - look):i, 4]                          # closes of completed candles (<= te)
    r = np.diff(np.log(c))
    w = 0.5 ** (np.arange(len(r))[::-1] / lam_h)
    sig = math.sqrt(np.sum(w * r * r) / np.sum(w))
    return S, sig
rows = []
for slug, mk in ev.items():
    coin = slug.split("-above")[0]
    for m in mk:
        if not m["tok"] or not m["end"] or len(m["op"]) != 2: continue
        y = None
        if m["op"][0] in ("1", "1.0") and m["op"][1] in ("0", "0.0"): y = 1
        elif m["op"][0] in ("0", "0.0") and m["op"][1] in ("1", "1.0"): y = 0
        if y is None: continue
        fn = D + f"cache/hp/{m['tok'][:24]}.json"
        if not os.path.exists(fn): continue
        h = json.load(open(fn))
        if not h: continue
        end = dt.datetime.fromisoformat(m["end"].replace("Z", "+00:00")).timestamp()
        ts = np.array([x["t"] for x in h], float); ps = np.array([x["p"] for x in h], float)
        rows.append(dict(coin=coin, K=m["K"], end=end, y=y, ts=ts, ps=ps, day=dt.datetime.fromtimestamp(end, dt.timezone.utc).strftime("%Y-%m-%d"), vol=m.get("vol")))
print("markets with history", len(rows), "days", len({r["day"] for r in rows}))
HS = [72, 48, 36, 24, 18, 12, 9, 6, 4, 3, 2, 1]
obs = []   # one per market x horizon
for r in rows:
    for H in HS:
        te = r["end"] - H * 3600
        i = np.searchsorted(r["ts"], te, side="right") - 1
        if i < 0 or te - r["ts"][i] > 5400: continue        # need a price print within 90 min before
        p = r["ps"][i]
        sv = spot_vol(r["coin"], te)
        if sv is None: continue
        S, sig = sv
        sg = sig * math.sqrt(H)
        zlog = math.log(r["K"] / S) / sg
        fav_yes = p >= 0.5
        pf = p if fav_yes else 1 - p
        yf = r["y"] if fav_yes else 1 - r["y"]
        zf = (-zlog) if fav_yes else zlog                      # distance of strike from spot on the safe side, in realised sigma
        obs.append(dict(coin=r["coin"], day=r["day"], H=H, p=float(p), pf=float(pf), yf=int(yf), zf=float(zf), fav_yes=bool(fav_yes), K=float(r["K"]), S=float(S), end=float(r["end"])))
print("observations", len(obs))
json.dump(obs, open(D + "cache/hist_obs.json", "w"))
def cl_se(vals, clusters):
    vals = np.asarray(vals, float); n = len(vals)
    if n < 3: return float("nan")
    m = vals.mean(); d = collections.defaultdict(float)
    for v, c in zip(vals, clusters): d[c] += v - m
    g = len(d)
    return math.sqrt(sum(x * x for x in d.values())) / n * math.sqrt(g / max(g - 1, 1))
FEE = lambda q: 0.01 * q * (1 - q)
def stats(sel, cost=0.005):
    pf = np.array([o["pf"] for o in sel]); yf = np.array([o["yf"] for o in sel]); cl = [o["day"] for o in sel]
    pnl = yf - (pf + cost) - np.array([FEE(min(x + cost, 0.99)) for x in pf])
    ret = pnl / (pf + cost)
    return len(sel), len({o["day"] for o in sel}), pf.mean(), yf.mean(), pnl.mean(), cl_se(pnl, cl), ret.mean()
print("\nCALIBRATION of the favourite side (BTC+ETH daily above), by horizon H hours and favourite price bucket; edge = win rate - price")
B = [(0.5, 0.7), (0.7, 0.85), (0.85, 0.92), (0.92, 0.96), (0.96, 0.98), (0.98, 0.995)]
print("   H  bucket       n  days  price   win   edge   (SE)    pnl/sh(cost .5c+fee)  t")
for H in [48, 24, 12, 6, 3, 2, 1]:
    for lo, hi in B:
        sel = [o for o in obs if o["H"] == H and lo <= o["pf"] < hi]
        if len(sel) < 8: continue
        n, nd, mp, wr, pnl, se, ret = stats(sel)
        se_edge = cl_se([o["yf"] - o["pf"] for o in sel], [o["day"] for o in sel])
        print(f"{H:4d}  {lo:.2f}-{hi:.3f} {n:5d} {nd:4d}  {mp:.3f} {wr:.3f} {wr - mp:+.3f} ({se_edge:.3f})   {pnl:+.4f} ({se:.4f}) t={pnl / se if se > 0 else float('nan'):.1f}")

# ---------------- part 2: z calibration, variants, walk-forward ----------------
print("\nZ-CALIBRATION: favourite side by distance of the strike in realised sigmas (zf), model = N(zf) with sigma x1.0 / x1.15")
ZB = [(-9, 0.5), (0.5, 1.0), (1.0, 1.5), (1.5, 2.0), (2.0, 2.5), (2.5, 3.0), (3.0, 9)]
print("   H  zf-bucket      n  days  mkt-price  win   model(N(zf))  edge_vs_mkt")
for H in [48, 24, 12, 6]:
    for lo, hi in ZB:
        sel = [o for o in obs if o["H"] == H and lo <= o["zf"] < hi]
        if len(sel) < 10: continue
        pf = np.mean([o["pf"] for o in sel]); wr = np.mean([o["yf"] for o in sel]); mz = np.mean([norm.cdf(o["zf"]) for o in sel])
        print(f"{H:4d}  {lo:+.1f}..{hi:+.1f} {len(sel):5d} {len({o['day'] for o in sel}):4d}   {pf:.3f}   {wr:.3f}   {mz:.3f}        {wr - pf:+.3f}")
days_sorted = sorted({o["day"] for o in obs})
split = days_sorted[len(days_sorted) // 2]
print("\nsplit day (early <= split < late):", split, "days total", len(days_sorted))
early = [o for o in obs if o["day"] <= split]; late = [o for o in obs if o["day"] > split]
def sel_rule(L, H, pmin, pmax, z0):
    return [o for o in L if o["H"] == H and pmin <= o["pf"] <= pmax and o["zf"] >= z0]
res = []
for H in [48, 24, 12, 6]:
    for pmin in (0.90, 0.95):
        for z0 in (0.0, 2.0, 3.0):
            for cost in (0.005, 0.01):
                se_ = sel_rule(early, H, pmin, 0.99, z0); sl_ = sel_rule(late, H, pmin, 0.99, z0)
                if len(se_) < 25 or len(sl_) < 10: continue
                a = stats(se_, cost); b = stats(sl_, cost)
                res.append((H, pmin, z0, cost, a, b))
print("variants evaluated:", len(res), "(H x pmin x z0 x cost)")
print("   H  pmin  z0  cost | EARLY n days win  pnl/sh  (SE)   t | LATE n days win  pnl/sh  (SE)   t   ret%")
for H, pmin, z0, cost, a, b in sorted(res, key=lambda x: -x[4][4] / max(x[4][5], 1e-9))[:40]:
    print(f"{H:4d} {pmin:.2f} {z0:3.1f} {cost:.3f} | {a[0]:4d} {a[1]:3d} {a[3]:.3f} {a[4]:+.4f} ({a[5]:.4f}) {a[4] / a[5] if a[5] > 0 else float('nan'):5.1f} | {b[0]:4d} {b[1]:3d} {b[3]:.3f} {b[4]:+.4f} ({b[5]:.4f}) {b[4] / b[5] if b[5] > 0 else float('nan'):5.1f}  {100 * b[6]:+.2f}")
