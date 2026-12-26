"""10 000 places, the old and the new way to give them out, on the hours when 1 000 and more traded markets are in play. Untraded markets of the same games take places too: today 5 362 markets are listed at 15:30 UTC. python places_order.py"""
import pickle, numpy as np
Z = pickle.load(open("places_hist.pkl", "rb")); SIDES = 1.05
for m in ("at once", "same second"):
    A = [z for z in Z if z[0] == m and z[5] >= 1000]; g = sum(z[3] for z in A)
    print(f"\n{m}: {len(A)} purchases, {g:+.0f}")
    for listed in (3500, 5400):
        for places in (5000, 6500, 10000):
            ways = {}
            # by rungs (the code of today): the 3 c and 2 c bids of the busiest markets first, the 6 c ones behind them
            two = min(listed, places / 2 / SIDES); one = max(0, (places - 2 * SIDES * listed) / SIDES)
            ways["by rungs, the first one last"] = sum(y for z in A for p, c, y in z[7] if z[6] < (one if p > .05 else two))
            k = places / 3 / SIDES
            ways["by markets, all three"] = sum(y for z in A for p, c, y in z[7] if z[6] < k)
            six = min(listed, places / SIDES); rest = max(0, (places - SIDES * listed) / 2 / SIDES)
            ways["6 c everywhere, then 3 c + 2 c"] = sum(y for z in A for p, c, y in z[7] if z[6] < (six if p > .05 else rest))
            print(f"  {listed} markets listed, {places:5d} places: " + " | ".join(f"{n} {v / g:4.0%}" for n, v in ways.items()))
