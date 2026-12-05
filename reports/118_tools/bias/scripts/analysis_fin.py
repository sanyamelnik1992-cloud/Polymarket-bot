import sys, json, math, re, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import BASE
from crawl import parse_ts
from analysis import cluster_mean
from analysis2 import RATE
D = BASE + "/data"
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
ser = {}
for l in open(D + "/fin_prices.jsonl"):
    try: x = json.loads(l)
    except Exception: continue
    ser[x["id"]] = x["S"]
mk = {}
for l in open(D + "/markets.jsonl"):
    i = l.find('"id": "'); mid = l[i + 7: l.index('"', i + 7)]
    if mid in ser:
        m = json.loads(l)
        outs = json.loads(m["outcomes"]) if isinstance(m["outcomes"], str) else m["outcomes"]
        if [o.lower() for o in outs] == ["up", "down"]: mk[mid] = m
HS = [("2h", 7200, 600), ("1h", 3600, 600), ("30m", 1800, 300), ("15m", 900, 300), ("5m", 300, 180)]
rows = []
for mid, m in mk.items():
    S = np.array(ser[mid], dtype=float).reshape(-1, 2)
    if len(S) < 3: continue
    ts_s = parse_ts(m["endDate"]); ts_a = parse_ts(m.get("closedTime")) or parse_ts(m["ev"].get("closedTime"))
    y0 = 1 if m["win_idx"] == 0 else 0
    rate = 0.0 if not m.get("feesEnabled") else RATE.get(m.get("feeType"), 0.05)
    day = dt.datetime.fromtimestamp(ts_s, dt.timezone.utc).strftime("%Y-%m-%d")
    for hn, hs, tol in HS:
        t = ts_s - hs
        if ts_a <= t + 60: continue
        i = np.searchsorted(S[:, 0], t, side="right") - 1
        if i < 0 or t - S[i, 0] > tol: continue
        p0 = float(S[i, 1])
        for side in (0, 1):
            price = p0 if side == 0 else 1 - p0; win = y0 if side == 0 else 1 - y0
            rows.append(dict(id=mid, ev=str(m["ev"]["id"]), day=day, T=ts_s, h=hn, price=price, win=win, rate=rate, lock=(ts_a - t) / 86400.0, ft=m.get("feeType"), slug=m["ev"]["slug"]))
df = pd.DataFrame(rows)
print("fin markets with series:", len(ser), "usable markets:", df["id"].nunique(), "rows", len(df), "| date range", df["day"].min(), df["day"].max(), "| fee types:", df["ft"].value_counts().to_dict())
fav = df[df["price"] >= 0.5].copy()
def roi_cell(g, slip):
    cost = g["price"] + slip + g["rate"] * g["price"] * (1 - g["price"]); ok = (cost <= 0.995).values; g = g[ok]; cost = cost[ok]
    if len(g) < 5: return None
    r = (g["win"] / cost - 1).values; mu, se = cluster_mean(r, g["day"].values)   # cluster by calendar day (all tickers co-move)
    return dict(n=len(g), nd=g["day"].nunique(), price=g["price"].mean(), win=g["win"].mean(), loss=int((1 - g["win"]).sum()), roi=mu, se=se, t=(mu / se if se > 0 else np.nan))
tmed = fav["T"].median()
print("\n(roi after 1c slippage + taker fee; t clustered by calendar day; h1/h2 = first/second half of period)")
for h, _, _ in HS:
    for lo, hi in [(0.5, .7), (.7, .8), (.8, .9), (.9, .95), (.95, .98), (.98, .995)]:
        g = fav[(fav["h"] == h) & (fav["price"] >= lo) & (fav["price"] < hi)]
        if len(g) < 20: continue
        a = roi_cell(g, 0.01); b = roi_cell(g, 0.02); g1 = roi_cell(g[g["T"] < tmed], 0.01); g2 = roi_cell(g[g["T"] >= tmed], 0.01)
        if not a: continue
        print("%-4s p[%.2f,%.3f) n=%4d days=%3d price=%.3f win=%.3f loss=%3d | roi1c=%+.3f t=%+.2f | roi2c=%s | h1 n=%s roi=%s | h2 n=%s roi=%s | lock %.2fd" % (
            h, lo, hi, a["n"], a["nd"], a["price"], a["win"], a["loss"], a["roi"], a["t"], ("%+.3f" % b["roi"]) if b else "na",
            g1["n"] if g1 else 0, ("%+.3f" % g1["roi"]) if g1 else "na", g2["n"] if g2 else 0, ("%+.3f" % g2["roi"]) if g2 else "na", g["lock"].mean()))
