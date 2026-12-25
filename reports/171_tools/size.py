#!/usr/bin/env python3
"""Section 10 of reports/171: how much money lies in the quiet dips from 10 cents on, for the first buyer of each, on the tapes of closed markets.
python size.py DIR [DIR ...] [--price]      (folders of tapes.py; --price = only the markets on prices, which the bot leaves out)

Bought at the price and in the size of the first buyer (up to 200 shares). Sold piece by piece to the bids of the tape at their own prices and sizes (>= 5 shares): from 30 s on at the old value - 5 cents or
better, from 24 h on at any price; what is left gets the payout. One position a side at a time. Then wallets that get only a part of the chances, and earlier ways out."""
import bisect
import gzip
import heapq
import json
import os
import sys
from collections import Counter
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from replay import C, DAY, FAMILY, P, RATE, at                 # noqa: E402

PRICE, MAY, OCT, HOURS = "--price" in sys.argv, 1777593600, 1790812800, (1, 6, 24)


def event(x):
    d, e = x
    f, fam = os.path.join(d, "tapes", e[0] + ".json.gz"), P.fam(e[1])
    if not os.path.exists(f) or e[3] > C.event_volume or (fam != "price" if PRICE else fam in ("price", "esports")):
        return []
    by, out = {}, []
    with gzip.open(f) as g:
        for r in json.load(g):
            by.setdefault(int(r[1]), []).append(r)
    for k, rows in by.items():
        _, end, closed, pr, ft = e[4][k][:5]
        end = end or e[2]
        if len(rows) < 3 or not end or len(pr) != 2 or {str(pr[0]), str(pr[1])} != {"0", "1"}:
            continue
        rows.sort(key=lambda r: r[0])
        T, close = at(end), at(closed) if closed else at(end)
        rate = RATE.get(ft, .05) if ft else FAMILY.get(fam, .031) if end < "2026-05-01" else 0.0
        tp = P.Tape()
        tp.t, tp.p, tp.n = [r[0] for r in rows], [r[4] if r[2] == 0 else 1 - r[4] for r in rows], [r[5] for r in rows]
        tp.a = [(r[3] == 1) == (r[2] == 0) for r in rows]
        sells = [{i: p for i, (p, a) in enumerate(zip(tp.p, tp.a)) if not a}, {i: 1 - p for i, (p, a) in enumerate(zip(tp.p, tp.a)) if a}]
        free, n = {0: 0.0, 1: 0.0}, len(tp.t)
        for i, t in enumerate(tp.t):
            z = tp.dip(i, C, .10)
            if not z or t > T - DAY or t < free[z[0]]:
                continue
            s, v, a = z
            if tp.burst(t) >= C.quiet:
                free[s] = t + 3600
                continue
            q, won, c1, lim, ap = sells[s], float(pr[s]), a + P.fee(rate, a), max(v - C.take, a + .03), tp.apart(t)
            bids = [(tp.t[u], q[u], tp.n[u]) for u in range(i + 1, n) if u in q and tp.n[u] >= 5 and tp.t[u] < close]
            m = min(tp.n[i], 200.0)
            left, got, locked, last = m, 0.0, 0.0, t
            for bt, bp, bn in bids:
                if left < 1:
                    break
                if bt >= t + 30 and (bp >= lim - 1e-9 or bt >= t + DAY):
                    k_ = min(left, bn)
                    left, got, locked, last = left - k_, got + k_ * (bp - P.fee(rate, bp)), locked + k_ * (bt - t), bt
            if left >= 1:
                got, locked, last = got + left * won, locked + left * (close - t), close
            ways = []
            for h in HOURS:                                    # all of it at once: (result a share, hours)
                w = next(((bp, bt) for bt, bp, _ in bids if bt >= t + 30 and (bp >= lim - 1e-9 or bt >= t + 3600 * h)), None)
                ways.append((w[0] - P.fee(rate, w[0]) - c1, (w[1] - t) / 3600) if w else (won - c1, (close - t) / 3600))
            free[s] = max(last, t + 3600)
            out.append((e[0], end[:10], t, v - a, a, m, ap is not None and ap <= C.apart + 1e-9, got / m - c1, locked / m / 3600, ways))
    return out


