import sys, json, time, random, math, calendar, re
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/arb")
from lib import *
import numpy as np, pandas as pd
random.seed(11); BUDGET = float(sys.argv[1]) if len(sys.argv) > 1 else 150
def ts_of(s): return calendar.timegm(time.strptime(s[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S"))
ms = json.load(open(f"{OUT}/closed_markets.json")); EXC = re.compile(r"up-or-down|updown"); use = []
for m in ms:
    if not m["closed"] or EXC.search(m["slug"] or "") or EXC.search(m["ev"] or ""): continue
    try: op = [float(x) for x in json.loads(m["op"])]; toks = json.loads(m["tokens"])
    except Exception: continue
    w = [i for i, x in enumerate(op) if x >= 0.99]
    if len(op) != 2 or len(w) != 1: continue
    m["win"] = w[0]; m["cts"] = ts_of(m["closed"]); use.append(m)
byev = {}
for m in use: byev.setdefault(m["ev"], []).append(m)
evl = list(byev); random.shuffle(evl)
pick = [random.choice(byev[e]) for e in evl]
print("usable markets", len(use), "events", len(evl), flush=True)
rows = []; done = 0; t0 = time.time(); mk_done = []
for m in pick:
    if time.time() - t0 > BUDGET: break
    try: d = http(f"https://data-api.polymarket.com/v2/trades?condition={m['cid']}&side=BUY&taker_only=true&limit=500", gap=0.3, timeout=30, tries=2)
    except Exception: continue
    done += 1; got = d.get("data") or []
    mk_done.append((m["cid"], m["ev"], len(got), got[-1]["timestamp"] if got else None, m["cts"]))
    for r in got:
        t = r["timestamp"]; p = r["price"]
        if t > m["cts"] or t < m["cts"] - 86400 or p < 0.90 or p > 0.9995: continue
        rows.append(dict(cid=m["cid"], ev=m["ev"], slug=m["slug"], tau=(m["cts"] - t) / 3600, p=p, size=r["size"], win=int(r["outcome_index"] == m["win"]), rate=m["rate"] if m["rate"] is not None else 0.05, cts=m["cts"], vol=m["vol"]))
print("markets fetched", done, "of", len(pick), "in %.0fs" % (time.time() - t0), " prints (BUY, 0.90-0.9995, last 24h before close):", len(rows), flush=True)
cov = pd.DataFrame(mk_done, columns=["cid", "ev", "n", "oldest", "cts"])
cov["span_h"] = (cov.cts - cov.oldest) / 3600
print("trades returned per market: median %d; markets where the 1000-row page reached back >=24h: %d of %d" % (cov.n.median(), int((cov.span_h >= 24).sum()), len(cov)))
df = pd.DataFrame(rows); df.to_pickle(f"{OUT}/bond_trade_rows_big.pkl")
if len(df) == 0: sys.exit()
def cl_se(x, g):
    x = np.asarray(x, float); r = x - x.mean(); s = pd.Series(r).groupby(np.asarray(g)).sum(); return math.sqrt((s ** 2).sum()) / len(x)
df["fee"] = df.rate * df.p * (1 - df.p)
df["pnl"] = np.where(df.win == 1, 1 - df.p, -df.p) - df.fee
df["usd"] = df["size"] * df.p
df["b"] = pd.cut(df.p, [0.90, 0.95, 0.97, 0.98, 0.99, 0.995, 0.9996], right=False)
df["tb"] = pd.cut(df.tau, [0, 1, 6, 24], right=True)
out = []
for (b, tb), g in df.groupby(["b", "tb"], observed=True):
    if len(g) < 8: continue
    out.append((str(b), str(tb), len(g), g.cid.nunique(), int((1 - g.win).sum()), int(g.groupby("cid").win.min().eq(0).sum()), round(g.p.mean(), 4), round(g.win.mean(), 4), round(g.pnl.mean() * 100, 3), round(cl_se(g.pnl, g.cid) * 100, 3), round(g.usd.sum()), round(g.tau.median(), 1)))
print("\nTAKER BUY PRINTS by price bucket x hours-before-resolution (executed prices, equal weight per print, SE clustered by market)")
print(pd.DataFrame(out, columns=["price", "hours_before", "prints", "markets", "lost_prints", "lost_markets", "mean_p", "win", "ev_net_c", "se_c", "usd_total", "med_h"]).to_string(index=False))
sel = df[(df.p >= 0.97) & (df.p < 0.9996)]
print("\n$ available to takers at p>=0.97 within 24h of close: per sampled market (mean) $%.0f ; markets with any: %d of %d" % (sel.usd.sum() / max(1, done), sel.cid.nunique(), done))
print("LOSING prints at p>=0.97:")
for _, r in sel[sel.win == 0].sort_values("usd", ascending=False).drop_duplicates("cid").head(10).iterrows(): print("  ", r.slug[:58], "p %.3f" % r.p, "tau %.1fh" % r.tau, "usd %.0f" % r.usd)
for lo, hi in ((0.97, 0.99), (0.99, 0.9996)):
    g = df[(df.p >= lo) & (df.p < hi) & (df.tau <= 24)]
    h = g.cts.median(); a, b = g[g.cts <= h], g[g.cts > h]
    print("walk-forward p[%.2f,%.4f) <=24h: early n=%d lost=%d ev=%.3fc | late n=%d lost=%d ev=%.3fc" % (lo, hi, len(a), int((1 - a.win).sum()), a.pnl.mean() * 100 if len(a) else float("nan"), len(b), int((1 - b.win).sum()), b.pnl.mean() * 100 if len(b) else float("nan")))
print("DONE")
