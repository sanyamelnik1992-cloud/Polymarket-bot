import sys, json, math, re, collections, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import BASE
from crawl import parse_ts
from analysis import cluster_mean
from analysis2 import RATE
D = BASE + "/data"
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
mk = {m["id"]: m for m in json.load(open(D + "/fin_ud_markets.json"))}
ser = {}
for l in open(D + "/fin_ud_prices.jsonl"):
    try: x = json.loads(l)
    except Exception: continue
    ser[x["id"]] = x["S"]
print("up/down finance markets resolved:", len(mk), "with series:", sum(1 for k in ser if ser[k]), "of", len(ser))
oc = collections.Counter(tuple(m["outcomes"]) for m in mk.values()); print("outcomes:", oc.most_common(4))
hrs = collections.Counter(dt.datetime.fromtimestamp(parse_ts(m["endDate"]), dt.timezone.utc).hour for m in mk.values()); print("end hour UTC:", sorted(hrs.items()))
tick = collections.Counter(re.split(r"-up-or-down|-opens-up|-close", m["slug"] or "")[0][:28] for m in mk.values()); print("tickers (slug prefix):", tick.most_common(25))
vols = sorted(m["vol"] or 0 for m in mk.values()); print("volume per market: median $%.0f p25 $%.0f p75 $%.0f total $%.1fM" % (vols[len(vols)//2], vols[len(vols)//4], vols[3*len(vols)//4], sum(vols)/1e6))
print("fees:", collections.Counter((m["feesEnabled"], m["feeType"]) for m in mk.values()).most_common(4))
print("sample questions:", [m["question"][:70] for m in list(mk.values())[:4]])
HS = [("3h", 10800, 900), ("2h", 7200, 600), ("1h", 3600, 600), ("30m", 1800, 300), ("15m", 900, 240), ("10m", 600, 180), ("5m", 300, 120), ("2m", 120, 90)]
rows = []
for mid, m in mk.items():
    S = np.array(ser.get(mid, []), dtype=float).reshape(-1, 2)
    if len(S) < 3: continue
    ts_s = parse_ts(m["endDate"]); ts_a = parse_ts(m["closedTime"]) or ts_s
    y0 = 1 if m["win_idx"] == 0 else 0
    rate = 0.0 if not m.get("feesEnabled") else RATE.get(m.get("feeType"), 0.05)
    day = dt.datetime.fromtimestamp(ts_s, dt.timezone.utc).strftime("%Y-%m-%d")
    for hn, hs, tol in HS:
        t = ts_s - hs
        if ts_a <= t + 30: continue
        i = np.searchsorted(S[:, 0], t, side="right") - 1
        if i < 0 or t - S[i, 0] > tol: continue
        p0 = float(S[i, 1])
        for side in (0, 1):
            rows.append(dict(id=mid, day=day, T=ts_s, h=hn, price=(p0 if side == 0 else 1 - p0), win=(y0 if side == 0 else 1 - y0), rate=rate, lock=(ts_a - t) / 86400.0, tk=re.split(r"-up-or-down", m["slug"] or "")[0][:20]))
df = pd.DataFrame(rows)
if df.empty: print("NO ROWS"); sys.exit()
print("usable markets:", df["id"].nunique(), "days:", df["day"].nunique(), "range", df["day"].min(), df["day"].max())
fav = df[df["price"] >= 0.5].copy(); tmed = fav["T"].median()
def cell(g, slip):
    cost = g["price"] + slip + g["rate"] * g["price"] * (1 - g["price"]); ok = (cost <= 0.995).values; g = g[ok]; cost = cost[ok]
    if len(g) < 8: return None
    r = (g["win"] / cost - 1).values; mu, se = cluster_mean(r, g["day"].values)
    pv = (g["price"] * (1 - g["price"])).sum()
    return dict(n=len(g), nd=g["day"].nunique(), price=g["price"].mean(), win=g["win"].mean(), loss=int((1 - g["win"]).sum()), exp_loss=float((1 - g["price"]).sum()), roi=mu, se=se, t=(mu / se if se > 0 else np.nan), z=(g["win"].sum() - g["price"].sum()) / math.sqrt(pv) if pv > 0 else np.nan, lock=g["lock"].mean())
print("\nroi = return per $ after slippage + taker fee (rate 0.05 x p(1-p) assumed); t clustered by calendar day; z = calibration z (wins - sum(price)) / sqrt(sum p(1-p))")
for h, _, _ in HS:
    for lo, hi in [(0.5, .7), (.7, .8), (.8, .9), (.9, .95), (.95, .98), (.98, .995)]:
        g = fav[(fav["h"] == h) & (fav["price"] >= lo) & (fav["price"] < hi)]
        a = cell(g, 0.01)
        if not a: continue
        b = cell(g, 0.02); g1 = cell(g[g["T"] < tmed], 0.01); g2 = cell(g[g["T"] >= tmed], 0.01)
        print("%-4s p[%.2f,%.3f) n=%4d days=%3d price=%.3f win=%.3f loss=%3d (exp %.1f) z=%+.2f | roi1c=%+.3f t=%+.2f | roi2c=%s | h1 n=%s roi=%s | h2 n=%s roi=%s | lock %.2fd" % (
            h, lo, hi, a["n"], a["nd"], a["price"], a["win"], a["loss"], a["exp_loss"], a["z"], a["roi"], a["t"], ("%+.3f" % b["roi"]) if b else "na",
            g1["n"] if g1 else 0, ("%+.3f" % g1["roi"]) if g1 else "na", g2["n"] if g2 else 0, ("%+.3f" % g2["roi"]) if g2 else "na", a["lock"]))
print("\n=== pooled favourite calibration by horizon (all prices >= 0.5)")
for h, _, _ in HS:
    g = fav[fav["h"] == h]
    if len(g) > 20:
        d = (g["win"] - g["price"]).values; mu, se = cluster_mean(d, g["day"].values); print("%-4s n=%d price=%.3f win=%.3f exc=%+.2fpp se=%.2f t=%+.2f" % (h, len(g), g["price"].mean(), g["win"].mean(), 100 * mu, 100 * se, mu / se if se > 0 else float("nan")))
