#!/usr/bin/env python3
"""What should the live traps have bought? Every order since FROM that went 20 cents and more through one side of a market the bot may stand in, the price our bid would have had, and what happened to the
ask since then. To be read next to runs/pmbot-traps-live*.txt of the server report: a line here without a purchase there = our bid was not among the chosen ones, was on the move, or did not get filled.

python today.py 2026-12-25T12:17 [END_DAYS=7]        (UTC; public times are 2 - 3 s late)"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from common import DAY, get, trades, ts
from pmbot import traps as T

if __name__ == "__main__":
    start, now, end_days = ts(sys.argv[1][:16] + ":00Z"), time.time(), float(sys.argv[2]) if len(sys.argv) > 2 else 7.0
    M = {m["cid"].lower(): m for m in T.fetch_universe(get, now, end_days, 2000.0, 20000.0, pause=0.0)}
    ids, rows = sorted(M), []
    with ThreadPoolExecutor(12) as ex:
        for x, ok in ex.map(lambda p: trades(p, start, now + 60), [ids[i:i + 20] for i in range(0, len(ids), 20)]):
            rows += x
            if not ok:
                print("a part of the trades is missing", flush=True)
    out = []
    for cid, orders in T.orders_of(rows).items():
        busy = {}
        for t, d, first, worst, _ in orders:                                        # d < 0: somebody sold Yes; else bought it = sold No
            s = 0 if d < 0 else 1
            best, low = (first, worst) if s == 0 else (1 - first, 1 - worst)
            price = T.bid_price(best, .20)
            if price is None or not .10 - 1e-9 <= best <= .90 + 1e-9 or low > price - .01 + 1e-9 or busy.get(s, 0) > t:
                continue
            target = price + .20
            sold = next((t2 for t2, d2, a, b, _ in orders if t2 > t + 6 and (d2 > 0) == (s == 0) and max(*((a, b) if s == 0 else (1 - a, 1 - b))) > target + 5e-4), None)
            busy[s] = sold or 9e18
            m = M[cid.lower()]
            out.append((t, best, low, price, target, sold, "Yes" if s == 0 else "No", m))
    print(f"{len(M)} markets with {end_days:g} day(s) and more to the end, {len(rows)} rows since {time.strftime('%d %b %H:%M', time.gmtime(start))} UTC; falls through our price: {len(out)}")
    for t, best, low, price, target, sold, side, m in sorted(out, key=lambda x: x[0]):
        print(f"{time.strftime('%d %b %H:%M:%S', time.gmtime(t))}  {best:.2f} -> {low:.2f}: bought at {price:.2f}, "
              + (f"sold at {target:.2f} after {(sold - t) / 60:.0f} min" if sold else f"asked {target:.2f}, still open") + f"  {side}, {(m['end'] - t) / DAY:.0f} d to the end, {m['slug'][:80]}")
