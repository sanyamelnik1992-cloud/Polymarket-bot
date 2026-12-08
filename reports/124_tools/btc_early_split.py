"""Early sniper 15m, live-proxy rule (Binance z >= 3.25, x 115-300 s, ask 0.985-0.99, first entry per window, LAG 4):
where does BTC lose? Splits by month, half, time in window, price, volatility regime, z, hour (UTC). Read-only."""
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, "/Users/maksym/Projects/Polymarket-strategy/research-2026-12-06/hist/tools")
from analyze import pick, cp  # noqa: E402

ROWS = "/Users/maksym/Projects/Polymarket-strategy/research-2026-12-06/hist/out/rows_15m_lag4.parquet"
df = pd.read_parquet(ROWS)
HALF = pd.Timestamp("2026-10-19").timestamp()


def line(name, d):
    if len(d) == 0:
        return "| %s | 0 |" % name
    n, k = len(d), int((~d.won).sum())
    lo, hi = cp(k, n)
    h1, h2 = d[d.tb < HALF], d[d.tb >= HALF]
    mon = " / ".join("%s %+.2f (%d/%d)" % (m, 100 * g.pnl.mean(), int((~g.won).sum()), len(g))
                     for m, g in sorted(d.groupby("month"), key=lambda kv: pd.Timestamp("2026-" + kv[0] + "-01")))
    return "| %s | %d | %d | %.2f %% [%.2f-%.2f] | %+.2f | %+.2f / %+.2f | %s |" % (
        name, n, k, 100 * k / n, 100 * lo, 100 * hi, 100 * d.pnl.mean(),
        100 * h1.pnl.mean() if len(h1) else np.nan, 100 * h2.pnl.mean() if len(h2) else np.nan, mon)


e = pick(df, 3.25, 115, 300, 0.985, 0.99)
e["hour"] = pd.to_datetime(e.tb, unit="s").dt.hour
print("| group | n | lost | loss % [CP95] | c/share | half1 / half2 | months c/share (lost/n) |")
print("|---|---|---|---|---|---|---|")
for a in ["btc", "eth", "sol", "xrp"]:
    print(line(a, e[e.asset == a]))
oth = e[e.asset != "btc"]
b = e[e.asset == "btc"].copy()
print(line("eth+sol+xrp", oth))
# splits for BTC (and the same split for the others as a control)
q = np.quantile(e.sigma_bp, [1 / 3, 2 / 3])
for name, f in [
    ("x 115-180 s (late)", lambda d: d[(d.x >= 115) & (d.x < 180)]),
    ("x 180-240 s", lambda d: d[(d.x >= 180) & (d.x < 240)]),
    ("x 240-300 s (early)", lambda d: d[(d.x >= 240) & (d.x <= 300)]),
    ("ask 0.985-0.989", lambda d: d[d.price < 0.9895]),
    ("ask 0.99", lambda d: d[d.price >= 0.9895]),
    ("calm (sigma low third)", lambda d: d[d.sigma_bp <= q[0]]),
    ("mid sigma", lambda d: d[(d.sigma_bp > q[0]) & (d.sigma_bp <= q[1])]),
    ("volatile (sigma top third)", lambda d: d[d.sigma_bp > q[1]]),
    ("z 3.25-4", lambda d: d[d.z < 4]),
    ("z 4-5", lambda d: d[(d.z >= 4) & (d.z < 5)]),
    ("z >= 5", lambda d: d[d.z >= 5]),
    ("hours 00-07 UTC", lambda d: d[d.hour < 8]),
    ("hours 08-13 UTC", lambda d: d[(d.hour >= 8) & (d.hour < 14)]),
    ("hours 14-21 UTC (US)", lambda d: d[(d.hour >= 14) & (d.hour < 22)]),
    ("hours 22-23 UTC", lambda d: d[d.hour >= 22]),
]:
    print(line("BTC " + name, f(b)))
    print(line("  others " + name, f(oth)))
print("\nsigma thirds (bp/s):", q)
