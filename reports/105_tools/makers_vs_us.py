"""reports/105: how the profitable makers do, hour by hour and day by day, next to our makers (paper and live) from settles.csv.

  python makers_vs_us.py WALLETS.json SETTLES.csv [FROM="YYYY-MM-DD HH:00"] [UNIT ...]

WALLETS.json = a list of wallet addresses (strings) or of {"w": address} records; keep it OUTSIDE the repo (wallets are never written
here). The exchange's own record of each wallet (data-api v2 user-pnl, interval 1w, fidelity 1h: cumulative economic_pnl and
volume_usdc points) is read for the hours from FROM (default: 24 h before its last point). The table gives all wallets together: pnl,
volume, % of volume; ours = the sum of settles.csv pnl by settle hour (a window is booked when it settles, up to ~10 min after its
hour). Then the same by UTC day (wallets with >= $500 volume that day), the share of hours and days in plus, and the correlation of the
makers' hourly % of volume with each of our units. Wallets are printed as 10-character prefixes only."""
import calendar
import csv
import datetime as dt
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

OURS = ("pmbot-maker-live", "pmbot-maker-v2", "pmbot-maker-v4", "pmbot-maker-v5", "pmbot-maker-v6")


def get(u):
    for k in range(4):
        r = subprocess.run(["curl", "-sS", "-m", "60", u], capture_output=True, text=True).stdout
        try:
            return json.loads(r)
        except Exception:  # noqa: BLE001
            time.sleep(1 + k)
    return {}


def points(w):
    j = get(f"https://data-api.polymarket.com/v2/user-pnl?user={w}&time_period=all&interval=1w&fidelity=1h")
    return w, (j.get("data") or {}).get("points") or []


def at(p, t):
    best = None
    for x in p:
        if x["timestamp"] <= t:
            best = x
        else:
            break
    return best


def delta(p, t0, t1, key="economic_pnl"):
    a, b = at(p, t0), at(p, t1)
    return None if (a is None or b is None) else b[key] - a[key]


def main():
    wallets = [r["w"] if isinstance(r, dict) else r for r in json.load(open(sys.argv[1]))]
    rows = list(csv.DictReader(open(sys.argv[2])))
    units = [u for u in (sys.argv[4:] or OURS) if any(r["unit"] == u for r in rows)]
    with ThreadPoolExecutor(10) as ex:
        P = {w: p for w, p in ex.map(points, wallets) if p}
    last_t = max(p[-1]["timestamp"] for p in P.values())
    if len(sys.argv) > 3 and sys.argv[3]:
        d, h = sys.argv[3].split(" ")
        y, m, dd = map(int, d.split("-"))
        first = calendar.timegm((y, m, dd, int(h.split(":")[0]), 0, 0))
    else:
        first = last_t - last_t % 3600 - 24 * 3600
    print(f"{len(P)} wallets with data, last point {dt.datetime.fromtimestamp(last_t, dt.timezone.utc):%d %H:%M} UTC")
    O = {u: {} for u in units}
    for r in rows:
        if r["unit"] in O:
            t = calendar.timegm(dt.datetime.strptime(r["time_utc"], "%Y-%m-%d %H:%M:%S").timetuple())
            O[r["unit"]][t - t % 3600] = O[r["unit"]].get(t - t % 3600, 0.0) + float(r["pnl"])
    hours = list(range(first, last_t - 3599, 3600))
    print(f"\n{'hour UTC':9s} {'makers $':>9s} {'vol $k':>7s} {'%vol':>6s} | " + " ".join(f"{u[-4:]:>7s}" for u in units))
    series = []
    for t in hours:
        pnl = vol = 0.0
        for p in P.values():
            a, v = delta(p, t, t + 3600), delta(p, t, t + 3600, "volume_usdc")
            if a is not None and v is not None:
                pnl += a
                vol += v
        series.append((pnl, vol, [O[u].get(t, 0.0) for u in units]))
        print(f"{dt.datetime.fromtimestamp(t, dt.timezone.utc):%d %H:00} {pnl:+9.0f} {vol / 1000:7.0f} {100 * pnl / max(vol, 1):+6.2f} | "
              + " ".join(f"{x:+7.2f}" for x in series[-1][2]))
    pnl, vol = sum(s[0] for s in series), sum(s[1] for s in series)
    pct = np.array([100 * s[0] / max(s[1], 1) for s in series])
    print(f"\nall {len(series)} hours: makers {pnl:+,.0f} $ on {vol / 1e6:.2f} M = {100 * pnl / max(vol, 1):+.2f} %, "
          f"{int((pct > 0).sum())} hours in plus; ours " + ", ".join(f"{u[-4:]} {sum(s[2][i] for s in series):+.2f}" for i, u in enumerate(units)))
    for i, u in enumerate(units):
        y = np.array([s[2][i] for s in series])
        live = np.abs(y) > 0
        if live.sum() > 5:
            print(f"correlation of the hourly % of volume with {u[-4:]} ({int(live.sum())} hours with windows): "
                  f"{np.corrcoef(pct[live], y[live])[0, 1]:+.2f}; makers' mean % in the hours it lost > $5: "
                  f"{pct[y < -5].mean() if (y < -5).any() else float('nan'):+.2f}, in those it won > $5: "
                  f"{pct[y > 5].mean() if (y > 5).any() else float('nan'):+.2f}")
    print("\nby UTC day (wallets with >= $500 volume): makers pnl, volume, % (in plus) | ours")
    for d in range(first - first % 86400, last_t, 86400):
        pnl = vol = 0.0
        n = plus = 0
        for p in P.values():
            x, v = delta(p, d, min(d + 86400, last_t)), delta(p, d, min(d + 86400, last_t), "volume_usdc")
            if x is None or v is None or v < 500:
                continue
            pnl, vol, n, plus = pnl + x, vol + v, n + 1, plus + (x > 0)
        o = {u: sum(v for h, v in O[u].items() if d <= h < d + 86400) for u in units}
        print(f"{dt.datetime.fromtimestamp(d, dt.timezone.utc):%d %b} {pnl:+9.0f} {vol / 1e6:6.2f}M {100 * pnl / max(vol, 1):+6.2f} % ({plus}/{n}) | "
              + " ".join(f"{u[-4:]} {o[u]:+7.2f}" for u in units))


main()
