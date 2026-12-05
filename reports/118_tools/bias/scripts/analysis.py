import sys, json, math, collections, re, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import BASE
D = BASE + "/data"; LG = BASE + "/logs"
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30); pd.set_option("display.max_rows", 500)
def parse_ts(s):
    if not s: return None
    s = str(s).strip().replace("Z", "+00:00").replace(" ", "T")
    if re.search(r"[+-]\d\d$", s): s += ":00"
    try: d = dt.datetime.fromisoformat(s)
    except Exception: return None
    if d.tzinfo is None: d = d.replace(tzinfo=dt.timezone.utc)
    return int(d.timestamp())
CATS = [("weather", {"weather","daily-temperature","highest-temperature"}),
        ("finance_updown", {"finance-updown","pyth-finance"}),
        ("crypto_price", {"crypto-prices","crypto","bitcoin","ethereum","solana","xrp"}),
        ("sports", {"sports","games"}),
        ("politics_world", {"politics","elections","world","geopolitics","us-politics","global-elections","trump","middle-east","ukraine","russia","china","israel","iran","world-affairs","foreign-policy","us-elections","primaries","congress","immigration"}),
        ("economy_finance", {"finance","economy","fed","inflation","rates","stocks","equities","commodities","business","earnings","ipo","fed-rates","jobs","gdp","economics","indicies"})]
def cat_of(tags):
    tg = set(tags or [])
    for name, ts in CATS:
        if tg & ts: return name
    return "culture_other"
HOR = [("90d", 90*86400), ("30d", 30*86400), ("7d", 7*86400), ("3d", 3*86400), ("1d", 86400), ("6h", 6*3600)]
BYDATE = re.compile(r"\b(by|before|until)\b", re.I)
def load():
    pr = {}
    for l in open(D + "/prices.jsonl"):
        try: x = json.loads(l)
        except Exception: continue
        pr[x["id"]] = x
    mk = {}
    for l in open(D + "/markets.jsonl"):
        i = l.find('"id": "'); 
        try:
            mid = l[i + 7: l.index('"', i + 7)]
        except Exception: continue
        if mid in pr:
            mk[mid] = json.loads(l)
    return mk, pr
def build(mk, pr):
    rows = []
    for mid, m in mk.items():
        p = pr[mid]; tags = m["ev"]["tags"] or []; cat = cat_of(tags)
        ts_s = parse_ts(m.get("endDate")); ts_a = parse_ts(m.get("closedTime")) or parse_ts(m["ev"].get("closedTime"))
        gst = parse_ts(m.get("gameStartTime"))
        T = gst if (cat == "sports" and gst) else ts_s
        if not T or not ts_a: continue
        A = np.array(p["A"], dtype=float).reshape(-1, 2); B = np.array(p["B"], dtype=float).reshape(-1, 2)
        outs = json.loads(m["outcomes"]) if isinstance(m["outcomes"], str) else m["outcomes"]
        yn = [o.lower() for o in outs] == ["yes", "no"]
        y0 = 1 if m["win_idx"] == 0 else 0
        for hn, hs in HOR:
            t = T - hs
            if ts_a <= t + 900: continue
            price = None; src = None
            if hs <= 86400 and len(B):
                i = np.searchsorted(B[:, 0], t, side="right") - 1
                if i >= 0 and t - B[i, 0] <= 5400: price = B[i, 1]; src = "B"
            if price is None and hs >= 86400 and len(A):
                i = np.searchsorted(A[:, 0], t, side="right") - 1
                if i >= 0 and t - A[i, 0] <= 13 * 3600: price = A[i, 1]; src = "A"
            if price is None: continue
            rows.append(dict(id=mid, ev=str(m["ev"]["id"]), cat=cat, yn=yn, hor=hn, hs=hs, T=T, p0=float(price), y0=y0, lock=(ts_a - t) / 86400.0,
                             vol=m.get("volumeNum"), q=m.get("question") or "", smt=m.get("sportsMarketType"), nr=bool(m.get("negRisk")), src=src,
                             sub=next((x for x in tags if x in ("nba","nfl","mlb","nhl","soccer","tennis","esports","ncaa","ufc","cricket","golf","f1","rugby","boxing","mma")), "")))
    return pd.DataFrame(rows)
