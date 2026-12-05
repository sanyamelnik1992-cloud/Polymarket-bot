import sys, json, math, collections, re, datetime as dt, os, pickle
import numpy as np, pandas as pd
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import BASE
from analysis import parse_ts, cat_of, HOR, BYDATE, cluster_mean, calib, load, sides
D = BASE + "/data"; LG = BASE + "/logs"
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 600)
RATE = {"sports_fees_v3": .05, "politics_elections_fees": .05, "tech_fees": .05, "culture_fees": .01, "politics_fees": .01, "crypto_fees_v2": .01, "zero_fees": 0.0}
HOR2 = list(HOR) + [("3h", 10800), ("1h", 3600), ("g1h", -3600), ("g2h", -7200), ("g3h", -10800)]
SUBS = ["nba","nfl","mlb","nhl","soccer","tennis","counter-strike-2","league-of-legends","dota-2","valorant","esports","ncaa","ufc","cricket","golf","f1","rugby","boxing","mma",
        "mention-markets","multi-strikes","pop-culture","movies","big-tech","tech","ai","trump","elections","geopolitics","world","economy","stocks","equities","hit-price","neg-risk"]
def build2(mk, pr):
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
        rate = 0.0 if not m.get("feesEnabled") else RATE.get(m.get("feeType"), 0.05)
        sub = next((x for x in SUBS if x in tags), "")
        for hn, hs in HOR2:
            if hs < 0 and cat != "sports": continue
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
            rows.append(dict(id=mid, ev=str(m["ev"]["id"]), cat=cat, sub=sub, yn=yn, hor=hn, hs=hs, T=T, p0=float(price), y0=y0, lock=(ts_a - t) / 86400.0,
                             vol=m.get("volumeNum"), q=m.get("question") or "", smt=m.get("sportsMarketType"), nr=bool(m.get("negRisk")), src=src, rate=rate))
    return pd.DataFrame(rows)
def cell2(g, slip, fee=True):
    cost = g["price"] + slip + (g["rate"] * g["price"] * (1 - g["price"]) if fee else 0.0)
    ok = (cost <= 0.995).values
    g = g[ok]; cost = cost[ok]
    if len(g) < 5: return None
    r = (g["win"] / cost - 1).values
    mu, se = cluster_mean(r, g["ev"].values)
    pv = (g["price"] * (1 - g["price"])).sum()
    zcal = (g["win"].sum() - g["price"].sum()) / math.sqrt(pv) if pv > 0 else np.nan
    return dict(n=len(g), nev=g["ev"].nunique(), roi=mu, se=se, t=(mu / se if se > 0 else np.nan), win=g["win"].mean(), price=g["price"].mean(), lock=g["lock"].mean(),
                loss=int((1 - g["win"]).sum()), zcal=zcal, cost=float(cost.mean()))
def calslope(d, nboot=150, seed=1):
    # d: one row per market: price (YES or favourite), win; slope of logit(win prob) on logit(price)
    d = d[(d["price"] > 0.02) & (d["price"] < 0.98)]
    if len(d) < 80: return None
    x = np.log(d["price"].values / (1 - d["price"].values)); y = d["win"].values.astype(float); ev = d["ev"].values
    def fit(x, y):
        b = np.array([0.0, 1.0])
        for _ in range(25):
            z = b[0] + b[1] * x; pz = 1 / (1 + np.exp(-z)); w = pz * (1 - pz) + 1e-9
            X = np.vstack([np.ones_like(x), x]).T
            H = X.T @ (X * w[:, None]); gr = X.T @ (y - pz)
            try: b = b + np.linalg.solve(H + 1e-9 * np.eye(2), gr)
            except Exception: break
        return b
    b = fit(x, y)
    ue = pd.unique(ev); idx = {e: np.where(ev == e)[0] for e in ue}
    rng = np.random.default_rng(seed); bs = []
    for _ in range(nboot):
        pick = rng.choice(len(ue), len(ue), replace=True)
        ii = np.concatenate([idx[ue[k]] for k in pick]); bs.append(fit(x[ii], y[ii])[1])
    return dict(n=len(d), nev=len(ue), a=b[0], slope=b[1], se=float(np.std(bs)))
