import sys, json, math, collections, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import BASE
from crawl import parse_ts
from analysis import cluster_mean
from analysis2 import RATE
D = BASE + "/data"
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
mk = {m["id"]: m for m in json.load(open(D + "/fin_ud_markets.json"))}
rows = []; nm = 0; empty = 0; ncap = 0
for l in open(D + "/fin_ud_trades.jsonl"):
    x = json.loads(l); m = mk.get(x["id"])
    if not m: continue
    nm += 1
    if not x["T"]: empty += 1
    ts_s = parse_ts(m["endDate"]); win_name = m["outcomes"][m["win_idx"]]
    rate = 0.0 if not m.get("feesEnabled") else RATE.get(m.get("feeType"), 0.05)
    day = dt.datetime.fromtimestamp(ts_s, dt.timezone.utc).strftime("%Y-%m-%d")
    seen = set(); capped = (len(x["T"]) >= 500)
    if capped: ncap += 1
    for (t, p, sz, side, oi, txh) in x["T"]:
        first = txh not in seen; seen.add(txh)
        if not first: continue          # keep only the first row of each transaction (taker row)
        if side != "BUY" or t is None or p is None: continue
        mins = (ts_s - float(t)) / 60.0
        if mins < 0 or mins > 120: continue
        rows.append(dict(id=x["id"], day=day, T=ts_s, mins=mins, t=float(t), price=float(p), size=float(sz or 0), win=int(oi == m["win_idx"]), rate=rate, capped=capped))
df = pd.DataFrame(rows)
print("markets whose trade list hit the 500-row page cap (older trades may be missing):", ncap, "| markets with trades file:", nm, "(no trades at all:", empty, ") | BUY trades within 120 min before end:", len(df), "| days:", df["day"].nunique())
df["roi"] = df["win"] / (df["price"] + df["rate"] * df["price"] * (1 - df["price"])) - 1
mb = [(0, 2), (2, 5), (5, 10), (10, 20), (20, 40), (40, 60), (60, 120)]
pb = [(0.5, .8), (.8, .9), (.9, .95), (.95, .98), (.98, .995)]
tmed = df["T"].median()
print("\nTAKER BUYS (real fills, no extra slippage): minutes-to-close x price bucket; roi per $ after taker fee; t clustered by day; $/day = total $ of such buys per calendar day across ~700 sampled markets (x ~%.1f for whole population)" % (11684 / 700))
for (a, b) in mb:
    for (lo, hi) in pb:
        g = df[(df["mins"] >= a) & (df["mins"] < b) & (df["price"] >= lo) & (df["price"] < hi)]
        if len(g) < 25: continue
        mu, se = cluster_mean(g["roi"].values, g["day"].values)
        g1 = g[g["T"] < tmed]; g2 = g[g["T"] >= tmed]
        usd = (g["size"] * g["price"]).sum(); nd = g["day"].nunique()
        print("%3d-%3dmin p[%.2f,%.3f) trades=%5d mkts=%4d days=%3d price=%.3f win=%.4f loss=%3d (exp %.1f) | roi=%+.3f t=%+.2f | h1 %+.3f h2 %+.3f | $/trade med %.0f | $ per day (sample) %.0f" % (
            a, b, lo, hi, len(g), g["id"].nunique(), nd, g["price"].mean(), g["win"].mean(), int((1 - g["win"]).sum()), float((1 - g["price"]).sum()), mu, mu / se if se > 0 else float("nan"),
            g1["roi"].mean() if len(g1) else float("nan"), g2["roi"].mean() if len(g2) else float("nan"), (g["size"] * g["price"]).median(), usd / max(nd, 1)))
# entry-rule simulation: first BUY trade in the last W minutes with price in [lo,hi], one entry per market, +0.5c extra slippage
print("\nENTRY RULE: first taker BUY trade in the last W min with price in [lo,hi] (either side), +0.5c slippage + fee; one entry per market")
res = []
for W in (10, 30, 60):
    for (lo, hi) in [(0.90, 0.95), (0.90, 0.97), (0.93, 0.98), (0.95, 0.98), (0.90, 0.98), (0.80, 0.98)]:
        g = df[(df["mins"] <= W) & (df["price"] >= lo) & (df["price"] < hi)].sort_values("t").groupby("id").head(1)
        if len(g) < 20: continue
        cost = g["price"] + 0.005 + g["rate"] * g["price"] * (1 - g["price"]); r = (g["win"] / cost - 1).values
        mu, se = cluster_mean(r, g["day"].values); g1 = g[g["T"] < tmed]; g2 = g[g["T"] >= tmed]
        c1 = (g1["price"] + 0.005 + g1["rate"] * g1["price"] * (1 - g1["price"])); c2 = (g2["price"] + 0.005 + g2["rate"] * g2["price"] * (1 - g2["price"]))
        ndays = df["day"].nunique()
        print("W=%2dmin p[%.2f,%.2f) entries=%4d (%.2f/day-in-sample, x%.1f for population) price=%.3f win=%.4f losses=%d (exp %.1f) roi=%+.4f t=%+.2f | h1 n=%d roi=%+.4f | h2 n=%d roi=%+.4f | median fill $%.0f" % (
            W, lo, hi, len(g), len(g) / ndays, 11684 / 700, g["price"].mean(), g["win"].mean(), int((1 - g["win"]).sum()), float((1 - g["price"]).sum()), mu, mu / se if se > 0 else float("nan"),
            len(g1), (g1["win"] / c1 - 1).mean() if len(g1) else float("nan"), len(g2), (g2["win"] / c2 - 1).mean() if len(g2) else float("nan"), (g["size"] * g["price"]).median()))
