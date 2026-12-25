#!/usr/bin/env python3
"""The public orders of the markets of events.json (2 000 shares traded or more). One taker order = one transaction: its first row is the taker, the others are the bids or asks it met = the levels
of the book it went through. No addresses are kept.

python orders.py DIR 2026-10-01 2026-12-25
-> DIR/orders/NNN.pkl   {condition id: (array [[time, 1 = bought YES / 0 = sold YES, first level, worst level, shares]], {row: array [[YES price, shares]] of an order over 5 cents or more})}"""
import os
import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from common import load, trades, ts


def compact(rows):
    out, g, key = {}, [], None

    def close():
        if len(g) < 2:
            return
        t = g[0]
        up = (t["side"] == "BUY") == (int(t["outcome_index"]) == 0)
        lv = [(float(x["price"]) if int(x["outcome_index"]) == 0 else round(1 - float(x["price"]), 5), float(x["size"])) for x in g[1:]]
        ps = [p for p, _ in lv]
        first, worst = (min(ps), max(ps)) if up else (max(ps), min(ps))
        o, levels = out.setdefault(t["condition_id"].lower(), ([], {}))
        if abs(first - worst) >= 0.05 - 1e-9:
            levels[len(o)] = np.array(lv, np.float32)
        o.append((int(t["timestamp"]), up, first, worst, sum(q for _, q in lv)))
    for x in rows:
        k = (x["condition_id"], x["transaction_hash"])
        if k != key:
            close()
            g, key = [], k
        g.append(x)
    close()
    return {c: (np.array(o, np.float64), lv) for c, (o, lv) in out.items()}


if __name__ == "__main__":
    d, a, z = sys.argv[1], ts(sys.argv[2] + "T00:00:00Z"), ts(sys.argv[3] + "T00:00:00Z")
    L = sorted((m[5], m[0]) for e in load(os.path.join(d, "events.json")) for m in e[5] if m[5] >= 2000 and not (m[3] and ts(m[3]) and ts(m[3]) < a))
    parts, cur, s = [], [], 0.0
    for v, c in L:                                             # small markets together, a big one alone
        if cur and (s + v > 150000 or len(cur) >= 20):
            parts, cur, s = parts + [cur], [], 0.0
        cur.append(c)
        s += v
    parts += [cur] if cur else []
    os.makedirs(os.path.join(d, "orders"), exist_ok=True)
    t0, cut = time.time(), []

    def one(p):
        rows, ok = trades(p, a, z)
        if not ok and len(p) > 1:                              # too much for one reading: market by market
            return {k: v for c in p for k, v in one([c]).items()}
        if not ok:
            cut.append(p[0])
        return compact(rows)
    with ThreadPoolExecutor(14) as ex:
        for k in range(0, len(parts), 100):
            f = os.path.join(d, "orders", f"{k // 100:03d}.pkl")
            if os.path.exists(f):
                continue
            out = {c: v for x in ex.map(one, parts[k:k + 100]) for c, v in x.items()}
            with open(f, "wb") as h:
                pickle.dump(out, h)
            print(min(k + 100, len(parts)), "of", len(parts), "parts,", round(time.time() - t0), "s", flush=True)
    print("done;", len(cut), "markets were too long for 80 000 rows: their oldest orders are missing")