def main():
    mk, pr = load(); df = build2(mk, pr)
    print("markets with prices:", len(pr), "loaded", len(mk), "rows(market x horizon):", len(df)); sys.stdout.flush()
    pop = json.load(open(D + "/population_by_cat.json")) if os.path.exists(D + "/population_by_cat.json") else {}
    samp = df.groupby("cat")["id"].nunique()
    scale = {c: (pop.get(c, 0) / samp[c] if samp[c] else 0) for c in samp.index}
    span_days = (df["T"].max() - df["T"].min()) / 86400.0
    print("population (valid resolved vol>=5k) by cat:", pop, "| sampled:", samp.to_dict(), "| span days %.0f" % span_days)
    print(df.pivot_table(index="cat", columns="hor", values="id", aggfunc="nunique").reindex(columns=[h for h, _ in HOR2]).to_string())
    tmed = df["T"].median(); print("median T", dt.datetime.fromtimestamp(tmed, dt.timezone.utc).date(), "range", dt.datetime.fromtimestamp(df["T"].min(), dt.timezone.utc).date(), "..", dt.datetime.fromtimestamp(df["T"].max(), dt.timezone.utc).date())
    df.to_pickle(D + "/df.pkl")
    yn = df[df["yn"]].copy(); yn["price"] = yn["p0"]; yn["win"] = yn["y0"]
    bins = [0, .02, .05, .10, .20, .35, .5, .65, .8, .9, .95, .98, 1.0001]
    for h in ["30d", "7d", "1d"]:
        c = calib(yn[yn["hor"] == h], "price", "win", bins, ["cat"], minn=60)
        print("\n=== YES-price calibration, Yes/No markets, H=%s (exc_pp = realised YES freq - YES price; se clustered by event)" % h)
        print(c.to_string(index=False))
    S0 = sides(df[~df["yn"]]); fav = S0[S0["price"] >= 0.5].copy(); fb = [0.5, .6, .7, .8, .9, .95, .98, 1.0001]
    for h in ["1d", "6h"]:
        c = calib(fav[fav["hor"] == h], "price", "win", fb, ["cat"], minn=60)
        print("\n=== FAVOURITE calibration, non-Yes/No (two-team etc.) markets, H=%s" % h); print(c.to_string(index=False))
    for h in ["g1h", "g2h", "g3h"]:
        c = calib(S0[(S0["hor"] == h) & (S0["price"] >= 0.5)], "price", "win", [0.5, .65, .8, .9, .95, .98, 1.0001], ["cat"], minn=40)
        print("\n=== sports IN-GAME favourite calibration (two-way markets), %s after scheduled start" % h); print(c.to_string(index=False))
    c = calib(fav[(fav["hor"] == "6h") & (fav["cat"] == "sports")], "price", "win", [0.5, .65, .8, .9, 1.0001], ["sub"], minn=60)
    print("\n=== sports two-way favourite 6h by sub-sport"); print(c.to_string(index=False))
    S = sides(df); S["fav"] = S["price"] >= 0.5; S["bydate"] = S["q"].str.contains(BYDATE)
    S["scale"] = S["cat"].map(scale).fillna(0)
    fbins = [(0.5, .65), (.65, .8), (.8, .9), (.9, .95), (.95, .98), (.98, .995)]
    nonsp = ["politics_world", "culture_other", "economy_finance", "crypto_price"]
    cells = []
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
    for h in ["g1h", "g2h", "g3h"]:
        for (lo, hi) in fbins[2:]:
            m = (S["hor"] == h) & (S["price"] >= lo) & (S["price"] < hi) & S["fav"] & (S["cat"] == "sports")
            cells.append(("F3ingame", "sports", h, lo, hi, m))
    lbins = [(0.02, .10), (.10, .20), (.20, .35), (.35, .5)]
    for cat in ["sports", "ALLNONSPORTS"]:
        for h in ["7d", "1d", "6h"]:
            for (lo, hi) in lbins:
                m = (S["hor"] == h) & (S["price"] >= lo) & (S["price"] < hi) & ~S["fav"]
                m &= (S["cat"] == cat) if cat != "ALLNONSPORTS" else S["cat"].isin(nonsp)
                cells.append(("F4longshot", cat, h, lo, hi, m))
    print("\nNumber of pre-specified rule cells (F1 favourites + F2 NO-on-by-date):", len(cells))
    res = []
    for fam, cat, h, lo, hi, m in cells:
        g = S[m]
        if len(g) < 30: continue
        row = dict(fam=fam, cat=cat, h=h, lo=lo, hi=hi)
        for sl in (0.005, 0.01, 0.02):
            r = cell2(g, sl)
            if r is None: continue
            k = int(sl * 100)
            row.update({"n": r["n"], "nev": r["nev"], "price": r["price"], "win": r["win"], "lock": r["lock"], f"roi{k}": r["roi"], f"t{k}": r["t"]})
            if k == 1: row.update({"loss": r["loss"], "zcal": r["zcal"], "exc_pp": 100 * (r["win"] - r["price"]), "cost": r["cost"]})
        g1 = g[g["T"] < tmed]; g2 = g[g["T"] >= tmed]
        for nm, gg in (("h1", g1), ("h2", g2)):
            r = cell2(gg, 0.01)
            row[f"{nm}_n"] = r["n"] if r else 0; row[f"{nm}_roi"] = r["roi"] if r else np.nan; row[f"{nm}_t"] = r["t"] if r else np.nan
        opp = g["scale"].sum() / span_days if span_days > 0 else np.nan
        row["opp_day"] = opp
        if "roi1" in row and row.get("lock", 0) > 0:
            row["usd_day354"] = min(opp * 20 * row["roi1"], 354 * row["roi1"] / row["lock"])
        res.append(row)
    R = pd.DataFrame(res); R.to_csv(LG + "/rule_grid.csv", index=False); R = R.round(4)
    cols = ["fam", "cat", "h", "lo", "hi", "n", "nev", "price", "win", "loss", "exc_pp", "zcal", "lock", "roi0", "roi1", "t1", "roi2", "t2", "h1_n", "h1_roi", "h1_t", "h2_n", "h2_roi", "h2_t", "opp_day", "usd_day354"]
    cols = [c for c in cols if c in R.columns]
    print("\n(roi = return per $ staked, hold to resolution, after fee; roi0/1/2 = extra slippage 0.5/1/2 c; t clustered by event)")
    print("=== top 25 cells by t at 1c slippage (nev >= 25)")
    print(R[R["nev"] >= 25].sort_values("t1", ascending=False).head(25)[cols].to_string(index=False))
    print("\n=== bottom 8 cells")
    print(R[R["nev"] >= 25].sort_values("t1").head(8)[cols].to_string(index=False))
    sel = R[(R["h1_roi"] >= 0.02) & (R["h1_t"] >= 2) & (R["h1_n"] >= 30)]
    print("\n=== WALK-FORWARD: cells with first-half roi>=2%% & t>=2 & n>=30: %d of %d cells with data" % (len(sel), len(R)))
    print(sel[cols].to_string(index=False))
    if len(sel):
        w = sel[sel["h2_n"] > 0]
        print("holdout (second half) mean roi of selected cells: %.4f ; positive cells: %d / %d" % (w["h2_roi"].mean(), (w["h2_roi"] > 0).sum(), len(w)))
    c = calib(S[S["fav"]], "price", "win", [0.5, .6, .7, .8, .9, .95, .98, 1.0001], ["hor"], minn=100)
    print("\n=== sanity: pooled favourite calibration by horizon (all categories)"); print(c.to_string(index=False))
    print("\n=== calibration SLOPE beta (logit(win) = a + beta*logit(price)); beta>1: favourites win more than priced (longshots overpriced); beta<1: reverse. se by event bootstrap")
    rowsb = []
    base_all = df.copy(); base_all["price"] = base_all["p0"]; base_all["win"] = base_all["y0"]
    for cat in ["sports", "politics_world", "culture_other", "economy_finance", "crypto_price", "finance_updown", "weather"]:
        for h in ["90d", "30d", "7d", "1d", "6h"]:
            d = base_all[(base_all["cat"] == cat) & (base_all["hor"] == h)]
            r = calslope(d)
            if r: rowsb.append(dict(cat=cat, h=h, **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}))
    print(pd.DataFrame(rowsb).to_string(index=False))
    # special slices
    print("\n=== special slices (1c slippage + fee)")
    def show(name, m):
        g = S[m]
        r = cell2(g, 0.01) if len(g) >= 10 else None
        if r: print("%-52s n=%5d nev=%5d price=%.3f win=%.3f roi=%+.3f se=%.3f t=%+.2f lock=%.1fd losses=%d" % (name, r["n"], r["nev"], r["price"], r["win"], r["roi"], r["se"], r["t"], r["lock"], int((1 - g["win"]).sum())))
        else: print("%-52s n=%d (too few)" % (name, len(g)))
    for sub in ["soccer", "tennis", "esports", "counter-strike-2", "league-of-legends", "dota-2", "valorant", "nba", "ncaa", "mlb", "nhl", "cricket"]:
        for h in ["6h"]:
            show("fav 0.6-0.9, sports/%s, %s" % (sub, h), (S["cat"] == "sports") & (S["sub"] == sub) & (S["hor"] == h) & S["fav"] & (S["price"] >= .6) & (S["price"] < .9) & ~S["yn"])
    for h in ["90d", "30d", "7d", "1d", "6h", "3h", "1h"]:
        show("NO on mention-markets (NO price .5-.95), %s" % h, (S["sub"] == "mention-markets") & (S["hor"] == h) & (S["side"] == 1) & S["yn"] & (S["price"] >= .5) & (S["price"] < .95))
        show("NO on neg-risk longshot YES .02-.10, %s" % h, S["nr"] & S["yn"] & (S["hor"] == h) & (S["side"] == 1) & (S["price"] > .90) & (S["price"] <= .98) & (S["cat"] != "sports") & (S["cat"] != "weather"))
        show("bond >=.95 non-sport/non-weather, %s" % h, (S["hor"] == h) & S["fav"] & (S["price"] >= .95) & (S["price"] < .995) & ~S["cat"].isin(["sports", "weather"]))
        show("bond >=.95 sports, %s" % h, (S["hor"] == h) & S["fav"] & (S["price"] >= .95) & (S["price"] < .995) & (S["cat"] == "sports"))
        show("weather fav .8-.98, %s" % h, (S["hor"] == h) & S["fav"] & (S["price"] >= .8) & (S["price"] < .98) & (S["cat"] == "weather"))
        show("finance_updown fav .6-.98, %s" % h, (S["hor"] == h) & S["fav"] & (S["price"] >= .6) & (S["price"] < .98) & (S["cat"] == "finance_updown"))
        show("crypto_price fav .9-.98, %s" % h, (S["hor"] == h) & S["fav"] & (S["price"] >= .9) & (S["price"] < .98) & (S["cat"] == "crypto_price"))
if __name__ == "__main__":
    main()
