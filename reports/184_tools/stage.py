#!/usr/bin/env python3
"""Section 3 of reports/184: the live stage of config/dips_live.toml on the tapes of markets (folders of reports/171_tools/tapes.py): how much a day, how deep, and how often a test that starts on
any day of the period ends at its own limit. The orders, the limits and their arithmetic are those of pmbot/bot/mirror.py; purchases at the price of the trade in the tape, sales at exactly our limit.
python stage.py DIR [DIR ...]"""
import json
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path[:0] = [ROOT, os.path.join(ROOT, "reports", "171_tools")]
import exits as X                                               # noqa: E402
from pmbot.bot.mirror import MIN_USD, load_config, reserve, size                                    # noqa: E402

DAY = 86400
C = load_config(os.path.join(ROOT, "config", "dips_live.toml"), live_flag=True).mirror
K = 1 + X.BACK.index(0.05)                                       # sold to the first bid of the old value - 5 cents or more
plain = X.exits


def exits(tp, v, j0, a, close, won, rate, buys, sells):
    """... and with what the money needs: time and price of the purchase, the old value, the fee rate"""
    return plain(tp, v, j0, a, close, won, rate, buys, sells) + [(tp.t[j0], a, v, rate)]


X.exits = exits


def purchases(Q, w, part=1.0):
    """[(time, end, event, shares, dollars at risk, dollars reserved, result in dollars)] of the first buyers (w = 3) or of those after somebody else (w = 4).
    part < 1: only this part of them keeps its result; the others were priced right (they win as often as their price says, and pay the fee)"""
    dice = np.random.default_rng(1)
    out = []
    for q in Q:
        if q[w] is None:
            continue
        (r, te), (t, a, v, rate) = q[w][K], q[w][-1]
        if dice.random() >= part:
            r = float(dice.random() < a) - a - rate * a * (1 - a)
        o = size({"ask": round(a, 4), "cap": round(v - 0.20, 4)}, C)
        if o:
            n = o[1] / a
            out.append((t, te, q[0], n, o[1] + n * rate * a * (1 - a), reserve(o[1], rate), n * r))
    return sorted(out)


def test(P, t0, days, stop=None, most=None):
    """one test from t0 on: (result by day, purchases, day on which the money of the test was gone or None, refusals for lack of room, chances)"""
    stop, most = stop or C.test_stop, most or C.max_usd
    pos, real, n, no, by, over = [], 0.0, 0, 0, {}, None
    t1, seen = t0 + days * DAY, 0
    for p in P + [(t1, None, None, 0, 0, 0, 0)]:
        if p[0] < t0:
            continue
        if p[0] > t1:
            break
        for q in sorted((q for q in pos if q[1] <= p[0]), key=lambda q: q[1]):
            pos.remove(q)
            real += q[6]
            by[int((q[1] - t0) // DAY)] = by.get(int((q[1] - t0) // DAY), 0.0) + q[6]
            if over is None and min(most, stop + real) - sum(x[4] for x in pos) < reserve(MIN_USD, 0.05) and not pos:
                over = (q[1] - t0) / DAY
        if p[1] is None or over is not None:
            continue
        seen += 1
        if sum(q[2] == p[2] for q in pos) >= C.per_event or len(pos) >= C.open_max:
            continue
        if p[5] > min(most, stop + real) - sum(q[4] for q in pos):
            no += 1
            continue
        pos.append(p)
        n += 1
    return by, n, over, no, seen


def show(name, P, short=False):
    if len(P) < 50:
        return print(f"{name}: {len(P)} purchases, too few")
    a, b = P[0][0], P[-1][0]
    days = int((b - a) // DAY)
    by, n, over, no, seen = test(P, a, days + 1, stop=1e9, most=C.max_usd)
    d = np.array([by.get(k, 0.0) for k in range(days + 1)])
    c = np.cumsum(d)
    print(f"{name}: {days} days, {len(P) / days:.1f} chances a day; without the limit of the test {n / days:.1f} purchases a day, {d.mean():+.2f}$ a day (sd {d.std():.2f}), "
          f"worst day {d.min():+.2f}, deepest fall {(c - np.maximum.accumulate(np.maximum(c, 0))).min():+.2f}")
    for h in ((30,) if short else (14, 30, 60)):
        for stop in (C.test_stop,):
            r = [test(P, a + k * DAY, h, stop=stop) for k in range(0, days - h, 2)]
            if len(r) < 5:
                continue
            u = np.array([sum(x[0].values()) for x in r])
            print(f"   {h} days, limit -{stop:.0f}$: {len(r)} starts, the money of the test gone in {np.mean([x[2] is not None for x in r]):.0%}, result {np.mean(u):+.1f}$ on average, 10 % / half / 90 % of the starts "
                  f"{np.percentile(u, 10):+.1f} / {np.median(u):+.1f} / {np.percentile(u, 90):+.1f}, in the red {np.mean(u < 0):.0%}, {np.mean([x[1] for x in r]) / h:.1f} purchases a day, "
                  f"no room for {np.sum([x[3] for x in r]) / max(1, np.sum([x[4] for x in r])):.0%} of the chances")


if __name__ == "__main__":
    ev = []
    for d in sys.argv[1:]:
        with open(os.path.join(d, "events.json")) as f:
            ev += [(d, e) for e in json.load(f)]
    t = time.time()
    with Pool(4) as p:
        Q = [r for x in p.imap_unordered(X.event, ev, chunksize=20) for r in x]
    print(len(ev), "events,", len(Q), "quiet dips,", round(time.time() - t), "s")
    for w, who in (3, "the first buyer"), (4, "after somebody else"):
        for name, ok in (("May - Sep 2026", lambda q: q[1] >= "2026-05-01" and q[2] < X.OCT), ("since Oct 2026", lambda q: q[1] >= "2026-05-01" and q[2] >= X.OCT)):
            q = [q for q in Q if ok(q) and q[2] >= X.OCT - 153 * DAY]
            show(f"== {who}, {name}", purchases(q, w))
            for part in (0.5, 0.0):                              # what if real orders get only a part of it
                show(f"-- the same if {1 - part:.0%} of them have no advantage", purchases(q, w, part), short=True)
            for m, e in ((20, 2), (12, 1)):
                C.open_max, C.per_event = m, e
                show(f"-- up to {m} positions, {e} an event", purchases(q, w), short=True)
            C.open_max, C.per_event = 20, 1
