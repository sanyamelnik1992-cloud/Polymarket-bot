"""12:00 ET range buckets: would the "decided outcome" rule of "Дневной порог" have earned on them?

    python range_rule.py markets.json trades.json bnhl.npz            (range_events.py, reports/109_tools/trades.py, reports/120_tools/bn_hl.py)

A bucket [lo, hi) resolves YES when the Binance close of the second before endDate (the 1m candle closing at 12:00 ET) is in it.
At a taker BUY at time t: S = Binance 1 s close of t - 1, tau = end - t, sigma per second = max(60 s returns over 6 h, 1 s returns
over 1 h) (as reports/109). The bought side is decided by z: YES z = min(ln(S / lo), ln(hi / S)) / (sigma sqrt(tau)) (inside the
bucket, by the nearer edge), NO z = ln(lo / S) or ln(S / hi) over the same (outside, by the distance). Entry = the first qualifying
buy of a bucket (the rule would have to be first: an upper bound); fee 0.01 p (1 - p)."""
import collections
import json
import math
import sys
import time

import numpy as np

M = {m["cid"]: m for m in json.load(open(sys.argv[1]))}
T = json.load(open(sys.argv[2]))
B = np.load(sys.argv[3])
T0 = int(B["t0"])
SYM = {"bitcoin": "BTCUSDT", "ethereum": "ETHUSDT"}
PX = {c: B[s + "_c"] for c, s in SYM.items() if s + "_c" in B.files}
SIG = {}


def ts(s):
    return time.mktime(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone


def px(coin, t):
    i = int(t) - T0
    a = PX[coin]
    return float(a[i]) if 0 <= i < len(a) and not math.isnan(a[i]) else None


def sigma(coin, t):
    k = (coin, int(t) // 60)
    if k in SIG:
        return SIG[k]
    a, i = PX[coin], int(t) - T0
    s60 = s1 = None
    if i - 6 * 3600 >= 0:
        r = np.diff(np.log(a[i - 6 * 3600:i + 1:60]))
        r = r[~np.isnan(r)]
        if len(r) > 100:
            s60 = float(np.sqrt(np.mean(r * r)) / math.sqrt(60))
    if i - 3600 >= 0:
        r = np.diff(np.log(a[i - 3600:i + 1]))
        r = r[~np.isnan(r)]
        if len(r) > 1000:
            s1 = float(np.sqrt(np.mean(r * r)))
    v = max([s for s in (s60, s1) if s], default=None)
    SIG[k] = v
    return v


# check: the resolving close (the second before endDate) puts each winner in its bucket
chk = collections.Counter()
for m in M.values():
    if m["coin"] not in PX or not m["win"]:
        continue
    c = px(m["coin"], ts(m["end"]) - 1)
    if c is None:
        continue
    inside = c >= m["lo"] and (m["hi"] is None or c < m["hi"])
    chk[inside == (m["win"] == "Yes")] += 1
print("resolution check (close of end - 1 s in the bucket == Gamma's result):", dict(chk))

rows = []
for cid, trs in T.items():
    m = M.get(cid)
    if not m or m["coin"] not in PX or not m["win"]:
        continue
    E = ts(m["end"]) - 1
    lo, hi = m["lo"], (m["hi"] or math.inf)
    for t, side, out, sz, p, w in trs:
        if side != "B" or not (0.90 <= p < 0.9995):
            continue
        tau = E - t
        S, sg = px(m["coin"], t - 1), sigma(m["coin"], t)
        if tau <= 0 or S is None or not sg:
            continue
        d = sg * math.sqrt(tau)
        if out == "Yes":
            z = min(math.log(S / lo) if lo > 0 else math.inf, math.log(hi / S) if math.isfinite(hi) else math.inf) / d
        else:
            z = max(math.log(lo / S) if lo > 0 else -math.inf, math.log(S / hi) if math.isfinite(hi) else -math.inf) / d
        rows.append(dict(cid=cid, coin=m["coin"], day=m["slug"], t=t, tau=tau, p=p, sz=sz, z=z, out=out, won=out == m["win"]))
print("taker buys at 0.90-0.9995 in the last 3 h:", len(rows))


def fee(p):
    return 0.01 * p * (1 - p)


print("\nfirst qualifying buy per bucket (an upper bound), last 2 h: Z, price band, side -> buckets / lost / c a share / days / shares-at-signal")
for zmin in (2.0, 2.5, 3.0, 3.5, 4.0):
    for lo_p, hi_p in ((0.95, 0.99), (0.95, 0.995), (0.97, 0.99)):
        for side in ("Yes", "No", "both"):
            first, depth = {}, collections.defaultdict(float)
            for r in sorted(rows, key=lambda r: r["t"]):
                if r["tau"] > 7200 or r["z"] < zmin or not (lo_p <= r["p"] < hi_p) or (side != "both" and r["out"] != side):
                    continue
                f = first.setdefault(r["cid"], r)
                if r["t"] - f["t"] <= 60:
                    depth[r["cid"]] += r["sz"]
            if not first:
                continue
            es = list(first.values())
            lost = sum(1 for e in es if not e["won"])
            cps = sum((1 if e["won"] else 0) - e["p"] - fee(e["p"]) for e in es) / len(es) * 100
            print(f"  z>={zmin:3.1f} {lo_p:.2f}-{hi_p:.3f} {side:4s}  {len(es):4d}  lost {lost:2d}  {cps:+6.2f} c  days {len({e['day'] for e in es}):3d}  "
                  f"depth median {np.median([depth[e['cid']] for e in es]):6.0f}")
print("\nall taker buys at 0.95-0.99 in the last 2 h by z of the bought side (size-weighted):")
for a, b in ((-99, 1), (1, 2), (2, 3), (3, 4), (4, 6), (6, 99)):
    g = [r for r in rows if a <= r["z"] < b and 0.95 <= r["p"] < 0.99 and r["tau"] <= 7200]
    sh = sum(r["sz"] for r in g)
    if sh:
        pnl = sum(r["sz"] * ((1 if r["won"] else 0) - r["p"] - fee(r["p"])) for r in g)
        print(f"  z {a:>4}..{b:<3} buys {len(g):5d} shares {sh:9.0f} lost-share {100 * sum(r['sz'] for r in g if not r['won']) / sh:5.2f} %  {100 * pnl / sh:+6.2f} c")
