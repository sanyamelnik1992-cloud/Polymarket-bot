#!/usr/bin/env python3
"""The rule of pmbot/dips.py on real books of October 2025 - March 2026 (reports/171 section 11): EVERY cheap offer, taken by somebody or not, which the tapes of closed markets cannot show.

python real_books.py BOOKS TAPES [TAPES ...]
   BOOKS = folder of reports/180_tools/books_get.py (best bid and ask of every change; Hugging Face vpcapitano/polymarket-genesis-liquidity, CC-BY-4.0)
   TAPES = folders of tapes.py (every taker trade of the closed markets)

Group "first": the best ask of a side falls to 10 cents or more under its old value in a quiet market; a look every 10 s (random phase), bought 1.3 s after the look if the offer still stands.
Group "quiet": somebody bought that cheaply; from the 60th second on, every 45 s for an hour, bought when the book still (or again) offers it.
Five ways out of every purchase, after the fee:
  taker    into the bids: from the old value - 5 c on, after 24 h any bid at a spread <= 10 c, after 72 h any bid (what a live follower would do)
  ask      our ask rests at the old value - 3 c, after 24 / 72 h into the bids as above (the exam of the paper bot)
  follow   the same ask; after 24 h it stands one cent under the best ask, never under the middle; after 7 days any bid
  askhold  the same ask until the payout
  hold     the payout"""
import bisect
import collections
import gzip
import json
import math
import os
import pickle
import sys
import time
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "180_tools"))
import books as K                                              # noqa: E402   (it puts this folder first again: `replay` below is the one next to this file)
from common import t_by                                        # noqa: E402
from replay import C, DAY, FAMILY, P, RATE, at                 # noqa: E402

LOOK, INF = 10.0, 9e18
WAYS = ("taker", "ask", "follow", "askhold", "hold")


class Side:
    """One side of one market: its book (in its own prices), the trades that could take a resting ask of ours, the end and the payout."""

    def __init__(self, s, tt, b0, a0, rows, closed, pay, rate):
        self.s, self.t, self.n, self.closed, self.pay, self.rate = s, tt, len(tt), closed, pay, rate
        self.bid, self.ask = (np.round(b0, 4), np.round(a0, 4)) if s == 0 else (np.round(1 - a0, 4), np.round(1 - b0, 4))
        self.buys = [(r[0] - 2.5, r[4] if r[2] == s else 1 - r[4]) for r in rows if (r[3] == 1) == (r[2] == s)]      # the chain's time is 2 - 3 s late

    def row(self, t):
        return bisect.bisect_right(self.t, t) - 1

    def paid(self, price):
        return price + P.fee(self.rate, price)

    def sale(self, t):
        b = self.bid[self.row(t)]
        return b - P.fee(self.rate, b)

    def ways(self, w, te, paid):
        """{way: (cents a share / 100, how it ended, hours)}; a way is missing when neither the book nor the payout tells its end"""
        t, bid, ask, last = self.t, self.bid, self.ask, min(self.closed, self.t[-1])
        g0 = bisect.bisect_right(t, te)
        hold = None if self.pay is None else (self.pay[self.s] - paid, "payout", (self.closed - te) / 3600)

        def bid_at(p, since):
            return next((t[g] for g in range(max(g0, bisect.bisect_left(t, since)), self.n) if bid[g] >= p - 1e-9), INF)

        def buyer_over(p, since):
            return next((x for x, q in self.buys if x >= since and q > p + 5e-4), INF)

        def done(z, v, how):
            return v - paid, how, (z - te) / 3600
        late = None
        for z in np.arange(te + DAY, te + 3 * DAY + 301, 300):
            if z > last:
                break
            g = self.row(z)
            if ask[g] - bid[g] <= C.spread + 1e-9 or z >= te + 3 * DAY:
                late = done(z, self.sale(z), "late")
                break
        limit = te + late[2] * 3600 if late else last
        out = {"hold": hold}
        z = bid_at(w - C.take, te + 1)
        z = te + 300 * math.ceil((z - te) / 300) if z < INF else INF
        out["taker"] = done(z, self.sale(z), "target") if z < limit and bid[self.row(z)] >= w - C.take - 1e-9 else late or hold
        p = min(round(w - C.back, 2), C.top)
        z = min(bid_at(p, te + 3), buyer_over(p, te + 3))
        out["ask"] = done(z, p, "ask") if z < limit else late or hold
        out["askhold"] = done(z, p, "ask") if z < self.closed else hold
        r = done(z, p, "ask") if z < min(te + DAY, self.closed) else None
        if r is None and te + DAY < last:
            y, stop = te + DAY, min(te + 7 * DAY, last)
            while r is None and y < stop:                      # every 10 minutes
                g, until = self.row(y), min(y + 600, stop)
                q = min(p, max(round(ask[g] - .01, 2), math.ceil((ask[g] + bid[g]) / 2 * 100 - 1e-6) / 100))
                hit = min(next((t[x] for x in range(g + 1, bisect.bisect_right(t, until)) if bid[x] >= q - 1e-9), INF), next((x for x, u in self.buys if y + 1 <= x < until and u > q + 5e-4), INF))
                if hit < INF:
                    r = done(hit, q, "follow")
                y = until
            if r is None and stop == te + 7 * DAY:
                r = done(stop, self.sale(stop), "late")
        out["follow"] = r or hold
        return {k: v for k, v in out.items() if v is not None}


