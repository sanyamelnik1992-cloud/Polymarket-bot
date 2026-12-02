"""reports/105 section 8: paired comparison of a paper maker with a base maker on the SAME windows, from settles.csv (the hourly server
report's file; `git show origin/server-reports:settles.csv`).

  python ab_speed.py SETTLES.csv [UNIT=pmbot-maker-v2f] [BASE=pmbot-maker-v2] [FROM="YYYY-MM-DD HH:MM"]

A window with no fill has no settle row, which means pnl 0 and 0 shares, so the pairs are taken over the UNION of the two units' windows
since FROM (default: the unit's first settle). Prints for both: windows, shares, pnl, c a share (by outcome), then the paired per-window
difference (UNIT - BASE): mean, standard error, t, the number of windows it won / lost, and the same by UTC day. Read it in c a share
and in t, not in dollars alone: a faster paper broker re-bids sooner after a cancel (cancel + place = 80 ms against 340 ms), so it also
sits in the book longer and fills more."""
import csv
import math
import sys
from collections import defaultdict


def main():
    path = sys.argv[1]
    unit = sys.argv[2] if len(sys.argv) > 2 else "pmbot-maker-v2f"
    base = sys.argv[3] if len(sys.argv) > 3 else "pmbot-maker-v2"
    rows = [r for r in csv.DictReader(open(path)) if r["unit"] in (unit, base)]
    first = min((r["time_utc"] for r in rows if r["unit"] == unit), default=None)
    if first is None:
        print(f"{unit} has no settled window yet")
        return
    since = sys.argv[4] if len(sys.argv) > 4 else first
    by = {unit: {}, base: {}}
    for r in rows:
        if r["time_utc"] >= since:
            by[r["unit"]][r["key"]] = r
    keys = sorted(set(by[unit]) | set(by[base]), key=lambda k: (by[unit].get(k) or by[base][k])["time_utc"])
    pnl = lambda u, k: float(by[u][k]["pnl"]) if k in by[u] else 0.0                                  # noqa: E731
    shs = lambda u, k: float(by[u][k]["up"]) + float(by[u][k]["down"]) if k in by[u] else 0.0         # noqa: E731
    print(f"windows since {since}: {len(keys)} (either unit filled); {unit} {len(by[unit])}, {base} {len(by[base])}, both {len(set(by[unit]) & set(by[base]))}")
    for u in (base, unit):
        p, s = sum(pnl(u, k) for k in keys), sum(shs(u, k) for k in keys)
        w = sum(1 for k in keys if pnl(u, k) > 0)
        l_ = sum(1 for k in keys if pnl(u, k) < 0)
        print(f"  {u:20s} pnl {p:+8.2f} $  shares {s:7.0f}  {100 * p / s if s else 0:+6.2f} c a share  windows +{w} / -{l_}")
    d = [pnl(unit, k) - pnl(base, k) for k in keys]
    n = len(d)
    if n > 2:
        m = sum(d) / n
        sd = math.sqrt(sum((x - m) ** 2 for x in d) / (n - 1))
        se = sd / math.sqrt(n)
        print(f"  paired difference per window ({unit} - {base}): mean {m:+.3f} $, se {se:.3f}, t {m / se if se else 0:+.2f}; "
              f"{unit} better in {sum(x > 0.005 for x in d)}, worse in {sum(x < -0.005 for x in d)} windows; total {sum(d):+.2f} $")
    day = defaultdict(float)
    cnt = defaultdict(int)
    for k, x in zip(keys, d):
        t = (by[unit].get(k) or by[base][k])["time_utc"][:10]
        day[t] += x
        cnt[t] += 1
    for t in sorted(day):
        print(f"  {t}  {cnt[t]:4d} windows  difference {day[t]:+8.2f} $")


main()
