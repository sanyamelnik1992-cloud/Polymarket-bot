"""What the day stop of 15m Ступени costs and saves, Monte Carlo on the live 40-share era.
Entries/day ~ Poisson(lam); entry price and planned shares drawn from the live windows since 8 Dec 11:00 UTC (cheap fills put back at
the rule's planned size and the price of the tier they were sent at is unknown, so their price is replaced by a random normal entry);
each entry lost with probability p (independent: the clustering test found none). Usage: python stop_mc.py SETTLES.csv"""
import csv, sys, random, statistics as stt

FEE = 0.07
rows = [r for r in csv.DictReader(open(sys.argv[1])) if r["unit"] == "pmbot-lock-15-live" and r["time_utc"] >= "2026-12-08 11:00"]
seen = {}
for r in rows:
    seen[r["key"]] = r
ents = []
for r in seen.values():
    sh = float(r["up"] or 0) + float(r["down"] or 0)
    c = float(r["cost"])
    lo, hi = 0.0, 1.0                                    # average price q from cost = sh * q * (1 + FEE (1 - q))
    for _ in range(60):
        q = (lo + hi) / 2
        lo, hi = (q, hi) if sh * q * (1 + FEE * (1 - q)) < c else (lo, q)
    if q < 0.85:                                        # a cheap fill: not a normal entry price
        continue
    plan = 10 if r["key"].startswith("xrp") else (20 if sh < 30 else 40)
    ents.append((q, plan))
print(f"entries used: {len(ents)} (since 8 Dec 11:00, cheap fills left out); avg price {stt.mean(q for q, _ in ents):.3f}; "
      f"sizes {sorted(set(s for _, s in ents))}")

def pnl(q, sh, lost):
    return -sh * q * (1 + FEE * (1 - q)) if lost else sh * (1 - q) * (1 - FEE * q)

def run(limit, p, lam, days=200000, seed=1):
    rnd = random.Random(seed)
    tot, fired, worst, daylist = 0.0, 0, 0.0, []
    for _ in range(days):
        n, t = 0, 0.0                                   # Poisson by inversion
        L, k, prod = pow(2.718281828, -lam), 0, rnd.random()
        while prod > L:
            k += 1; prod *= rnd.random()
        day = 0.0
        for _ in range(k):
            q, sh = rnd.choice(ents)
            day += pnl(q, sh, rnd.random() < p)
            if limit is not None and day <= -limit:
                fired += 1
                break
        tot += day
        daylist.append(day)
    daylist.sort()
    return tot / days, fired / days, daylist[int(0.01 * days)], daylist[int(0.05 * days)], sum(d < 0 for d in daylist) / days

for p in (0.039, 0.05):
    for lam in (5.0, 7.5):
        print(f"\nloss rate {100*p:.1f} %, {lam} entries a day:")
        for lim in (None, 36.0, 76.0):
            m, f, w1, w5, neg = run(lim, p, lam)
            name = "no stop" if lim is None else f"stop {lim:.0f}"
            print(f"  {name:8s}: {m:+6.2f}$ a day, stop fires {100*f:4.1f} % of days (every {1/f if f else float('inf'):5.1f} d), "
                  f"days < 0: {100*neg:4.1f} %, worst 1 % day {w1:+7.2f}$, 5 % {w5:+7.2f}$")