def cluster_mean(x, g):
    x = np.asarray(x, float); n = len(x); mu = x.mean()
    s = pd.Series(x - mu).groupby(np.asarray(g)).sum()
    return mu, math.sqrt(float((s ** 2).sum())) / n
def cell(g, slip):
    g = g[g["price"] + slip <= 0.995]
    if len(g) < 5: return None
    r = (g["win"] / (g["price"] + slip) - 1).values
    mu, se = cluster_mean(r, g["ev"].values)
    return dict(n=len(g), nev=g["ev"].nunique(), roi=mu, se=se, t=(mu / se if se > 0 else np.nan), win=g["win"].mean(), price=g["price"].mean(), lock=g["lock"].mean())
def sides(df):
    a = df.copy(); a["side"] = 0; a["price"] = a["p0"]; a["win"] = a["y0"]
    b = df.copy(); b["side"] = 1; b["price"] = 1 - b["p0"]; b["win"] = 1 - b["y0"]
    return pd.concat([a, b], ignore_index=True)
def calib(df, price_col, win_col, bins, gcols, minn=30):
    out = []; d0 = df.copy(); d0["b"] = pd.cut(d0[price_col], bins, right=False)
    for key, g in d0.groupby(gcols + ["b"], observed=True):
        if len(g) < minn: continue
        d = (g[win_col] - g[price_col]).values; mu, se = cluster_mean(d, g["ev"].values)
        out.append(dict(zip(gcols + ["b"], key if isinstance(key, tuple) else (key,))) | dict(n=len(g), nev=g["ev"].nunique(), price=round(g[price_col].mean(), 4), win=round(g[win_col].mean(), 4), exc_pp=round(100 * mu, 2), se_pp=round(100 * se, 2), t=round(mu / se, 2) if se > 0 else np.nan))
    return pd.DataFrame(out)
