#!/usr/bin/env python3
"""The bot's own behaviour on real books (books_get.py), step by step: a bid is placed after 3 s of rest, pulled at once when it stands closer than DEPTH - 2 c to the best bid, raised after 120 calm seconds
when it stands further than DEPTH + 3 c; every action takes LAT seconds. A purchase needs (1) the best bid of the others below our live bid and (2) an order whose public levels reach a cent or more under
our price ("proven"). With (1) and any sale on the tape at that moment it is kept too, marked not proven: the worst reading of the unknown.
Sold at the old best bid (or the first bid / trade there), after 72 hours to the best bid, else paid out.

python books.py BOOKS ORDERS TAPES [TAPES ...]      LAT=0.4 DEPTH=0.20 from the environment
   BOOKS  = folder of books_get.py;  ORDERS = folder of orders.py (.../orders);  TAPES = folders of reports/171_tools/tapes.py (every taker trade of the closed markets)
-> prints the result, BOOKS/bets_LAT_DEPTH.pkl"""
import bisect
import collections
import glob
import gzip
import json
import math
import os
import pickle
import sys
import time
from multiprocessing import Pool

import numpy as np

from common import t_by

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "171_tools"))
from replay import DAY, FAMILY, RATE, P, at                    # noqa: E402

LAT, DEPTH = float(os.environ.get("LAT", ".4")), float(os.environ.get("DEPTH", ".20"))
NEAR, FAR, CALM, SETTLE, LO, HI, HOLD = .02, .03, 120.0, 3.0, .10, .90, 72 * 3600.0
SKIP = {"mentions", "tweets", "price", "weather"}              # not the bot's families
BOOK, ORDERS = [], {}


def cents(x):
    return math.floor(x * 100 + 1e-6) / 100


def init(d, orders):
    BOOK.extend(np.load(os.path.join(d, n + ".npy"), mmap_mode="r") for n in "tcba")
    for f in glob.glob(os.path.join(orders, "*.pkl")):
        with open(f, "rb") as h:
            for c, (a, levels) in pickle.load(h).items():      # only the orders that went through 15 cents or more are needed
                ORDERS[c] = sorted(((a[i, 0], a[i, 1] > .5, [(float(p), float(q)) for p, q in lv]) for i, lv in levels.items() if abs(a[i, 3] - a[i, 2]) >= .15 - 1e-6), key=lambda o: o[0])


def jobs(d, tapes):
    """[(tape file, event, [(number of the market in the event, first row, last row of its book)])]"""
    code = np.asarray(np.load(os.path.join(d, "c.npy"), mmap_mode="r"))
    with open(os.path.join(d, "tokens.json")) as f:
        tokens = json.load(f)
    u, i = np.unique(code, return_index=True)
    span, seen, out = {tokens[x][2]: (int(a), int(b)) for x, a, b in zip(u, i, np.append(i[1:], len(code)))}, set(), []
    for folder in tapes:
        with open(os.path.join(folder, "events.json")) as f:
            for e in json.load(f):
                file, mk = os.path.join(folder, "tapes", f"{e[0]}.json.gz"), [(k, *span[m[0]]) for k, m in enumerate(e[4]) if m[0] in span]
                if mk and e[0] not in seen and P.fam(e[1]) not in SKIP and os.path.exists(file):
                    seen.add(e[0])
                    out.append((file, e, mk))
    return out


