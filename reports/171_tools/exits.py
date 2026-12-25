#!/usr/bin/env python3
"""Section 8 of reports/171: our resting ask against sales that only ever go to a bid (at exactly our limit), on the tapes of closed markets.
python exits.py DIR [DIR ...]      (folders of tapes.py)"""
import bisect
import gzip
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from replay import C, DAY, FAMILY, P, RATE, at                 # noqa: E402

BACK = (0.03, 0.05, 0.08, 0.13)
OCT = 1790812800                                               # 1 Oct 2026


def exits(tp, v, j0, a, close, won, rate, buys, sells):
    """[(dollars a share, its time)]: our ask rests 3 cents under the old value; then for every BACK: sold to the first bid of v - back or more; all of them: to a bid after a day, else the payout"""
    n, te, c1 = len(tp.t), tp.t[j0], a + P.fee(rate, a)
    b = next((j for j in range(bisect.bisect_left(tp.t, te + DAY), n) if j in sells and tp.n[j] >= 5), None)
    xt, xp, bid = (tp.t[b], sells[b], True) if b is not None and tp.t[b] < close else (close, won, False)
    end = (xp - (P.fee(rate, xp) if bid else 0) - c1, xt)
    tg = max(P.target(v, C), a + 0.01)
    hit = next((tp.t[j] for j in range(bisect.bisect_right(tp.t, te), n) if j in buys and buys[j] > tg + 1e-9), None)
    out = [(tg - c1, hit) if hit is not None and hit <= max(xt, te + DAY) else end]
    for back in BACK:
        lim = max(v - back, a + 0.03)
        j = next((j for j in range(j0 + 1, n) if j in sells and sells[j] >= lim - 1e-9 and tp.n[j] >= 5 and tp.t[j] >= te + 30), None)
        out.append((lim - P.fee(rate, lim) - c1, tp.t[j]) if j is not None and tp.t[j] <= max(xt, te + DAY) else end)
    return out


def event(x):
    d, e = x
    f, fam = os.path.join(d, "tapes", e[0] + ".json.gz"), P.fam(e[1])
    if not os.path.exists(f) or e[3] > C.event_volume or fam in ("price", "esports"):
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
        ask, bid = {i: p for i, (p, a) in enumerate(zip(tp.p, tp.a)) if a}, {i: p for i, (p, a) in enumerate(zip(tp.p, tp.a)) if not a}
        side, free = [(ask, bid), ({i: 1 - p for i, p in bid.items()}, {i: 1 - p for i, p in ask.items()})], {0: 0, 1: 0}
        for i, t in enumerate(tp.t):
            z = tp.dip(i, C)
            if not z or t > T - DAY or t < free[z[0]]:
                continue
            s, v, a0 = z
            if tp.burst(t) >= C.quiet:
                free[s] = t + 3600
                continue
            b, q = side[s]
            x1 = exits(tp, v, i, a0, close, float(pr[s]), rate, b, q)
            free[s] = max(x1[0][1], t + 3600)
            j = next((j for j in range(i + 1, bisect.bisect_right(tp.t, t + 3600)) if tp.t[j] >= t + 60 and j in b and tp.n[j] >= 5 and b[j] <= v - C.drop + 1e-9), None)
            out.append((e[0], end[:10], t, x1, exits(tp, v, j, b[j], close, float(pr[s]), rate, b, q) if j is not None else None))
    return out


def line(x, k, w):
    v, h, g = 100 * np.array([q[w][k][0] for q in x]), np.array([q[w][k][1] - q[2] for q in x]) / 3600, {}
    for q, y in zip(x, v):
        g[q[0]] = g.get(q[0], 0) + y - v.mean()
    return f"{v.mean():+5.1f} (t {v.mean() / (sum(y * y for y in g.values()) ** .5 / len(x)):4.1f}, in the red {np.mean(v < 0):.0%}, locked {h.mean():.0f} h)"


if __name__ == "__main__":
    ev = []
    for d in sys.argv[1:]:
        with open(os.path.join(d, "events.json")) as f:
            ev += [(d, e) for e in json.load(f)]
    with Pool(4) as p:
        Q = [r for x in p.imap_unordered(event, ev, chunksize=20) for r in x]
    for w, who in (3, "the first buyer"), (4, "after somebody else"):
        for name, ok in (("before May 2026", lambda q: q[1] < "2026-05-01"), ("May - Sep", lambda q: q[1] >= "2026-05-01" and q[2] < OCT), ("since Oct", lambda q: q[1] >= "2026-05-01" and q[2] >= OCT)):
            X = [q for q in Q if ok(q) and q[w] is not None]
            print(f"== {who}, {name}: {len(X)} purchases, cents a share")
            for k, what in enumerate(["our ask rests"] + [f"only to a bid of the old value - {100 * b:.0f}" for b in BACK]):
                print("  ", what.ljust(36), line(X, k, w))
