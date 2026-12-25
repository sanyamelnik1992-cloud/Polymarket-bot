#!/usr/bin/env python3
"""Dollars a day by number of bids, depths and size: the best sides by the bot's own ranking (WEIGHTS of pmbot/traps.py, at most 4 of one event), money in positions, worst day and week. Purchases x 0.72.

python plan.py DIR"""
import collections
import os
import pickle
import sys

import numpy as np

from common import DAY
from pmbot.traps import WEIGHTS
from see import D0, FOUND


class Tape:
    def __init__(self, d):
        with open(os.path.join(d, "bets.pkl"), "rb") as f:
            self.bets = pickle.load(f)
        z = np.load(os.path.join(d, "panel.npz"))
        self.A, self.id = z["A"].astype(float), {c: i for i, c in enumerate(z["cid"])}
        k10, k5, n, usd, hours, best, spread, self.end, self.mvol, self.evol = self.A[:, 4:14].T
        X = np.c_[np.ones(len(n)), np.log1p(k10), np.log1p(k5), np.log1p(n), np.log1p(usd) / 10, np.clip(spread, 0, .3) * 5, np.log1p(hours) / 3, best, 4 * (best - .5) ** 2]
        self.score, self.day = X @ np.array(WEIGHTS), self.A[:, 0]
        first = min(r["t"] for v in self.bets.values() for r in v)
        self.t0, self.days = first - first % DAY, int(self.day.max()) + 1

    def choose(self, end_days, n, cap=4):
        """The n best sides of every day -> {(day, market, side)}"""
        out, u = set(), (self.end >= end_days) & (self.mvol >= 2000) & (self.evol >= 20000)
        for d in range(D0, self.days):
            i = np.flatnonzero(u & (self.day == d))
            of, m = collections.Counter(), 0
            for j in i[np.argsort(-self.score[i], kind="stable")]:
                if of[self.A[j, 2]] < cap and m < n:
                    of[self.A[j, 2]] += 1
                    m += 1
                    out.add((d, int(self.A[j, 1]), int(self.A[j, 3])))
        return out

    def play(self, chosen, sizes, cap, a=D0, b=None):
        """sizes = {depth: shares}; at most `cap` dollars in positions, a purchase that does not fit is skipped."""
        b, falls = b or self.days, collections.defaultdict(dict)
        for d in sizes:
            for r in self.bets[d, 0.0]:
                day = int((r["t"] - self.t0) // DAY)
                if r["res"] is not None and not r["near"] and a <= day < b and (day, self.id.get(r["cid"], -1), r["s"]) in chosen:
                    falls[r["cid"], r["s"], round(r["t"])][d] = r
        P = []
        for x in falls.values():
            used, parts = 0.0, []
            for d in sorted(sizes):                            # the upper bid is filled first, the deeper one gets what is left of the order
                q = min(sizes[d], x[d]["sh"] - used) if d in x else 0
                if q >= 1:
                    used += q
                    parts.append((q, x[d], d))
            if not parts:
                continue
            r0, left, hours = parts[0][1], used, 0.0
            for t, n in r0["dem"]:                             # the asks of all depths stand at the old best bid: who bought there within 72 hours, and how much
                q = min(left, n)
                left, hours = left - q, hours + q * max(0.0, t - r0["t"]) / 3600
                if left <= 1e-9:
                    break
            sold = 1 - left / used
            gain = sum(q * (sold * d + (1 - sold) * ((r["end"] if r["end"] is not None else r["res"][0] + r["px"]) - r["px"])) for q, r, d in parts)
            P.append((r0["t"], sum(q * r["px"] for q, r, _ in parts), gain, (hours + left * 72) / used))
        P.sort()
        now, top, area, total, cost, n, lost, by, week, held = 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, collections.Counter(), collections.Counter(), []
        for t, usd, gain, h in P:
            for x in [x for x in held if x[0] <= t]:
                held.remove(x)
                now -= x[1]
            if now + usd > cap:
                continue
            held.append((t + h * 3600, usd))
            now += usd
            top, area, total, cost, n, lost = max(top, now), area + usd * h, total + gain, cost + usd, n + 1, lost + (gain < 0)
            by[int((t - self.t0) // DAY)] += gain
            week[int((t - self.t0) // (7 * DAY))] += gain
        f = FOUND / (b - a)
        return (f"{f * n:4.1f} a day, ${f * total:5.1f} a day = {100 * total / cost:+3.0f} % of the money, lost {lost / n:3.0%}; in positions ${FOUND * area / ((b - a) * 24):4.0f} on average, "
                f"${top:4.0f} at most; worst day ${min(by.values()):5.0f}, worst week ${min(week.values()):5.0f}")


if __name__ == "__main__":
    T = Tape(sys.argv[1])
    half = (D0 + T.days) // 2
    print(f"{T.days} days, judged from day {D0} on")
    for title, rows in (("the limits of the live test ($40 in positions)", ((7, 1000, {.20: 5}, 40), (1, 1000, {.20: 5}, 40), (1, 500, {.20: 10}, 40), (1, 500, {.20: 5, .30: 5}, 40), (1, 250, {.15: 5, .20: 5, .30: 5, .40: 5}, 40))),
                        ("larger, still at most 1 000 bids", ((1, 500, {.20: 10, .30: 10}, 80), (1, 500, {.20: 20, .30: 20}, 160), (1, 500, {.20: 50, .30: 50}, 400), (1, 500, {.20: 100, .30: 100}, 1000),
                                                              (1, 250, {.15: 100, .20: 100, .30: 100, .40: 100}, 1000)))):
        print(title)
        for end_days, n, sizes, cap in rows:
            C = T.choose(end_days, n)
            print(f"  {n} sides, {end_days} day(s) and more to the end, {' + '.join(f'{q} at {100 * d:.0f} c' for d, q in sizes.items())}\n      {T.play(C, sizes, cap)}")
            if cap == 40:
                print(f"      halves: {T.play(C, sizes, cap, D0, half)}\n              {T.play(C, sizes, cap, half)}")
