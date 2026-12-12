"""Real-money windows whose average fill price is far below the lowest ask the rule accepts: the live FAK BUY is a dollar
budget (shares x limit), so when the book moved before the order matched it bought more shares than planned. For each:
what was won or lost, and what an order capped at the planned share count (same fill price) would have made.

    python cheap_fills.py SETTLES.csv [GAP]      (GAP: how far below the rule's lowest ask, default 0.05)

SETTLES.csv: the server's settles.csv keeps ~14 days; the union of its versions in the server-reports history gives all
live windows (see README.md)."""
import csv, sys
FEE = 0.07
# unit -> (lowest ask the rule accepts at decision time, name)
FLOOR = {"pmbot-lock-15-live": (0.90, "Ступени 15м"), "pmbot-lock-99-live": (0.96, "Снайпер 5м"),
         "pmbot-lock-15-early-live": (0.98, "Ранний 15м"), "pmbot-lock-live": (0.88, "Ступени 5м (старый)")}
GAP = float(sys.argv[2]) if len(sys.argv) > 2 else 0.05
rows = [r for r in csv.DictReader(open(sys.argv[1])) if r["mode"] == "live" and r["unit"] in FLOOR]
tot = {}
out = []
for r in rows:
    up, dn, cost, pay = float(r["up"]), float(r["down"]), float(r["cost"]), float(r["payoff"])
    sh = up + dn
    if sh <= 0 or (up > 0 and dn > 0):
        continue
    # cost = sh * q * (1 + FEE * (1 - q))  ->  solve for q
    lo, hi = 0.0, 1.0
    for _ in range(60):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if sh * m * (1 + FEE * (1 - m)) < cost else (lo, m)
    q = (lo + hi) / 2
    floor, name = FLOOR[r["unit"]]
    t = tot.setdefault(name, [0, 0.0, 0, 0, 0.0, 0.0])
    t[0] += 1
    t[1] += float(r["pnl"])
    if q < floor - GAP:
        won = pay > 0
        planned = round(sh * q / max(floor, 0.9))   # budget = planned x limit, limit ~ the rule's lowest ask: approximate
        capped = planned * ((1.0 if won else 0.0) - q * (1 + FEE * (1 - q)))
        t[2] += 1
        t[3] += 0 if won else 1
        t[4] += float(r["pnl"])
        t[5] += capped
        out.append((r["time_utc"], name, r["key"], round(q, 3), round(sh, 1), planned, "won" if won else "LOST", float(r["pnl"]), round(capped, 2)))
for o in out:
    print(*o)
print()
print(f"{'стратегия':22s} окон   pnl_всего | дешёвых(<пол-{GAP}) проиграно  pnl_их   если бы плановое число акций")
for k, t in tot.items():
    print(f"{k:22s} {t[0]:4d} {t[1]:+9.2f} | {t[2]:4d} {t[3]:4d} {t[4]:+9.2f} {t[5]:+9.2f}")
