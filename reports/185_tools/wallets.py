#!/usr/bin/env python3
"""Who already waits at the bottom of these falls, and what does the exchange say they earned? For every purchase of replay.py (depth 20 c) the makers of that order that bought 15 cents or more under its
first level; then every wallet with FIVE or more such falls (chosen by the number, not by the result). Addresses stay in memory: only hash tags are printed, only tags are saved.

python wallets.py DIR 2026-10-01          -> DIR/wallets.pkl"""
import collections
import hashlib
import os
import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from common import DATA, DAY, get, trades, ts

ADDRESS = {}


def tag(address):
    t = hashlib.sha256((address or "").lower().encode()).hexdigest()[:10]
    ADDRESS[t] = address
    return t


def falls(job):
    """The makers of the deep part of every fall of one market -> [(event, side, time, first level, [(price, shares, tag)])]"""
    cid, bets = job
    rows, ok = trades([cid], min(b["t"] for b in bets), time.time(), pages=60)
    orders, out = collections.defaultdict(list), []
    for x in rows:
        orders[x["transaction_hash"]].append(x)
    for b in bets:
        best = None
        for v in orders.values():
            if len(v) < 2 or abs(int(v[0]["timestamp"]) - b["t"] - 3) > 1 or ((v[0]["side"] == "BUY") == (int(v[0]["outcome_index"]) == 0)) != (b["s"] == 1):
                continue
            lv = [(round(float(x["price"]) if int(x["outcome_index"]) == b["s"] else 1 - float(x["price"]), 4), float(x["size"]), x["proxy_wallet"]) for x in v[1:]]
            top = max(p for p, _, _ in lv)
            reach = top - min(p for p, _, _ in lv)
            if reach >= .2 - 1e-9 and (best is None or reach > best[0]):
                best = reach, top, lv
        if best:
            out.append((b["ev"], b["s"], b["t"], best[1], [(p, n, tag(a)) for p, n, a in best[2] if best[1] - p >= .15 - 1e-9]))
    return out, ok


def record(t):
    d = (get(DATA + "/v2/user-pnl", {"user": ADDRESS[t], "interval": "all", "fidelity": "1d"}) or {}).get("data")
    pts = d.get("points") if isinstance(d, dict) else d
    return t, [(int(p["timestamp"]), float(p["economic_pnl"]), float(p.get("volume_usdc") or 0)) for p in pts or []]


if __name__ == "__main__":
    d, since = sys.argv[1], ts(sys.argv[2] + "T00:00:00Z")
    with open(os.path.join(d, "bets.pkl"), "rb") as f:
        B = [b for b in pickle.load(f)[.20, 0.0] if not b["near"]]
    by = collections.defaultdict(list)
    for b in B:
        by[b["cid"]].append(b)
    t0 = time.time()
    with ThreadPoolExecutor(14) as ex:
        X = list(ex.map(falls, by.items()))
    F, n = [f for x, _ in X for f in x], collections.Counter()
    for *_, deep in F:
        n.update({t for _, _, t in deep})
    K = [t for t, k in n.items() if k >= 5]
    print(f"{len(B)} falls in {len(by)} markets ({sum(not ok for _, ok in X)} not read to the end), {len(F)} found again; {len(n)} wallets bought at the bottom, {len(K)} of them five times or more; {time.time() - t0:.0f} s", flush=True)
    with ThreadPoolExecutor(6) as ex:
        R = dict(ex.map(record, K))
    with open(os.path.join(d, "wallets.pkl"), "wb") as f:
        pickle.dump((F, dict(n), R), f)
    rows = []
    for t in K:
        p = R[t]
        if p:
            at = [next((x[i] for x in reversed(p) if x[0] <= since), 0.0) for i in (1, 2)]
            rows.append((t, n[t], p[-1][1] - at[0], p[-1][2] - at[1], max(1.0, min(time.time() - since, time.time() - p[0][0]) / DAY)))
    for lo, hi in ((0, 5e3), (5e3, 2e4), (2e4, 1e5), (1e5, 1e6), (1e6, 1e12), (0, 1e12)):
        x = np.array([r[2:] for r in rows if lo <= r[3] < hi])
        if len(x):
            print(f"turnover ${lo:,.0f} - {hi:,.0f}: {len(x)} wallets, {np.mean(x[:, 0] > 0):.0%} in the plus, together ${x[:, 0].sum():+,.0f} = {100 * x[:, 0].sum() / x[:, 1].sum():+.1f} % of the turnover, "
                  f"a day: median ${np.median(x[:, 0] / x[:, 2]):+.1f}")
    for t, k, gain, usd, days in sorted(rows, key=lambda r: -r[1])[:25]:
        print(f"  {t} {k:4d} falls, ${gain:+9.0f} = ${gain / days:+6.1f} a day on ${usd:10,.0f}")
