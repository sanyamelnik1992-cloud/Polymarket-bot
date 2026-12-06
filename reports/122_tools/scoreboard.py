"""Lane scoreboard: is a bot's plus proven, or still luck?  (reports/122)

  python scoreboard.py SETTLES.csv [--since YYYY-MM-DD] [--wallet 362] [--risk 0.05]

SETTLES.csv = settles.csv of the server-reports branch (one row per settled window of a unit).
For every unit: windows, lost windows, loss rate with its one-sided 95 % upper bound (exact binomial, Clopper-Pearson),
the break-even loss rate at the unit's average price, the result per share, and a verdict.

Near-certain lanes (average price >= 0.90: win ~1-10 c, lose ~90-99 c) are judged by the loss rate, because their
daily plus is visible long before the rare loss arrives:
  PROVEN      the 95 % upper bound of the loss rate is below break-even;
  NOT PROVEN  otherwise; the column `need` = how many more windows WITHOUT a loss would prove it;
  LOSING      the loss rate itself is at or above break-even.
Other lanes (makers etc.) are judged by the mean result per window and its t (by day).
Sizing hint for PROVEN lanes: shares so that one loss costs at most RISK x wallet.
Public-safe: reads only unit names, times and amounts.
"""
import collections
import csv
import math
import sys


def binom_cdf(k, n, p):
    if p <= 0:
        return 1.0
    if p >= 1:
        return 0.0 if k < n else 1.0
    s = 0.0
    lp, lq = math.log(p), math.log1p(-p)
    for i in range(k + 1):
        s += math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq)
    return min(1.0, s)


def upper95(k, n):
    """One-sided 95 % upper bound of a binomial rate (k events in n)."""
    if n == 0:
        return 1.0
    lo, hi = k / n, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if binom_cdf(k, n, mid) > 0.05:
            lo = mid
        else:
            hi = mid
    return hi


def need_more(k, n, be):
    """Windows without a loss still needed until upper95(k, n + m) < be (None if more than 20 000)."""
    if be <= 0:
        return None
    m = 0
    while upper95(k, n + m) >= be:
        m = max(1, int(m * 1.15) + 1) if m else 1
        if m > 20000:
            return None
    lo, hi = max(0, int(m / 1.15) - 2), m
    while lo < hi:
        mid = (lo + hi) // 2
        if upper95(k, n + mid) < be:
            hi = mid
        else:
            lo = mid + 1
    return lo


def fee(p, rate=0.05):
    return rate * p * (1 - p)


def main(argv):
    path = argv[1]
    since = None
    wallet, risk = 362.0, 0.05
    a = argv[2:]
    for i, x in enumerate(a):
        if x == "--since":
            since = a[i + 1]
        if x == "--wallet":
            wallet = float(a[i + 1])
        if x == "--risk":
            risk = float(a[i + 1])
    rows = [r for r in csv.DictReader(open(path)) if not since or r["time_utc"][:10] >= since]
    by = collections.defaultdict(list)
    for r in rows:
        by[(r["mode"], r["unit"])].append(r)
    print(f"settles {path} since {since or 'start'}; one-sided 95 % bounds; wallet ${wallet:.0f}, one loss <= {100 * risk:.0f} % of it")
    hdr = (f"{'mode':5s} {'unit':26s} {'win':>5s} {'lost':>4s} {'loss%':>6s} {'up95%':>6s} {'b/e%':>5s} "
           f"{'c/sh':>6s} {'$':>8s} {'$/day':>6s} {'days':>4s} {'sh':>5s}  verdict")
    print(hdr)
    print("-" * len(hdr))
    for (mode, unit), rs in sorted(by.items(), key=lambda kv: (kv[0][0] != "live", kv[0][1])):
        n = len(rs)
        pnl = [float(r["pnl"]) for r in rs]
        cost = sum(float(r["cost"]) for r in rs)
        sh = sum(float(r["up"]) + float(r["down"]) for r in rs)
        k = sum(1 for x in pnl if x < 0)
        days = sorted({r["time_utc"][:10] for r in rs})
        px = cost / sh if sh else 0.0
        tot = sum(pnl)
        cps = 100 * tot / sh if sh else 0.0
        if px >= 0.90:
            be = (1 - px - fee(px)) / (1 - fee(px))
            u = upper95(k, n)
            if k / n >= be:
                verdict = "LOSING"
            elif u < be:
                shares = int(risk * wallet / px)
                verdict = f"PROVEN  (size hint <= {shares} sh)"
            else:
                m = need_more(k, n, be)
                verdict = f"NOT PROVEN, need {m if m is not None else '>20000'} more windows without a loss"
            print(f"{mode:5s} {unit:26s} {n:5d} {k:4d} {100 * k / n:6.2f} {100 * u:6.2f} {100 * be:5.2f} "
                  f"{cps:+6.2f} {tot:+8.2f} {tot / len(days):+6.2f} {len(days):4d} {sh / n:5.1f}  {verdict}")
        else:
            d = collections.defaultdict(float)
            for r in rs:
                d[r["time_utc"][:10]] += float(r["pnl"])
            xs = list(d.values())
            mu = sum(xs) / len(xs)
            sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (len(xs) - 1)) if len(xs) > 1 else float("nan")
            t = mu / (sd / math.sqrt(len(xs))) if len(xs) > 1 and sd > 0 else float("nan")
            verdict = f"two-sided lane: day mean ${mu:+.2f}, t {t:+.1f} over {len(xs)} days" + (
                "  (paper, plain broker: not evidence)" if mode == "paper" and unit in PLAIN else "")
            print(f"{mode:5s} {unit:26s} {n:5d} {k:4d} {100 * k / n:6.2f} {'':>6s} {'':>5s} "
                  f"{cps:+6.2f} {tot:+8.2f} {tot / len(days):+6.2f} {len(days):4d} {sh / n:5.1f}  {verdict}")


PLAIN = {"pmbot-maker", "pmbot-maker-safe", "pmbot-maker-v2", "pmbot-maker-v2f", "pmbot-maker-v3", "pmbot-maker-v4",
         "pmbot-maker-v5", "pmbot-maker-v6", "pmbot-lock-fair", "pmbot-lock-15-fair", "pmbot-lock-fair-fut"}

if __name__ == "__main__":
    main(sys.argv)
