"""Live 15m Ступени windows by tier, inferred from settles.csv: notional = shares x price, price from cost = n (p + 0.07 p (1-p));
the live FAK notional is planned_shares x tier cap, so notional / planned = cap picks the tier and the planned size.

    python tiers15.py SETTLES_UNION.csv [FROM_UTC]"""
import csv, sys, math
from collections import defaultdict

CAPS = {0.98: "p>=0.99 @<=0.98", 0.95: "p 0.97-0.99 @<=0.95", 0.93: "p 0.95-0.97 @<=0.93", 0.91: "p 0.93-0.95 @<=0.91"}
SIZES = (40, 20, 10, 5, 2)

def price(n, c):
    lo, hi = 0.0, 1.0
    for _ in range(60):
        m = (lo + hi) / 2
        if n * (m + 0.07 * m * (1 - m)) > c:
            hi = m
        else:
            lo = m
    return lo

rows = list(csv.DictReader(open(sys.argv[1])))
since = sys.argv[2] if len(sys.argv) > 2 else "2026-11-16 09:00:00"
last = {}
for r in rows:
    if r["unit"] == "pmbot-lock-15-live":
        last[r["key"]] = r
out = []
for k, r in last.items():
    if r["time_utc"] < since:
        continue
    up, dn = float(r["up"]), float(r["down"])
    n = up + dn
    side = "Up" if up > 0 else "Down"
    c = float(r["cost"])
    p = price(n, c)
    N = n * p
    tier, size = None, None
    for s in SIZES:
        L = N / s
        for cap in CAPS:
            if abs(L - cap) < 0.0026:
                tier, size = cap, s
        if tier:
            break
    won = r["winner"] == side
    out.append(dict(t=r["time_utc"], key=k, asset=k.split("-")[0], side=side, n=n, p=p, N=N, tier=tier, size=size, won=won,
                    pnl=float(r["pnl"]), cost=c))
out.sort(key=lambda x: x["t"])
print(f"windows since {since}: {len(out)}; tier unknown (partial fill or other size): {sum(1 for o in out if o['tier'] is None)}")
def table(rows, label):
    g = defaultdict(list)
    for o in rows:
        g[o["tier"]].append(o)
    print(f"\n{label}")
    print(f"{'tier':24s} {'n':>4s} {'lost':>4s} {'lost%':>6s} {'avg px':>7s} {'pnl $':>8s} {'c/share':>8s} {'pnl@plan $':>10s} {'be loss%':>8s}")
    for cap in list(CAPS) + [None]:
        rs = g.get(cap, [])
        if not rs:
            continue
        lost = sum(1 for o in rs if not o["won"])
        sh = sum(o["n"] for o in rs)
        pnl = sum(o["pnl"] for o in rs)
        # pnl at the planned share count at the paid price (what the rule priced, without the dollar-budget extra shares)
        pp = 0.0
        for o in rs:
            s = o["size"] or o["n"]
            per = (1 - o["p"] - 0.07 * o["p"] * (1 - o["p"])) if o["won"] else -(o["p"] + 0.07 * o["p"] * (1 - o["p"]))
            pp += min(s, o["n"]) * per
        avgp = sum(o["N"] for o in rs) / sh
        be = (avgp + 0.07 * avgp * (1 - avgp)) * 100
        name = CAPS.get(cap, "unknown")
        print(f"{name:24s} {len(rs):4d} {lost:4d} {100*lost/len(rs):6.1f} {avgp:7.3f} {pnl:8.2f} {100*pnl/sh:8.2f} {pp:10.2f} {100-be:8.1f}")
    rs = rows
    lost = sum(1 for o in rs if not o["won"]); sh = sum(o["n"] for o in rs); pnl = sum(o["pnl"] for o in rs)
    print(f"{'ALL':24s} {len(rs):4d} {lost:4d} {100*lost/max(1,len(rs)):6.1f} {'':7s} {pnl:8.2f} {100*pnl/max(sh,1):8.2f}")
table(out, "all live windows")
for a in ("btc", "eth", "sol", "xrp"):
    table([o for o in out if o["asset"] == a], f"asset {a}")
table([o for o in out if o["t"] >= "2026-12-08 12:00:00"], "since the 40-share raise (8 Dec 12:00)")
table([o for o in out if o["t"] >= "2026-11-26 13:18:00"], "since 10 shares on every tier (26 Nov 13:18)")
print("\nlosses:")
for o in out:
    if not o["won"]:
        print(f"  {o['t']} {o['key']:18s} {o['side']:4s} {o['n']:8.2f} sh @ {o['p']:.3f}  tier {CAPS.get(o['tier'],'?'):22s} plan {o['size']}  pnl {o['pnl']:+.2f}")