def one(job):
    file, e, mk = job
    out, stood, by, fam = [], 0.0, collections.defaultdict(list), P.fam(e[1])
    with gzip.open(file) as f:
        for r in json.load(f):                                 # [time, market, outcome, bought?, price, shares, ...]
            by[int(r[1])].append(r)
    flow = sorted((r[0], r[4] * r[5]) for v in by.values() for r in v)
    et, ev = [x[0] for x in flow], np.cumsum([x[1] for x in flow])
    for k, i, j in mk:
        m, rows = e[4][k], sorted(by.get(k, []), key=lambda r: r[0])
        if not (m[1] or e[2]) or not rows:
            continue
        last = at(m[1] or e[2])
        closed = at(m[2]) if m[2] else last
        pay = [float(x) for x in m[3]] if sorted(map(str, m[3])) == ["0", "1"] else None
        rate = RATE.get(m[4], .05) if m[4] else FAMILY.get(fam, .031)
        tr, mv, big = [float(r[0]) for r in rows], np.cumsum([r[4] * r[5] for r in rows]), ORDERS.get(m[0], [])
        bt = [o[0] for o in big]
        tt, b0, a0 = np.asarray(BOOK[0][i:j]) / 1000.0, np.asarray(BOOK[2][i:j], float), np.asarray(BOOK[3][i:j], float)
        n, used = len(tt), set()
        for s in (0, 1):
            b = np.round(b0 if s == 0 else 1 - a0, 4)
            sells = [(r[0], r[5]) for r in rows if (r[3] == 0) == (r[2] == s)]
            st = [x[0] for x in sells]

            def level(x, s=s):
                return x if s == 0 else 1 - x
            bid, since, ref, ref_t, high_t, high, dead, busy = None, 0.0, None, 0.0, None, None, [], 0.0      # dead: bids whose cancel is on its way
            for q in range(n):
                t, v = tt[q], b[q]
                if q and t > busy:
                    hit = None
                    for px, _ in ([(bid, since)] if bid is not None and since <= t else []) + [(x, y) for x, y, z in dead if z > t and y <= t]:
                        if v >= px - 1e-9:
                            continue                           # somebody else still bids at least as much as we do
                        o = next((o for o in big[bisect.bisect_left(bt, t - 1.5):bisect.bisect_right(bt, t + 9)]
                                  if o[1] == (s == 1) and id(o) not in used and min(level(x) for x, _ in o[2]) <= px - .01 + 1e-6), None)
                        some = sells[bisect.bisect_left(st, t - 1):bisect.bisect_right(st, t + 9)]
                        if o or some:
                            hit = px, o, some
                            break
                    if hit:
                        px, o, some = hit
                        if o:
                            used.add(id(o))
                        shares = sum(z for x, z in o[2] if level(x) <= px - .01 + 1e-6) if o else sum(x[1] for x in some)
                        x = bisect.bisect_right(tr, t) - 1
                        event_volume = ev[bisect.bisect_right(et, t) - 1] if et and et[0] <= t else 0.0
                        target, limit = round(px + DEPTH, 4), t + HOLD
                        z1 = next((tt[r] for r in range(q + 1, n) if tt[r] > t + 3 and b[r] >= target - 1e-9), 9e18)
                        z2 = next((tr[r] - 2 for r in range(bisect.bisect_right(tr, t + 6), len(tr))
                                   if (rows[r][3] == 1) == (rows[r][2] == s) and (rows[r][4] if rows[r][2] == s else 1 - rows[r][4]) > target + 5e-4), 9e18)
                        z, res = min(z1, z2), None
                        if z <= min(limit, closed):
                            res = (target - px, "ask", (z - t) / 3600)
                        elif closed <= limit or tt[-1] < limit and closed <= tt[-1] + DAY:
                            res = (pay[s] - px, "payout", (closed - t) / 3600) if pay else None
                        elif tt[-1] >= limit - 3600:
                            w = b[min(bisect.bisect_right(tt, limit) - 1, n - 1)]
                            res = (w - P.fee(rate, w) - px, "late", 72.0)
                        out.append(dict(ev=e[0], cid=m[0], fam=fam, s=s, t=t, px=px, best=float(b[q - 1]), sh=shares, proven=o is not None, res=res, hold=pay[s] - px if pay else None,
                                        ok=last - t >= 7 * DAY and x >= 0 and mv[x] >= 2000 and event_volume >= 20000))
                        busy, bid, dead, high_t = (t + res[2] * 3600) if res and res[1] == "ask" else limit, None, [], None
                dead = [x for x in dead if x[2] > t]
                if ref is None or abs(v - ref) >= NEAR - 1e-9:
                    ref, ref_t = v, t
                if t <= busy:
                    continue
                nxt = tt[q + 1] if q + 1 < n else t
                if bid is not None:
                    gap = v - bid
                    if not LO - .02 - 1e-9 <= v <= HI + .02 + 1e-9 or gap < DEPTH - NEAR - 1e-9:
                        dead.append((bid, since, t + LAT))
                        bid = high_t = None
                    elif gap <= DEPTH + FAR + 1e-9:
                        high_t = None
                    else:
                        if high_t is None:
                            high_t, high = t, v
                        high = min(high, v)
                if bid is not None and high_t is not None and nxt - high_t >= CALM:
                    dead.append((bid, since, high_t + CALM + LAT))
                    bid, since, high_t = cents(high - DEPTH), high_t + CALM + 2 * LAT, None
                if bid is None and LO - 1e-9 <= v <= HI + 1e-9 and nxt - ref_t >= SETTLE and cents(v - DEPTH) >= .01 - 1e-9:
                    bid, since, high_t = cents(v - DEPTH), max(ref_t + SETTLE, t) + LAT, None
                if bid is not None and nxt > t:
                    stood += (nxt - t) / DAY
    return out, stood


if __name__ == "__main__":
    d, orders, tapes = sys.argv[1], sys.argv[2], sys.argv[3:]
    J, t0 = jobs(d, tapes), time.time()
    with Pool(4, initializer=init, initargs=(d, orders)) as p:
        X = list(p.imap_unordered(one, J, chunksize=8))
    R, stood = [r for x in X for r in x[0]], sum(x[1] for x in X)
    with open(os.path.join(d, f"bets_{LAT:g}_{DEPTH:g}.pkl"), "wb") as f:
        pickle.dump((R, stood), f)
    print(f"{len(J)} events, {sum(len(x[2]) for x in J)} markets, a bid stood for {stood:.0f} days in all; actions take {LAT} s, depth {DEPTH}; {time.time() - t0:.0f} s")
    for name, L in (("proven", [r for r in R if r["ok"] and r["proven"]]), ("proven or possible", [r for r in R if r["ok"]])):
        L = [r for r in L if r["res"] is not None]
        v, h = np.array([r["res"][0] for r in L]), np.array([r["hold"] for r in L if r["hold"] is not None])
        print(f"  {name}: {len(L)} purchases, {100 * v.mean():+.1f} c (t {t_by(v, [r['ev'] for r in L]):.1f} by event, {t_by(v, [r['t'] // DAY for r in L]):.1f} by day), lost {np.mean(v < 0):.0%}, sold at our ask "
              f"{np.mean([r['res'][1] == 'ask' for r in L]):.0%}, half of these within {np.median([r['res'][2] for r in L if r['res'][1] == 'ask']):.1f} h; held to the payout {100 * h.mean():+.1f} c, lost {np.mean(h < 0):.0%}")
