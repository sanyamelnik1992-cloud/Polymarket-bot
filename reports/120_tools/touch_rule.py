"""Touch ladders ('Will Bitcoin reach $X on <date> / in <week>?'): would a 'decided outcome' rule have earned, and is there a race
after a touch?  python touch_rule.py markets.json trades.json bnhl.npz

A. far NO: a taker buy of NO at price p (or a taker sale of YES at 1 - p: the same book) at time t, before any touch, is an
   entry of the rule when z = d / (sigma sqrt(tau)) >= Z (d = ln distance from the Binance price of the second before to the
   strike, tau = seconds left, sigma = per-second sigma: max of 60 s returns over 6 h and 1 s returns over 1 h); the model's
   touch probability is 2 (1 - Phi(z)) (reflection). One entry per market (the first one); outcome from Gamma.
B. after a touch (Binance 1 s high >= K or low <= K): YES bought below 0.99 after the touch second, by delay.
C. check: our touch second from Binance against Gamma's result (and its close time)."""
import json
import math
import sys
from collections import defaultdict

import numpy as np

M = {m["cid"]: m for m in json.load(open(sys.argv[1]))}
T = json.load(open(sys.argv[2]))
B = np.load(sys.argv[3])
T0 = int(B["t0"])
SYM = {"bitcoin": "BTCUSDT", "ethereum": "ETHUSDT"}
C = {c: B[s + "_c"] for c, s in SYM.items() if s + "_c" in B.files}
H = {c: B[s + "_h"] for c, s in SYM.items() if s + "_h" in B.files}
L = {c: B[s + "_l"] for c, s in SYM.items() if s + "_l" in B.files}
PHI = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))      # noqa: E731
FEE = lambda p: 0.01 * p * (1 - p)                           # noqa: E731  taker fee a share (fd.r 0.01)


def touch_second(m):
    """First second in [start, end) at which Binance touched the strike, None if never."""
    c = m["coin"]
    a, b = int(m["start"]) - T0, int(m["end"]) - T0
    if c not in H or a < 0 or b > len(H[c]):
        return "nodata"
    seg = H[c][a:b] if not m["down"] else L[c][a:b]
    hit = np.where(seg >= m["strike"])[0] if not m["down"] else np.where(seg <= m["strike"])[0]
    return int(hit[0]) + int(m["start"]) if len(hit) else None


SIG = {}


