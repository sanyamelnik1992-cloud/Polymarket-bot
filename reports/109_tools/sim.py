"""Rule replay on the public buys (rows.json from above_rule.py): first qualifying buy per strike-day, or several with a gap."""
import json, collections, sys
rows = json.load(open("rows.json"))
rows.sort(key=lambda r: r["t"])
NDAYS = len({r["day"].split("-on-")[1] for r in rows})


def fee(p):
    return 0.01 * p * (1 - p)


def sim(H, Z, lo, hi, N=100, k=1, gap=60, coins=("bitcoin", "ethereum")):
    used = collections.defaultdict(list)
    ent = []
    avail = 0.0
    for r in rows:
        if r["coin"] not in coins or r["tau"] > H or r["z"] < Z or not (lo <= r["p"] < hi):
            continue
        avail += r["sz"]
        key = (r["day"], r["K"])
        u = used[key]
        if len(u) >= k or (u and r["t"] - u[-1] < gap):
            continue
        u.append(r["t"])
        q = min(N, r["sz"])
        ent.append((r, q))
    n = len(ent)
    lost = sum(1 for r, q in ent if not r["won"])
    sh = sum(q for r, q in ent)
    pnl = sum(q * ((1.0 if r["won"] else 0.0) - r["p"] - fee(r["p"])) for r, q in ent)
    days = len({r["day"].split("-on-")[1] for r, q in ent})
    return n, lost, sh, pnl, days, avail


print(f"{NDAYS} dates (BTC + ETH); one entry per strike-day = first buy meeting the rule (we would have been first), up to 100 shares")
print(f"{'time left':>9s} {'z>=':>4s} {'price':>11s} | {'entries':>7s} {'lost':>4s} {'per day':>7s} {'shares':>7s} {'c/share':>7s} {'$ total':>8s} {'$/day':>6s} | {'all such buys, sh/day':>21s}")
for H in (900, 1800, 3600, 7200, 10800):
    for Z in (2, 3, 4, 5):
        for lo, hi in ((0.95, 0.99), (0.97, 0.99), (0.98, 0.995)):
            n, lost, sh, pnl, days, avail = sim(H, Z, lo, hi)
            if not n:
                continue
            print(f"{H/60:7.0f} m {Z:4d} {lo:.2f}-{hi:.3f} | {n:7d} {lost:4d} {n/NDAYS:7.2f} {sh:7.0f} {100*pnl/sh:+7.2f} {pnl:+8.2f} {pnl/NDAYS:+6.2f} | {avail/NDAYS:21.0f}")
    print()
print("several entries per strike-day (gap 60 s, up to 5), 100 shares each:")
for H in (1800, 3600, 7200):
    for Z in (3, 4):
        for lo, hi in ((0.95, 0.99), (0.97, 0.99)):
            n, lost, sh, pnl, days, avail = sim(H, Z, lo, hi, k=5, gap=60)
            print(f"{H/60:7.0f} m {Z:4d} {lo:.2f}-{hi:.3f} | {n:7d} {lost:4d} {n/NDAYS:7.2f} {sh:7.0f} {100*pnl/sh:+7.2f} {pnl:+8.2f} {pnl/NDAYS:+6.2f}")
