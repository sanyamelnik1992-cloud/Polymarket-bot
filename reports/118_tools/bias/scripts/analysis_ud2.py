import sys, json, math, re, collections, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import BASE
from crawl import parse_ts
from analysis import cluster_mean
from analysis2 import RATE
D = BASE + "/data"
mk = {m["id"]: m for m in json.load(open(D + "/fin_ud_markets.json"))}
ser = {}
for l in open(D + "/fin_ud_prices.jsonl"):
    try: x = json.loads(l)
    except Exception: continue
    ser[x["id"]] = x["S"]
NPOP = len(mk); NS = sum(1 for k in ser if ser[k])
days_all = sorted({dt.datetime.fromtimestamp(parse_ts(mk[k]["endDate"]), dt.timezone.utc).strftime("%Y-%m-%d") for k in ser if k in mk})
print("population markets:", NPOP, "| with 1-min series:", NS, "| scale to population x%.2f | distinct end days in sample: %d" % (NPOP / NS, len(days_all)))
pop_days = len({dt.datetime.fromtimestamp(parse_ts(m["endDate"]), dt.timezone.utc).strftime("%Y-%m-%d") for m in mk.values()})
def entries(W, lo, hi, slip=0.01):
    out = []
    for mid, S in ser.items():
        m = mk.get(mid)
        if not m or len(S) < 3: continue
        S = np.array(S, float); ts_s = parse_ts(m["endDate"]); ts_a = parse_ts(m["closedTime"]) or ts_s
        msk = (S[:, 0] >= ts_s - W * 60) & (S[:, 0] <= ts_s - 60)
        if not msk.any(): continue
        t = S[msk, 0]; p = S[msk, 1]
        c0 = (p >= lo) & (p < hi); c1 = ((1 - p) >= lo) & ((1 - p) < hi); c = c0 | c1
        if not c.any(): continue
        i = int(np.argmax(c)); side = 0 if c0[i] else 1; price = float(p[i] if side == 0 else 1 - p[i])
        y0 = 1 if m["win_idx"] == 0 else 0; win = y0 if side == 0 else 1 - y0
        rate = 0.0 if not m.get("feesEnabled") else RATE.get(m.get("feeType"), 0.05)
        cost = price + slip + rate * price * (1 - price)
        day = dt.datetime.fromtimestamp(ts_s, dt.timezone.utc).strftime("%Y-%m-%d")
        out.append(dict(id=mid, day=day, T=ts_s, price=price, win=win, roi=win / cost - 1, mins=(ts_s - t[i]) / 60, typ="UD" if m["outcomes"] == ["Up", "Down"] else "YN", slug=m["slug"], vol=m.get("vol") or 0))
    return pd.DataFrame(out)
print("\nENTRY RULE on 1-min price series: first minute in the last W min (until 1 min before the end) when either side is quoted in [lo,hi); entry cost = price + slip + taker fee (0.05 x p(1-p) assumed)")
print("(price series = last/mid price, NOT the ask: slippage 1c and 2c shown; entries/day scaled to the whole population of %d markets over %d trading days)" % (NPOP, pop_days))
main = None
for W in (10, 20, 30, 45, 60):
    for (lo, hi) in [(0.95, 0.98), (0.93, 0.98), (0.90, 0.98), (0.85, 0.95), (0.98, 0.995)]:
        g = entries(W, lo, hi, 0.01)
        if len(g) < 20: continue
        g2 = entries(W, lo, hi, 0.02)
        tmed = g["T"].median(); mu, se = cluster_mean(g["roi"].values, g["day"].values)
        h1 = g[g["T"] < tmed]; h2 = g[g["T"] >= tmed]
        pv = (g["price"] * (1 - g["price"])).sum(); z = (g["win"].sum() - g["price"].sum()) / math.sqrt(pv)
        print("W=%2d p[%.2f,%.3f) entries=%4d price=%.3f win=%.4f losses=%2d (exp %.1f) z=%+.2f | roi1c=%+.4f t=%+.2f roi2c=%+.4f | h1 n=%d roi=%+.4f | h2 n=%d roi=%+.4f | entries/day(pop)=%.1f | med vol $%.0f" % (
            W, lo, hi, len(g), g["price"].mean(), g["win"].mean(), int((1 - g["win"]).sum()), float((1 - g["price"]).sum()), z, mu, mu / se if se > 0 else float("nan"), g2["roi"].mean(),
            len(h1), h1["roi"].mean(), len(h2), h2["roi"].mean(), len(g) * (NPOP / NS) / pop_days, g["vol"].median()))
        if (W, lo, hi) == (30, 0.93, 0.98): main = g
if main is not None:
    print("\nMAIN RULE W=30 p[0.93,0.98): by type:", main.groupby("typ")["win"].agg(["count", "mean"]).to_dict("index"))
    print("losses:", main[main["win"] == 0][["slug", "price", "mins"]].to_string(index=False)[:900])
    main["month"] = main["day"].str[:7]; print(main.groupby("month").agg(n=("win", "size"), win=("win", "mean"), roi=("roi", "mean")).round(3).to_string())
    for stake in (10, 20, 50): 
        epd = len(main) * (NPOP / NS) / pop_days
        print("stake $%d/entry: gross $/day ~ %.2f (entries/day %.1f x $%d x roi %.3f)" % (stake, epd * stake * main["roi"].mean(), epd, stake, main["roi"].mean()))