def sigma(coin, t):
    k = (coin, int(t) // 60)
    if k in SIG:
        return SIG[k]
    a = C[coin]
    i = int(t) - T0
    s60 = s1 = None
    if i - 6 * 3600 >= 0:
        x = a[i - 6 * 3600:i:60]
        r = np.diff(np.log(x))
        s60 = float(np.std(r)) / math.sqrt(60) if len(r) > 10 else None
    if i - 3600 >= 0:
        r = np.diff(np.log(a[i - 3600:i]))
        s1 = float(np.std(r)) if len(r) > 100 else None
    s = max([v for v in (s60, s1) if v], default=None)
    SIG[k] = s
    return s


# C. touch detection against Gamma
chk = defaultdict(int)
lag = []
TS = {}
for cid, m in M.items():
    if m["win"] is None:
        continue
    t = touch_second(m)
    TS[cid] = t
    if t == "nodata":
        chk["nodata"] += 1
        continue
    ours = "Yes" if t is not None else "No"
    chk["agree" if ours == m["win"] else "DISAGREE"] += 1
    if t is not None and m.get("closed_t"):
        lag.append(m["closed_t"] - t)
print("C. touch from Binance 1 s vs Gamma:", dict(chk))
if lag:
    lg = np.array(lag)
    print(f"   market closed after the touch: median {np.median(lg):.0f} s, p10 {np.percentile(lg, 10):.0f}, p90 {np.percentile(lg, 90):.0f}")

# A. far NO
ent = []          # one per (cid, Z, PMAX): first qualifying trade
rows = []         # all qualifying no-side trades with z (for depth)
for cid, tr in T.items():
    m = M.get(cid)
    if not m or m["win"] is None or TS.get(cid) == "nodata" or m["coin"] not in C:
        continue
    tt = TS.get(cid)
    for t, side, outc, size, price in ((r[0], r[1], r[2], r[3], r[4]) for r in sorted(tr)):
        if outc == "No" and side == "B":
            p = price
        elif outc == "Yes" and side == "S":
            p = 1 - price
        else:
            continue
        if tt is not None and t >= tt:
            continue                                     # decided already (our touch second): not the rule's trade
        s = C[m["coin"]][int(t) - 1 - T0]
        sg = sigma(m["coin"], t)
        tau = m["end"] - t
        if not sg or tau <= 0:
            continue
        d = math.log(m["strike"] / s) if not m["down"] else math.log(s / m["strike"])
        if d <= 0:
            continue
        z = d / (sg * math.sqrt(tau))
        rows.append(dict(cid=cid, kind=m["kind"], coin=m["coin"], t=t, tau=tau, z=z, p=p, size=size, won=m["win"] == "No",
                         slug=m["slug"]))
print(f"\nA. no-side taker trades before any touch: {len(rows)}")


def table(sel, title):
    print(f"\n{title}")
    print("   Z    pmax   kind  markets lost  rate%  c/sh(after fee)  shares-at-signal  days  entries/day")
    days = defaultdict(set)
    for zmin in (2.5, 3.0, 3.5, 4.0, 5.0):
        for pmax in (0.97, 0.98, 0.99, 0.995):
            for kind in ("d", "w"):
                first = {}
                depth = defaultdict(float)
                for r in sel:
                    if r["kind"] != kind or r["z"] < zmin or r["p"] > pmax or r["p"] < 0.90:
                        continue
                    first.setdefault(r["cid"], r)
                    if r["t"] - first[r["cid"]]["t"] <= 60:
                        depth[r["cid"]] += r["size"]
                if not first:
                    continue
                es = list(first.values())
                lost = sum(1 for e in es if not e["won"])
                pnl = sum((1 if e["won"] else 0) - e["p"] - FEE(e["p"]) for e in es)
                nd = len({int(e["t"] // 86400) for e in es})
                span = (max(e["t"] for e in es) - min(e["t"] for e in es)) / 86400 + 1
                print(f"  {zmin:3.1f}  {pmax:.3f}   {kind}   {len(es):6d}  {lost:4d}  {100 * lost / len(es):5.2f}   {100 * pnl / len(es):+7.2f}"
                      f"           {np.median([depth[e['cid']] for e in es]):8.0f}       {nd:3d}   {len(es) / span:6.1f}")


table(rows, "far NO, first qualifying trade per market (price 0.90..pmax): z = distance / (sigma sqrt(tau))")
# calibration by z bucket, all trades (not one per market): price vs win
print("\ncalibration of no-side trades by z (all trades, size-weighted): z bucket, n, shares, avg price, won share")
for lo, hi in ((0, 1), (1, 2), (2, 2.5), (2.5, 3), (3, 3.5), (3.5, 4), (4, 5), (5, 99)):
    sel = [r for r in rows if lo <= r["z"] < hi and r["p"] >= 0.9]
    if not sel:
        continue
    w = sum(r["size"] for r in sel)
    print(f"  {lo:>4}-{hi:<4} n {len(sel):6d}  shares {w:10.0f}  price {sum(r['p'] * r['size'] for r in sel) / w:.4f}  "
          f"won {sum(r['size'] for r in sel if r['won']) / w:.4f}  markets {len({r['cid'] for r in sel})}  lost mkts {len({r['cid'] for r in sel if not r['won']})}")

# B. after a touch
print("\nB. YES bought after our touch second (taker buy YES / sale of NO), price < 0.99, by delay (trade time = chain time, +2-3 s):")
bins = ((0, 3), (3, 10), (10, 30), (30, 120), (120, 900))
agg = defaultdict(lambda: [0, 0.0, 0.0, set()])
for cid, tr in T.items():
    m = M.get(cid)
    tt = TS.get(cid)
    if not m or tt in (None, "nodata"):
        continue
    for t, side, outc, size, price in ((r[0], r[1], r[2], r[3], r[4]) for r in tr):
        if outc == "Yes" and side == "B":
            p = price
        elif outc == "No" and side == "S":
            p = 1 - price
        else:
            continue
        dt = t - tt
        if p >= 0.99 or dt < 0:
            continue
        for a, b in bins:
            if a <= dt < b:
                g = agg[(a, b)]
                g[0] += 1; g[1] += size; g[2] += size * (1 - p); g[3].add(cid)
for (a, b), (n, sh, prof, cids) in sorted(agg.items()):
    print(f"  {a:>4}-{b:<4}s  trades {n:5d}  shares {sh:9.0f}  profit if won ${prof:9.2f}  markets {len(cids)}")
