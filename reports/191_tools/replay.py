#!/usr/bin/env python3
"""The rule of the traps (reports/174) on the public orders of every market of events.json: a bid rests DEPTH under the best bid of its side; an order goes through it by one cent or more: bought;
offered at our price + DEPTH (minus BACK); what is not sold after 72 hours goes to the best bid; a market that ends first pays out.

There are no books here: the first level of an order that sells is taken as the best bid before it. That finds more purchases than really happen: on the winter's books 72 % of them were confirmed
(books.py), so plan.py and see.py count each purchase as 0.72. "near" = other orders moved that side in the six seconds before: the bid would have been on the move, never counted.

python replay.py DIR 2026-10-01 2026-12-25
-> DIR/bets.pkl    {(depth, back): [purchase, ...]}
-> DIR/panel.npz   one row a day and side: what the bot's ranking knows at 00:00 UTC (columns: PANEL)"""
import bisect
import collections
import gc
import glob
import math
import os
import pickle
import sys
import time
from multiprocessing import Pool

import numpy as np

from common import DAY, load, ts

HOLD = 72 * 3600.0
VARIANTS = ((.20, 0.0), (.20, .02), (.20, .05), (.15, 0.0), (.25, 0.0), (.30, 0.0), (.40, 0.0))
PANEL = "day market event side k10 k5 orders dollars hours_since best spread days_to_end market_volume event_volume age finance".split()
LO, HI = .10 - 1e-9, .90 + 1e-9
O, WIN = {}, [0.0, 0.0]


def fee(rate, p):
    return rate * p * (1 - p)


class Side:
    """The orders of one market from the point of view of one of its two outcomes: `h` hit its bids, `w` lifted its asks."""

    def __init__(self, a, up, s):
        self.f = (lambda p: p) if s == 0 else (lambda p: np.round(1 - p, 5))
        self.h, self.w = np.flatnonzero(up == (s == 1)), np.flatnonzero(up == (s == 0))
        self.ht, self.hfirst, self.hworst = a[self.h, 0], self.f(a[self.h, 2]), self.f(a[self.h, 3])
        self.wt, self.wfirst, self.wworst = a[self.w, 0], self.f(a[self.w, 2]), self.f(a[self.w, 3])

    def quote(self, x):
        """(best bid, spread) as the last orders before x show them, None = nothing known."""
        p, q = bisect.bisect_left(self.ht, x), bisect.bisect_left(self.wt, x)
        if p == 0 and q == 0:
            return None
        b, k = self.hfirst[p - 1] if p else None, self.wfirst[q - 1] if q else None
        if b is None:
            b = k - .02
        elif k is not None and k <= b and not self.ht[p - 1] > self.wt[q - 1]:
            b = k - .01
        return b, max(.001, k - b) if k is not None else .1


def bets_of(side, levels, a, s, depth, back, pay, closed, rate, last):
    """Every purchase of one side, one position at a time."""
    f, busy, out = side.f, 0.0, []
    where = {int(x): i for i, x in enumerate(side.h)}
    wide = [(where[k], v) for k, v in sorted(levels.items()) if k in where and WIN[0] <= a[k, 0] < WIN[1]]
    asks = {i: levels.get(int(x)) for i, x in enumerate(side.w)} if wide else {}
    ht, wt = side.ht, side.wt
    for q, lv in wide:
        top, low, t = side.hfirst[q], side.hworst[q], ht[q]
        price = math.floor((top - depth) * 100 + 1e-6) / 100
        if not LO <= top <= HI or t <= busy or price < .01 - 1e-9 or low > price - .01 + 1e-9:
            continue
        near = any(t - ht[i] <= 6 and abs(side.hfirst[i] - top) >= .02 - 1e-9 for i in range(max(0, q - 6), q))
        lp = f(lv[:, 0].astype(float))
        shares = float(lv[lp <= price - .01 + 1e-6, 1].sum())                       # traded a cent or more under our price
        target, t0, demand, total = round(price + depth - back, 4), t - 3, [], 0.0      # public times are ~3 s late
        limit = t0 + HOLD
        for i in range(bisect.bisect_right(wt, t + 3), len(wt)):                    # who would have bought from our ask: orders that went above it ...
            if wt[i] > limit + 3 or total >= 200:
                break
            if side.wworst[i] > target + 5e-4:
                v = asks.get(i)
                n = float(v[f(v[:, 0].astype(float)) > target + 5e-4, 1].sum()) if v is not None else a[side.w[i], 4]
                if n > 0:
                    demand.append((wt[i], n))
                    total += n
        for i in range(q + 1, len(ht)):                                            # ... or bids at it or better
            if ht[i] > limit + 3 or (demand and total >= 200 and ht[i] > demand[-1][0]):
                break
            if ht[i] > t + 3 and side.hfirst[i] >= target - 1e-9:
                v = levels.get(int(side.h[i]))
                demand.append((ht[i], float(v[f(v[:, 0].astype(float)) >= target - 1e-6, 1].sum()) if v is not None else a[side.h[i], 4]))
        demand.sort()
        sold, over = demand[0][0] if demand else 9e18, closed or 9e18
        if over <= limit:
            end = pay[s] if pay else None
        else:                                                                      # the best bid 72 hours later: the lower one of its neighbours in time
            i = bisect.bisect_left(ht, limit)
            seen = [side.hfirst[i]] if i < len(ht) else []
            if i - 1 > q and ht[i - 1] > t + 3:
                seen.append(side.hfirst[i - 1])
            v = min(seen) if seen else low if limit <= WIN[1] else None
            end = None if v is None or limit > WIN[1] + DAY else v - fee(rate, v)
        if sold <= min(limit, over):
            res = (target - price, "ask", (sold - t0) / 3600)
        else:
            res = (end - price, "payout" if over <= limit else "late", (min(over, limit) - t0) / 3600) if end is not None else None
        out.append(dict(s=s, t=t0, px=price, best=top, low=low, sh=shares, near=near, T=last, res=res, end=end, dem=demand[:40], hold=pay[s] - price if pay else None))
        busy = sold if res and res[1] == "ask" else min(limit, over)
    return out