def wallet(x):
    """dollars and purchases a day, deepest fall, dollars in the market: every chance is ours with probability `f`; 3 % of the wallet a purchase, two open ones an event; 10-20 cents only while 30 % is free"""
    rows, f, W, small, seed, days = x
    ok = np.random.default_rng(seed).random(len(rows)) < f
    pos, evs, locked, usd, n, low, top, area, last = [], Counter(), 0.0, 0.0, 0, 0.0, 0.0, 0.0, rows[0][2]
    for q, mine in zip(rows, ok):
        ev, t, dip, a = q[0], q[2], q[3], q[4]
        deep = dip >= C.drop - 1e-9
        if not mine or not (deep or small):
            continue
        while pos and pos[0][0] <= t:
            te, k, cost, pnl = heapq.heappop(pos)
            area, last, usd, locked = area + locked * (te - last), te, usd + pnl, locked - cost
            evs[k] -= 1
            top = max(top, usd)
            low = min(low, usd - top)
        area, last, eq = area + locked * (t - last), t, W + min(0.0, usd)
        m = int(min(q[5], .03 * eq / a))
        if evs[ev] >= C.per_event or m < 5 or m * a < 1.05 or locked + m * a > eq or not deep and eq - locked < .3 * eq:
            continue
        heapq.heappush(pos, (t + 3600 * q[8], ev, m * a, m * q[7]))
        locked, n = locked + m * a, n + 1
        evs[ev] += 1
    return (usd + sum(p[3] for p in pos)) / days, n / days, low, area / max(1, last - rows[0][2])


def main():
    ev = []
    for d in (a for a in sys.argv[1:] if not a.startswith("-")):
        with open(os.path.join(d, "events.json")) as f:
            ev += [(d, e) for e in json.load(f)]
    with Pool(4) as p:
        Q = sorted((r for x in p.imap_unordered(event, ev, chunksize=20) for r in x), key=lambda r: r[2])
        S = (("before May 2026", lambda q: q[2] < MAY), ("May - Sep", lambda q: MAY <= q[2] < OCT), ("since Oct", lambda q: q[2] >= OCT))
        for name, ok in S:
            for sure in (True, False):
                for lo, hi in ((.10, .15), (.15, .20), (.20, .30), (.30, 1)):
                    x = [q for q in Q if ok(q) and q[6] == sure and lo - 1e-9 <= q[3] < hi - 1e-9]
                    if len(x) < 30:
                        continue
                    r, g = np.array([q[7] for q in x]), Counter()
                    for q, y in zip(x, r - r.mean()):
                        g[q[0]] += y
                    days, usd = max(1, len({int(q[2] // DAY) for q in x})), sum(q[7] * q[5] for q in x)
                    print(f"{name:16s} dip {100 * lo:2.0f}-{100 * hi:3.0f} c, old prices {'agree ' if sure else 'differ'}: {len(x) / days:5.1f} a day, {100 * r.mean():+5.1f} c a share (t {r.mean() / (sum(v * v for v in g.values()) ** .5 / len(x)):4.1f}), "
                          f"{usd / sum(q[4] * q[5] for q in x):+4.0%} of the money, all of them ${usd / days:4.0f} a day, half of the purchases under ${np.median([q[4] * q[5] for q in x]):.0f}; sold from "
                          + ", ".join(f"{h} h {100 * np.mean([q[9][i][0] for q in x]):+.1f} c in {np.median([q[9][i][1] for q in x]):.0f} h" for i, h in enumerate(HOURS)))
        for name, ok in S[1:]:
            x = [q for q in Q if ok(q) and q[6]]
            if PRICE or not x:
                continue
            days = (x[-1][2] - x[0][2]) / DAY
            J = [(f, W, small) for f in (.3, .1) for W in (300.0, 1000.0, 3000.0) for small in (False, True)]
            for (f, W, small), k in zip(J, range(len(J))):
                r = np.mean(p.map(wallet, [(x, f, W, small, seed, days) for seed in range(4)]), axis=0)
                print(f"{name}, ours {f:.0%} of the chances, wallet ${W:.0f}, dips from {10 if small else 20} c: {r[0]:+6.2f}$ a day, {r[1]:4.1f} purchases, deepest fall ${r[2]:.0f}, in the market ${r[3]:.0f}")


if __name__ == "__main__":
    main()