def first(side, tp, end, rng):
    """The purchases of the group "first" on one side."""
    t, bid, ask, out, free = side.t, side.bid, side.ask, [], side.t[0] + 1800
    for q in np.flatnonzero((ask[1:] < ask[:-1] - .0099) & (t[1:] >= t[0] + 1800) & (ask[1:] >= C.lo - 1e-9) & (ask[1:] < .95 - 1e-9)) + 1:
        t0 = t[q]
        if t0 < free or t0 > end - DAY:
            continue
        v = tp.value(t0)
        w = None if v is None else v if side.s == 0 else 1 - v
        if w is None or w - ask[q] < C.small - 1e-9 or tp.burst(t0) >= C.quiet:
            continue
        u = q                                                  # the beginning of the offer: a fall may come in steps within two minutes
        while u > 0 and w - ask[u - 1] >= C.small - 1e-9 and t0 - t[u - 1] <= 120:
            u -= 1
        if u == 0 or w - ask[u - 1] >= C.small - 1e-9:
            continue                                           # it stood that cheap for longer: no dip
        half_hour = slice(max(0, bisect.bisect_left(t, t[u] - 1800) - 1), u)
        look = t0 + rng.uniform(0, LOOK)
        te = look + 1.3
        a, x = ask[side.row(te)], ask[side.row(look)]
        deep = w - a >= C.drop - 1e-9
        if min(w - a, w - x) < C.small - 1e-9 or a < C.lo - 1e-9 or ask[half_hour].min() - a < .5 * (C.drop if deep else C.small) - 1e-9:
            continue
        ap, ways = tp.apart(t0), side.ways(w, te, side.paid(a))
        out.append(dict(group="first", t=t0, w=w, a=a, bid=bid[side.row(te)], deep=deep, agree=ap is not None and ap <= C.apart + 1e-9, before=bool(bid[half_hour].max() >= a - 1e-9), ways=ways))
        free = te + (ways["taker"][2] * 3600 if "taker" in ways else DAY) + 3600
    return out


def quiet(sides, tp, end):
    """The purchases of the group "quiet" in one market."""
    t, out, free = sides[0].t, [], [0.0, 0.0]
    for q in range(bisect.bisect_left(tp.t, t[0]), bisect.bisect_right(tp.t, t[-1])):
        x, t0 = tp.dip(q, C, C.small), tp.t[q]
        if x is None or t0 < free[x[0]] or t0 > end - DAY or tp.burst(t0) >= C.quiet:
            continue
        s, w, p = x
        side, deep, ap = sides[s], w - p >= C.drop - 1e-9, tp.apart(t0)
        free[s] = t0 + DAY
        te = next((z for z in np.arange(t0 + 60, min(t0 + 3600, t[-1]), 45) if C.lo - 1e-9 <= side.ask[side.row(z)] <= w - (C.drop if deep else C.small) + 1e-9), None)
        r = dict(group="quiet", t=t0, w=w, deep=deep, agree=ap is not None and ap <= C.apart + 1e-9, before=True, ways=None)
        if te is not None:
            a = side.ask[side.row(te)]
            r.update(a=a, bid=side.bid[side.row(te)], ways=side.ways(w, te, side.paid(a)))
            free[s] = max(free[s], te + (r["ways"]["taker"][2] * 3600 if "taker" in r["ways"] else 0))
        out.append(r)
    return out


