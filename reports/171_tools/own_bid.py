#!/usr/bin/env python3
"""Section 10 of reports/171: our OWN bid put into the book a minute after a dip in a quiet market, on the tapes of closed markets.
python own_bid.py DIR [DIR ...]      (folders of tapes.py)

The dip: somebody bought, or somebody sold, a side at least 20 cents under its value of an hour ago. Our bid waits 24 hours at the value less 8 .. 25 cents. It is filled only when somebody sells strictly
below it (then ours was the better price); no fee for us. Sold as in exits.py: to the first bid of the value - 5 cents, from a day on to any bid, else the payout."""
import bisect
import gzip
import json
import os
import sys
from collections import Counter
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from exits import exits                                        # noqa: E402
from replay import C, DAY, FAMILY, P, RATE, at                 # noqa: E402

UNDER = (0.08, 0.12, 0.16, 0.20, 0.25)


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
        side, free = [(ask, bid), ({i: 1 - p for i, p in bid.items()}, {i: 1 - p for i, p in ask.items()})], {0: 0.0, 1: 0.0}
        for i, t in enumerate(tp.t):
            v = tp.value(t) if tp.n[i] >= 5 and t <= T - DAY else None
            if v is None:
                continue
            for s in (0, 1):
                w, p = (v, tp.p[i]) if s == 0 else (1 - v, 1 - tp.p[i])
                if w - p < C.drop - 1e-9 or not C.lo <= p < C.hi or t < free[s]:
                    continue
                free[s] = t + 6 * 3600
                if tp.burst(t) >= C.quiet:
                    continue
                buys, sells = side[s]
                last = bisect.bisect_right(tp.t, min(t + DAY, T - 7200))
                for u in UNDER:
                    ours = w - u
                    if ours <= .03:
                        continue
                    j = next((j for j in range(bisect.bisect_left(tp.t, t + 60), last) if j in sells and tp.n[j] >= 5 and sells[j] < ours - 1e-6), None)
                    r = None if j is None else exits(tp, w, j, ours, close, float(pr[s]), rate, buys, sells)[2][0] + P.fee(rate, ours)
                    out.append((e[0], t, "bought" if i in buys else "sold", u, r))
    return out


if __name__ == "__main__":
    ev = []
    for d in sys.argv[1:]:
        with open(os.path.join(d, "events.json")) as f:
            ev += [(d, e) for e in json.load(f)]
    with Pool(4) as p:
        Q = [r for x in p.imap_unordered(event, ev, chunksize=20) for r in x]
    for who in ("bought", "sold"):
        for u in UNDER:
            line = []
            for a, b in ((0, 1777593600), (1777593600, 1790812800), (1790812800, 9e9)):           # before May 2026, May - Sep, since Oct
                x = [q for q in Q if q[2] == who and q[3] == u and a <= q[1] < b]
                f = [q for q in x if q[4] is not None]
                m, g = np.mean([q[4] for q in f]), Counter()
                for q in f:
                    g[q[0]] += q[4] - m
                line.append(f"{len(x)} bids, {len(f) / len(x):.0%} filled, {100 * m:+.1f} c a share (t {m / (sum(v * v for v in g.values()) ** .5 / len(f)):.0f})")
            print(f"somebody {who} it cheaply, our bid {100 * u:.0f} c under the value:", " | ".join(line))