def one(e):
    """One event: its purchases of every variant and its rows of the panel."""
    _, eid, event_end, _, fam, markets = e
    bets, rows, seen, base, flow = collections.defaultdict(list), [], {}, 0.0, []
    for m in markets:
        z = O.get(m[0])
        if z is None:
            base += m[5]
            continue
        o = np.argsort(z[0][:, 0], kind="stable")
        back_to = np.empty(len(o), int)
        back_to[o] = np.arange(len(o))
        a = z[0][o]
        seen[m[0]] = a, {int(back_to[k]): v for k, v in z[1].items()}
        base += max(0.0, m[5] - a[:, 4].sum())
        flow.append(a[:, [0, 4]])
    if not seen:
        return {}, rows
    flow = np.concatenate(flow)
    flow = flow[np.argsort(flow[:, 0])]
    et, ec = flow[:, 0], np.cumsum(flow[:, 1])

    def event_volume(x):
        return base + (ec[bisect.bisect_left(et, x) - 1] if len(et) and et[0] < x else 0.0)
    for m in markets:
        last = ts(m[2]) or ts(event_end)
        if m[0] not in seen or last is None:
            continue
        a, levels = seen[m[0]]
        closed, start, rate = ts(m[3]), ts(m[7]) or a[0, 0], m[6]
        pr = [float(x) for x in m[4]] if len(m[4]) == 2 else []
        pay = pr if closed and sorted(pr) == [0.0, 1.0] else None
        t, up, cum = a[:, 0], a[:, 1] > .5, np.cumsum(a[:, 4])
        before = max(0.0, m[5] - cum[-1])

        def volume(x):
            return before + (cum[bisect.bisect_left(t, x) - 1] if t[0] < x else 0.0)
        reach = np.abs(a[:, 3] - a[:, 2])
        usd = np.cumsum(a[:, 4] * np.where(up, 1 - (a[:, 2] + a[:, 3]) / 2, (a[:, 2] + a[:, 3]) / 2))
        c10, c5 = np.cumsum(reach >= .10 - 1e-9), np.cumsum(reach >= .05 - 1e-9)
        sides = [Side(a, up, s) for s in (0, 1)]
        for d in range(int((max(WIN[0], start, t[0]) - WIN[0]) // DAY) + 1, int((WIN[1] - WIN[0]) // DAY)):
            x = WIN[0] + d * DAY
            if x >= min(WIN[1], closed or WIN[1]):
                break
            i, j = bisect.bisect_left(t, x), bisect.bisect_left(t, x - 14 * DAY)
            if i == 0:
                continue
            k10, k5, dollars = (c[i - 1] - (c[j - 1] if j else 0) for c in (c10, c5, usd))
            for s in (0, 1):
                q = sides[s].quote(x)
                if q and LO <= q[0] <= HI:
                    rows.append((d, m[0], s, k10, k5, i - j, dollars, (x - t[i - 1]) / 3600, *q, (last - x) / DAY, volume(x), event_volume(x), (x - start) / DAY, fam == "finance"))
        for s in (0, 1):
            for v in VARIANTS:
                for b in bets_of(sides[s], levels, a, s, *v, pay, closed, rate, last):
                    bets[v].append(dict(b, ev=eid, cid=m[0], fam=fam, mvol=volume(b["t"] + 3), evol=event_volume(b["t"] + 3), age=(b["t"] + 3 - start) / DAY))
    return dict(bets), rows


if __name__ == "__main__":
    d = sys.argv[1]
    WIN[:] = ts(sys.argv[2] + "T00:00:00Z"), ts(sys.argv[3] + "T00:00:00Z")
    t0 = time.time()
    gc.disable()
    for f in sorted(glob.glob(os.path.join(d, "orders", "*.pkl"))):
        with open(f, "rb") as h:
            O.update(pickle.load(h))
    gc.freeze()
    U = sorted(load(os.path.join(d, "events.json")), key=lambda e: -sum(len(O[m[0]][0]) for m in e[5] if m[0] in O))
    print(len(O), "markets,", sum(len(v[0]) for v in O.values()), "orders,", round(time.time() - t0), "s", flush=True)
    with Pool(4) as p:
        X = list(p.imap_unordered(one, U, chunksize=4))
    B, P = collections.defaultdict(list), [r for x in X for r in x[1]]
    for x in X:
        for k, v in x[0].items():
            B[k] += v
    with open(os.path.join(d, "bets.pkl"), "wb") as f:
        pickle.dump(dict(B), f)
    ids, ev = {c: i for i, c in enumerate(sorted({r[1] for r in P}))}, {m[0]: i for i, e in enumerate(U) for m in e[5]}
    np.savez(os.path.join(d, "panel.npz"), A=np.array([(r[0], ids[r[1]], ev[r[1]], *r[2:]) for r in P], np.float32), cid=np.array(sorted(ids, key=ids.get)))
    print({k: len(v) for k, v in B.items()}, "purchases;", len(P), "rows of the panel,", round(time.time() - t0), "s")