def one(job):
    file, e, mk = job
    out, by, fam = [], collections.defaultdict(list), P.fam(e[1])
    if fam in ("price", "esports") or e[3] > C.event_volume or len(e) > 5 and set(e[5]) & P.PRICE_TAGS:
        return out
    with gzip.open(file) as f:
        for r in json.load(f):                                 # [time, market, outcome, bought?, price, shares, ...]
            by[int(r[1])].append(r)
    rng = np.random.default_rng(int(e[0]))
    for k, i, j in mk:
        m, rows = e[4][k], sorted(by.get(k, []), key=lambda r: r[0])
        if not (m[1] or e[2]) or len(rows) < 2:
            continue
        end = at(m[1] or e[2])
        closed = at(m[2]) if m[2] else end
        pay = [float(x) for x in m[3]] if sorted(map(str, m[3])) == ["0", "1"] else None
        rate = RATE.get(m[4], .05) if m[4] else FAMILY.get(fam, .031)
        tp = P.Tape()
        tp.t, tp.n = [float(r[0]) for r in rows], [r[5] for r in rows]
        tp.p, tp.a = [r[4] if r[2] == 0 else 1 - r[4] for r in rows], [(r[3] == 1) == (r[2] == 0) for r in rows]
        tt, b0, a0 = np.asarray(K.BOOK[0][i:j]) / 1000.0, np.asarray(K.BOOK[2][i:j], float), np.asarray(K.BOOK[3][i:j], float)
        sides = [Side(s, tt, b0, a0, rows, closed, pay, rate) for s in (0, 1)]
        out += [{**r, "ev": e[0], "fam": fam} for r in first(sides[0], tp, end, rng) + first(sides[1], tp, end, rng) + quiet(sides, tp, end)]
    return out


def main():
    d, tapes = sys.argv[1], sys.argv[2:]
    K.SKIP.clear()                                             # the families of this bot, not of the traps
    J, t0 = K.jobs(d, tapes), time.time()
    with Pool(4, initializer=K.init, initargs=(d, "")) as p:
        R = [r for x in p.imap_unordered(one, J, chunksize=8) for r in x]
    with open(os.path.join(d, "dips.pkl"), "wb") as f:
        pickle.dump(R, f)
    print(f"{len(J)} events, {sum(len(x[2]) for x in J)} markets with books; {time.time() - t0:.0f} s\ncents a share (t by event, share in the plus)" + "".join(f"{w:>24s}" for w in WAYS))
    for group in ("first", "quiet"):
        for deep in (True, False):
            D = [r for r in R if r["group"] == group and r["deep"] == deep]
            if group == "quiet":
                print(f"quiet, {'20 c and more' if deep else '10 - 20 c'}: {len(D)} signals, still or again offered {np.mean([r['ways'] is not None for r in D]):.0%}")
            for name, f in (("all", lambda r: True), ("old trades agree" + (", a bid before" if group == "first" else ""), lambda r: r["agree"] and r["before"]),
                            ("  and spread <= 5 c", lambda r: r["agree"] and r["before"] and r["a"] - r["bid"] <= .05 + 1e-9), ("old trades differ", lambda r: not r["agree"])):
                X = [r for r in D if r["ways"] and len(r["ways"]) == len(WAYS) and f(r)]
                if len(X) > 8:
                    cells = [[r["ways"][w][0] for r in X] for w in WAYS]
                    print(f"{group:6s}{'>= 20 c' if deep else '10-20 c'} {name:32s}{len(X):5d}" + "".join(f"{100 * np.mean(v):+8.1f} ({t_by(v, [r['ev'] for r in X]):4.1f}, {np.mean(np.array(v) > 0):3.0%})" + " " * 4 for v in cells)
                          + "days " + " / ".join(f"{np.mean([r['ways'][w][2] for r in X]) / 24:.1f}" for w in WAYS))


if __name__ == "__main__":
    main()