if __name__ == "__main__":
    mk, pr = load()
    df = build(mk, pr)
    print("markets with prices:", len(pr), "loaded", len(mk), "rows(market x horizon):", len(df))
    print(df.groupby(["cat"]).agg(markets=("id", "nunique"), events=("ev", "nunique")).to_string())
    print(df.pivot_table(index="cat", columns="hor", values="id", aggfunc="nunique").reindex(columns=[h for h, _ in HOR]).to_string())
    tmed = df["T"].median(); print("median T", dt.datetime.fromtimestamp(tmed, dt.timezone.utc).date(), "first/last", dt.datetime.fromtimestamp(df["T"].min(), dt.timezone.utc).date(), dt.datetime.fromtimestamp(df["T"].max(), dt.timezone.utc).date())
    # ---- table 1: Yes/No markets, YES-price calibration (non-sports and sports separately), pooled over cats and by cat
    yn = df[df["yn"]].copy(); yn["price"] = yn["p0"]; yn["win"] = yn["y0"]
    bins = [0, .02, .05, .10, .20, .35, .5, .65, .8, .9, .95, .98, 1.0001]
    for h in ["30d", "7d", "1d"]:
        c = calib(yn[yn["hor"] == h], "price", "win", bins, ["cat"], minn=40)
        print("\n=== YES-price calibration, Yes/No markets, horizon", h, "(exc_pp = realised YES freq - YES price)")
        print(c.to_string(index=False))
    # ---- table 2: favourites in non-Yes/No markets (teams etc) by sub-sport
    s = sides(df[~df["yn"]]); fav = s[s["price"] >= 0.5].copy()
    fb = [0.5, .6, .7, .8, .9, .95, .98, 1.0001]
    for h in ["1d", "6h"]:
        c = calib(fav[fav["hor"] == h], "price", "win", fb, ["cat"], minn=40)
        print("\n=== FAVOURITE calibration, non-Yes/No markets, horizon", h)
        print(c.to_string(index=False))
    c = calib(fav[(fav["hor"] == "6h") & (fav["cat"] == "sports")], "price", "win", fb, ["sub"], minn=40)
    print("\n=== sports favourite 6h by sub-sport"); print(c.to_string(index=False))
    # ---- rule grid with walk-forward
    S = sides(df); S["fav"] = S["price"] >= 0.5
    S["bydate"] = S["q"].str.contains(BYDATE)
    fbins = [(0.5, .65), (.65, .8), (.8, .9), (.9, .95), (.95, .98), (.98, .995)]
    cells = []
    nonsp = ["politics_world", "culture_other", "economy_finance", "crypto_price"]
    for cat in ["sports"] + nonsp + ["ALLNONSPORTS"]:
        for h in ["7d", "1d", "6h"]:
            for (lo, hi) in fbins:
                m = (S["hor"] == h) & (S["price"] >= lo) & (S["price"] < hi) & S["fav"]
                m &= (S["cat"] == cat) if cat != "ALLNONSPORTS" else S["cat"].isin(nonsp)
                cells.append(("F1fav", cat, h, lo, hi, m))
    for cat in nonsp + ["ALLNONSPORTS"]:
        for h in ["90d", "30d", "7d"]:
            for (lo, hi) in fbins:
                m = (S["hor"] == h) & (S["price"] >= lo) & (S["price"] < hi) & (S["side"] == 1) & S["yn"] & S["bydate"]
                m &= (S["cat"] == cat) if cat != "ALLNONSPORTS" else S["cat"].isin(nonsp)
                cells.append(("F2NObydate", cat, h, lo, hi, m))
    print("\nNumber of pre-specified rule cells tried:", len(cells))
    res = []
    for fam, cat, h, lo, hi, m in cells:
        g = S[m]
        if len(g) < 30: continue
        row = dict(fam=fam, cat=cat, h=h, lo=lo, hi=hi)
        for sl in (0.01, 0.02):
            r = cell(g, sl)
            if r is None: row[f"n{sl}"] = 0; continue
            row.update({f"n": r["n"], f"nev": r["nev"], f"roi{int(sl*100)}": r["roi"], f"t{int(sl*100)}": r["t"], "win": r["win"], "price": r["price"], "lock": r["lock"]})
        g1 = g[g["T"] < tmed]; g2 = g[g["T"] >= tmed]
        for nm, gg in (("h1", g1), ("h2", g2)):
            r = cell(gg, 0.01)
            row[f"{nm}_n"] = r["n"] if r else 0; row[f"{nm}_roi"] = r["roi"] if r else np.nan; row[f"{nm}_t"] = r["t"] if r else np.nan
        res.append(row)
    R = pd.DataFrame(res)
    R.to_csv(LG + "/rule_grid.csv", index=False)
    cols = ["fam", "cat", "h", "lo", "hi", "n", "nev", "price", "win", "lock", "roi1", "t1", "roi2", "t2", "h1_n", "h1_roi", "h1_t", "h2_n", "h2_roi", "h2_t"]
    R = R.round(4)
    print("\n=== top 30 cells by slip-1c t-stat (nev >= 25)")
    print(R[R["nev"] >= 25].sort_values("t1", ascending=False).head(30)[cols].to_string(index=False))
    print("\n=== bottom 10 (most negative) cells")
    print(R[R["nev"] >= 25].sort_values("t1").head(10)[cols].to_string(index=False))
    # walk-forward selection
    sel = R[(R["h1_roi"] >= 0.02) & (R["h1_t"] >= 2) & (R["h1_n"] >= 30)]
    print("\n=== WALK-FORWARD: cells with h1 roi>=2% & t>=2 (n=%d of %d cells with data)" % (len(sel), len(R)))
    print(sel[cols].to_string(index=False))
    if len(sel):
        w = sel[sel["h2_n"] > 0]
        print("holdout (h2) pooled mean roi of selected cells (unweighted): %.4f ; cells positive: %d / %d" % (w["h2_roi"].mean(), (w["h2_roi"] > 0).sum(), len(w)))
    # overall sanity: pooled calibration of all favourites
    c = calib(S[S["fav"]], "price", "win", [0.5, .6, .7, .8, .9, .95, .98, 1.0001], ["hor"], minn=100)
    print("\n=== sanity: pooled favourite calibration by horizon"); print(c.to_string(index=False))
