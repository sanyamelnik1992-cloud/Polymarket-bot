"""Within-day loss clustering: is a window more likely to lose when the same unit already lost earlier that UTC day?
Usage: python cluster.py SETTLES_UNION.csv unit1 [unit2 ...]"""
import csv, sys, math
from collections import defaultdict

path, units = sys.argv[1], sys.argv[2:]
rows = {}
for r in csv.DictReader(open(path)):
    if r["unit"] not in units:
        continue
    rows[(r["unit"], r["key"])] = r          # last version wins
by = defaultdict(list)
for (u, k), r in rows.items():
    sh = float(r["up"] or 0) + float(r["down"] or 0)
    if sh <= 0:
        continue
    by[(u, r["time_utc"][:10])].append((r["time_utc"], float(r["pnl"]), sh, float(r["cost"])))

tot = defaultdict(lambda: [0, 0, 0.0, 0.0])        # unit -> n, lost, pnl, shares
for (u, d), ws in by.items():
    for t, p, sh, c in ws:
        a = tot[u]; a[0] += 1; a[1] += p < 0; a[2] += p; a[3] += sh
print("unit: windows / lost / pnl / c a share")
for u in units:
    n, l, p, sh = tot[u]
    if n:
        print(f"  {u:28s} {n:4d} / {l:3d} ({100*l/n:4.1f} %) / {p:+8.2f}$ / {100*p/sh:+.2f} c")

O = E = 0.0
after_n = after_p = after_sh = 0.0
days_loss = days = 0
first_loss_after = []                         # per day with a loss: windows after the first loss, their losses, pnl
for (u, d), ws in sorted(by.items()):
    ws.sort()
    days += 1
    rate = tot[u][1] / tot[u][0]
    seen_loss = False
    after = [0, 0, 0.0]
    for t, p, sh, c in ws:
        if seen_loss:
            O += p < 0; E += rate
            after_n += 1; after_p += p; after_sh += sh
            after[0] += 1; after[1] += p < 0; after[2] += p
        if p < 0 and not seen_loss:
            seen_loss = True
    if seen_loss:
        days_loss += 1
        first_loss_after.append((u, d, *after))
print(f"\nunit-days {days}, with a loss {days_loss}")
print(f"windows AFTER the day's first loss: {int(after_n)}, lost {int(O)} vs {E:.2f} expected at the unit's own rate"
      f" (Poisson P(>= {int(O)}) = {sum(math.exp(-E)*E**k/math.factorial(k) for k in range(int(O), 60)):.3f})")
if after_sh:
    print(f"  their pnl {after_p:+.2f}$, {100*after_p/after_sh:+.2f} c a share")
print("\nday, unit: windows after the first loss / lost among them / their pnl")
for u, d, n, l, p in first_loss_after:
    print(f"  {d} {u:28s} {n:3d} / {l} / {p:+.2f}$")
