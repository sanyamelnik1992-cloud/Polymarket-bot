"""reports/167: the live windows of a steps bot at an EQUAL stake (cents a share), by model tier and by period.   python tiers_real.py SETTLES.csv UNIT

The tier is read from the order itself: the live FAK is a dollar budget = planned shares x the tier's price cap (caps .98 .95 .93 .91), so cost without the
fee / planned shares = the cap. A partial fill hides it ("unknown"). SETTLES = the union of the server-reports versions of settles.csv (from 16 Nov: the
bottom tier is p 0.93-0.95 since then, reports/75)."""
import csv
import math
import sys

CAPS, SIZES = (.98, .95, .93, .91), (40, 20, 15, 10, 5, 2, 1)
NAMES = ((.91, "p .93-.95 (<= .91)"), (.93, "p .95-.97 (<= .93)"), (.95, "p .97-.99 (<= .95)"), (.98, "p >= .99  (<= .98)"), (0, "unknown (partial)"))
PERIODS = (("16 - 26 Nov", "2026-11-16 09", "2026-11-26 13:18"), ("26 Nov - 8 Dec", "2026-11-26 13:18", "2026-12-08 12"),
           ("8 - 17 Dec", "2026-12-08 12", "2026-12-17 12"), ("from 17 Dec", "2026-12-17 12", "2027"), ("all", "2026-11-16 09", "2027"))


def fee(p):
    return .07 * p * (1 - p)


def price(n, cost):
    lo, hi = 0., 1.
    for _ in range(60):
        m = (lo + hi) / 2
        lo, hi = (lo, m) if n * (m + fee(m)) > cost else (m, hi)
    return lo


def line(name, y):
    if not y:
        return f"{name:20s}    0"
    m = sum(v["pl"] for v in y) / len(y)
    sd = math.sqrt(sum((v["pl"] - m) ** 2 for v in y) / max(1, len(y) - 1))
    return (f"{name:20s} {len(y):4d} / {sum(not v['won'] for v in y):2d} lost, paid {sum(v['px'] for v in y) / len(y):.3f}, {100 * m:+6.2f} c a share"
            f" (t {m / sd * len(y) ** .5 if sd else 0:+.1f})")


last = {r["key"]: r for r in csv.DictReader(open(sys.argv[1])) if r["unit"] == sys.argv[2]}
rows = []
for key, r in last.items():
    up, dn, cost = float(r["up"]), float(r["down"]), float(r["cost"])
    n = up + dn
    if n <= 0:
        continue
    px = price(n, cost)
    cap = next((c for s in SIZES for c in CAPS if abs(n * px / s - c) < .0026), 0)
    won = r["winner"] == ("Up" if up > dn else "Down")
    rows.append(dict(t=r["time_utc"], key=key, px=px, cap=cap, won=won, pl=won - px - fee(px)))
for name, a, b in PERIODS:
    q = [v for v in rows if a <= v["t"] < b]
    print("\n" + name)
    for cap, label in NAMES:
        print("  " + line(label, [v for v in q if v["cap"] == cap]))
    print("  " + line("all", q))
