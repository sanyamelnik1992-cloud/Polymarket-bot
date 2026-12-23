"""reports/153: closed windows of every bot from its own journals (data/journal-<unit>/<run>/events.jsonl).

Run from the repo root on the server: python3 -I reports/153_tools/settle_stats.py range above lock-15-live ...
Prints per unit: settled windows, lost windows, money in, P&L, shares, cents a share, the result by UTC settlement day,
the worst windows and the entry prices. Reads journals only: no network, no orders, no state file is touched.
"""
import collections
import datetime
import glob
import json
import sys


def stats(unit):
    settles, prices = {}, collections.Counter()
    for f in sorted(glob.glob(f"data/journal-{unit}/*/events.jsonl")):
        with open(f) as fh:
            for line in fh:
                if '"settle"' not in line and '"lock_entry"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") == "settle":
                    settles[e["key"]] = e            # the last settle of a window wins (a restart can repeat it)
                elif e.get("type") == "lock_entry":
                    prices[round(e.get("price") or e.get("ask") or 0, 3)] += 1
    by_day = collections.defaultdict(lambda: [0, 0, 0.0, 0.0])
    tot = [0, 0, 0.0, 0.0, 0.0]
    worst = []
    for k, s in settles.items():
        day = s.get("settlement_day") or datetime.datetime.utcfromtimestamp(s["t"]).strftime("%Y-%m-%d")
        pnl = s.get("pnl", 0.0)
        shares = (s.get("up") or 0) + (s.get("down") or 0)
        for acc in (by_day[day], tot):
            acc[0] += 1
            acc[1] += pnl < 0
            acc[2] += s.get("cost", 0.0)
            acc[3] += pnl
        tot[4] += shares
        worst.append((pnl, k))
    print(f"== {unit}: windows {tot[0]} lost {tot[1]} cost ${tot[2]:.2f} pnl ${tot[3]:+.2f} shares {tot[4]:.0f} "
          f"c/share {100 * tot[3] / max(tot[4], 1):+.2f}")
    for d in sorted(by_day):
        n, lost, cost, pnl = by_day[d]
        print(f"   {d}: n {n:3d} lost {lost} cost {cost:8.2f} pnl {pnl:+8.2f}")
    print("   worst:", [(round(p, 2), k) for p, k in sorted(worst)[:5]])
    print("   entry prices (top):", sorted(prices.items())[-12:])


if __name__ == "__main__":
    for u in sys.argv[1:]:
        stats(u)
