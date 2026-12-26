#!/usr/bin/env python3
"""The purchases of replay.py by class: how many a day (x 0.72), what a share earns, how many lose.      python see.py DIR [DEPTH=0.20] [BACK=0]"""
import os
import pickle
import sys

import numpy as np

from common import DAY, t_by

FOUND = 0.72                 # the share of these purchases that the winter's books confirm (books.py)
D0 = 14                      # the ranking needs two weeks behind it


def days_left(r):
    return (r["T"] - r["t"]) / DAY


def live(r, end_days=7):
    """The universe of the live bot; volumes in shares, as the exchange counts them."""
    return days_left(r) >= end_days and r["mvol"] >= 2000 and r["evol"] >= 20000


def line(name, R, days):
    if len(R) < 8:
        print(f"  {name:44s} {len(R):5d}")
        return
    v, px, sh = (np.array(x) for x in ([r["res"][0] for r in R], [r["px"] for r in R], [r["sh"] for r in R]))
    print(f"  {name:44s} {len(R):5d} = {FOUND * len(R) / days:5.2f} a day {100 * v.mean():+6.1f} c (t {t_by(v, [r['ev'] for r in R]):4.1f} by event, {t_by(v, [r['t'] // DAY for r in R]):4.1f} by day) = "
          f"{100 * v.sum() / px.sum():+4.0f} % of the money, lost {np.mean(v < 0):3.0%}, sold at our ask {np.mean([r['res'][1] == 'ask' for r in R]):3.0%}, median {np.median(sh):4.0f} shares under our price")


def cut(title, R, days, key, edges):
    print(title)
    for a, b in zip(edges, edges[1:]):
        line(f"{a:g} - {b:g}" if b < 1e8 else f"{a:g} and more", [r for r in R if a <= key(r) < b], days)


if __name__ == "__main__":
    k = (float(sys.argv[2]) if len(sys.argv) > 2 else .20, float(sys.argv[3]) if len(sys.argv) > 3 else 0.0)
    with open(os.path.join(sys.argv[1], "bets.pkl"), "rb") as f:
        B = pickle.load(f)
    P = np.load(os.path.join(sys.argv[1], "panel.npz"))["A"]
    N, first = int(P[:, 0].max()) + 1, min(r["t"] for r in B[k])
    start = first - first % DAY
    R = [r for r in B[k] if r["res"] is not None and not r["near"]]
    L, days = [r for r in R if live(r)], float(N)
    big = [r for r in R if r["mvol"] >= 2000 and r["evol"] >= 20000]
    print(f"depth {k[0]}, asked {k[1]} under the old best bid; {N} days; sides a day in the live universe: {((P[:, 11] >= 7) & (P[:, 12] >= 2000) & (P[:, 13] >= 20000) & (P[:, 0] >= D0)).sum() / (N - D0):.0f}")
    line("the live rule: 7 days and more to the end", L, days)
    line("   first half", [r for r in L if r["t"] < start + N / 2 * DAY], days / 2)
    line("   second half", [r for r in L if r["t"] >= start + N / 2 * DAY], days / 2)
    for f in ("quiet", "finance"):
        line("   " + f, [r for r in L if r["fam"] == f], days)
    cut("volumes of the live rule, by days to the end", big, days, days_left, (-1e4, 0, .25, .5, 1, 2, 4, 7, 14, 30, 90, 1e9))
    cut("live universe: best bid before the fall", L, days, lambda r: r["best"], (.10, .25, .35, .45, .55, .65, .75, .85, .91))
    cut("hour, UTC", L, days, lambda r: r["t"] % DAY / 3600, (0, 4, 8, 12, 16, 20, 24))
    cut("how deep the order went", L, days, lambda r: r["best"] - r["low"], (.20, .25, .35, .50, 1.01))
    cut("age of the market, days", L, days, lambda r: r["age"], (0, 1, 3, 7, 14, 30, 90, 1e9))
    cut("7 days and more, event 20 000 and more: volume of the market", [r for r in R if days_left(r) >= 7 and r["evol"] >= 20000], days, lambda r: r["mvol"], (0, 200, 2000, 20000, 200000, 1e9))
    line("7 days and more, event under 20 000", [r for r in R if days_left(r) >= 7 and r["evol"] < 20000], days)
    by = {}
    for r in L:
        by.setdefault(r["ev"], []).append(r["t"])
    crowd = [sum(abs(t - r["t"]) <= 600 for t in by[r["ev"]]) > 1 for r in L]
    line("alone in its event within 10 minutes", [r for r, c in zip(L, crowd) if not c], days)
    line("together with others of the event (news)", [r for r, c in zip(L, crowd) if c], days)
    line("the same, held to the payout", [dict(r, res=(r["hold"], "payout", 0)) for r in L if r["hold"] is not None], days)
