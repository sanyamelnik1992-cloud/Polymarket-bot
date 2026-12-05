import sys, json, time, glob, math, calendar, urllib.error
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/arb")
from lib import *
import numpy as np, pandas as pd
G = 0.55
nrfile = sorted(glob.glob(f"{OUT}/nr_*.pkl"))[-1]; evfile = sorted(glob.glob(f"{OUT}/events_*.json"))[-1]
df = pd.read_pickle(nrfile); evs = {e["slug"]: e for e in json.load(open(evfile))}
df["complete"] = (df.n == df.n_all) & df.s_mid.between(0.93, 1.07)
c = df[df.complete].copy(); c["gross_yes"] = 1 - c.s_ask; c["gross_no"] = c.s_bid - 1; c["edge"] = c[["yes_first", "no_first"]].max(axis=1)
print("FIRST SAMPLE: negRisk events with books", len(df), "complete (all legs open, sum mid .93-1.07)", len(c), " gross YES>0:", int((c.gross_yes > 0).sum()), " gross NO>0:", int((c.gross_no > 0).sum()), " NET>0:", int((c.edge > 0).sum()))
print("fee rate (max over legs) of complete sets:", c.rate.value_counts().to_dict())
print(c.sort_values("edge", ascending=False).head(12)[["slug", "n", "s_mid", "s_ask", "s_bid", "gross_yes", "gross_no", "yes_first", "no_first", "rate", "vol24", "end"]].round(4).to_string(), flush=True)
top = c[(c.n <= 16) & (c.vol24 > 1000)].sort_values("edge", ascending=False).head(8)
ser = {s: [] for s in top.slug}; t_end = time.time() + 300
while time.time() < t_end:
    for s in top.slug:
        legs = open_legs(evs[s]); bk = books([l["yes"] for l in legs], chunk=40)
        if len(bk) < len(legs): continue
        ys, yp, yf, _ = walk_yes_basket(legs, bk); ns, npf, nf, _ = walk_no_basket(legs, bk)
        sa = [bk[l["yes"]]["asks"][0][0] if bk[l["yes"]]["asks"] else None for l in legs]; sb = [bk[l["yes"]]["bids"][0][0] if bk[l["yes"]]["bids"] else 0 for l in legs]
        ser[s].append((time.time(), yf, nf, (1 - sum(sa)) if all(x is not None for x in sa) else None, sum(sb) - 1))
res = []
for s, v in ser.items():
    if not v: continue
    gy = [x[3] for x in v if x[3] is not None]; gn = [x[4] for x in v]
    res.append((s[:44], len(v), round(max([x[1] for x in v if x[1] is not None] or [-9]), 4), round(max([x[2] for x in v if x[2] is not None] or [-9]), 4), round(max(gy) if gy else -9, 4), round(max(gn), 4), sum(1 for x in v if (x[1] or -9) > 0 or (x[2] or -9) > 0)))
print("\nPOLL 300 s of the best complete sets: polls, max NET yes edge, max NET no edge, max GROSS yes, max GROSS no, polls with NET>0")
print(pd.DataFrame(res, columns=["event", "polls", "net_yes", "net_no", "gross_yes", "gross_no", "polls_net_pos"]).to_string(index=False), flush=True)
# ---- overdue unresolved: bond-like
now = time.time(); over = []
for e in evs.values():
    for m in e["markets"]:
        if m.get("closed") or not m.get("endDate"): continue
        t = calendar.timegm(time.strptime(m["endDate"][:19].replace("T", " "), "%Y-%m-%d %H:%M:%S"))
        if t < now - 3600 and m.get("acceptingOrders") is not False and m.get("enableOrderBook", True):
            try: toks = json.loads(m["clobTokenIds"]); yi = yes_idx(m)
            except Exception: continue
            over.append(dict(slug=e["slug"][:46], q=(m.get("question") or "")[:58], yes=toks[yi], age_h=(now - t) / 3600, rate=(m.get("feeSchedule") or {}).get("rate") or 0, v24=fl(m.get("volume24hr")) or 0, uma=m.get("umaResolutionStatus")))
print("\noverdue unresolved markets (end passed >1h, still trading):", len(over), " by uma status:", pd.Series([o["uma"] for o in over]).value_counts(dropna=False).to_dict())
bk = books([o["yes"] for o in over], chunk=40); rows = []
for o in over:
    b = bk.get(o["yes"])
    if not b: continue
    ya = b["asks"][0] if b["asks"] else None; yb = b["bids"][0] if b["bids"] else None
    for side, ask in (("YES", ya), ("NO", (round(1 - yb[0], 4), yb[1]) if yb else None)):
        if ask and 0.90 <= ask[0] < 0.9995: rows.append(dict(o, side=side, ask=ask[0], size=ask[1], usd=ask[0] * ask[1]))
O = pd.DataFrame(rows)
if len(O):
    O["b"] = pd.cut(O.ask, [0.90, 0.95, 0.97, 0.98, 0.99, 0.995, 1.0], right=False)
    print(O.groupby("b", observed=True).agg(n=("ask", "size"), usd=("usd", "sum"), med_age_h=("age_h", "median"), med_usd=("usd", "median")).round(1).to_string())
    print(O.sort_values("usd", ascending=False).head(14)[["slug", "q", "side", "ask", "size", "usd", "age_h", "uma"]].round(3).to_string(), flush=True)
    O.to_pickle(f"{OUT}/overdue_bonds.pkl")
# ---- rewards: CLOB reward-market census + conservative share estimate for best candidates
pool = []; cur = ""
for _ in range(8):
    url = f"{CLOB}/rewards/markets/multi?order_by=rate_per_day&position=DESC&page_size=500" + (f"&next_cursor={cur}" if cur else "")
    try: d = http(url, gap=G)
    except Exception as ex: print("rewards list err", ex); break
    data = d.get("data", []) if isinstance(d, dict) else d
    if not data: break
    pool += data; cur = d.get("next_cursor") if isinstance(d, dict) else None
    if not cur or cur == "LTE=": break
print("\nCLOB reward markets:", len(pool)); 
if pool:
    print("keys", sorted(pool[0].keys())); print(json.dumps(pool[0])[:600])
    def rate_of(x): return sum(float(c_.get("rate_per_day") or c_.get("rewards_daily_rate") or 0) for c_ in (x.get("rewards_config") or x.get("rewards") or []))
    rt = np.array([rate_of(x) for x in pool]); print("total pool $/day %.0f" % rt.sum(), " markets with pool>0:", int((rt > 0).sum()), " >= $10/day:", int((rt >= 10).sum()), " >= $100/day:", int((rt >= 100).sum()), " quantiles of pool>0:", np.quantile(rt[rt > 0], [.5, .9, .99]).round(1) if (rt > 0).any() else None)
rows = []
for e in evs.values():
    for m in e["markets"]:
        if m.get("closed") or m.get("acceptingOrders") is False: continue
        rate = sum(float(c_.get("rewardsDailyRate") or 0) for c_ in (m.get("clobRewards") or []))
        try: toks = json.loads(m["clobTokenIds"]); yi = yes_idx(m)
        except Exception: continue
        rows.append(dict(ev=e["slug"], q=(m.get("question") or "")[:56], rate=rate, minsz=fl(m.get("rewardsMinSize")), maxsp=fl(m.get("rewardsMaxSpread")), liq=fl(m.get("liquidityClob")) or fl(m.get("liquidityNum")) or 0, v24=fl(m.get("volume24hr")) or 0,
                         bid=fl(m.get("bestBid")), ask=fl(m.get("bestAsk")), end=m.get("endDate"), hold=bool(m.get("holdingRewardsEnabled")), yes=toks[yi], fee=(m.get("feeSchedule") or {}).get("rate") or 0, tags=",".join(e["tags"][:2])))
R = pd.DataFrame(rows)
print("sample markets", len(R), "with pool", int((R.rate > 0).sum()), "sample pool $/day %.0f" % R.rate.sum(), "holdingRewardsEnabled:", int(R.hold.sum()))
C = R[(R.rate > 0) & R.bid.notna() & R.ask.notna()].copy(); C["mid"] = (C.bid + C.ask) / 2
C = C[(C.mid > 0.12) & (C.mid < 0.88) & (C.minsz.fillna(1e9) <= 200)]; C["dens"] = C.rate / (C.liq + 50)
cand = pd.concat([C.sort_values("dens", ascending=False).head(50), C.sort_values("rate", ascending=False).head(30)]).drop_duplicates("yes")
bk = books(list(cand.yes), chunk=40); out = []
for _, r in cand.iterrows():
    b = bk.get(r.yes)
    if not b or not b["bids"] or not b["asks"]: continue
    mid = (b["bids"][0][0] + b["asks"][0][0]) / 2; v = (r.maxsp or 3) / 100.0
    qb = sum(((v - (mid - p)) / v) ** 2 * s for p, s in b["bids"] if 0 <= mid - p <= v); qa = sum(((v - (p - mid)) / v) ** 2 * s for p, s in b["asks"] if 0 <= p - mid <= v)
    others = min(qb, qa); S = 100.0; d = 0.005; w = ((v - d) / v) ** 2 if v > d else 0; ours = w * S
    if S < (r.minsz or 0): continue
    share = ours / (ours + others) if ours + others > 0 else 0
    out.append(dict(q=r.q, tags=r.tags, rate=r.rate, minsz=r.minsz, maxsp_c=r.maxsp, mid=round(mid, 3), liq=round(r.liq), v24=round(r.v24), others_Q=round(others), share=round(share, 3), usd_day_per100=round(share * r.rate, 2), fee=r.fee, end=(r.end or "")[:10]))
Ocand = pd.DataFrame(out).sort_values("usd_day_per100", ascending=False); Ocand.to_pickle(f"{OUT}/rewards_candidates.pkl")
print("\nbest estimated $/day per $100 (100 shares both sides 0.5c from mid; share vs min(sum bid Q, sum ask Q) of everyone resting inside max spread)")
print(Ocand.head(20).to_string(index=False))
print("n", len(Ocand), "median $/day/$100 %.3f" % Ocand.usd_day_per100.median(), ">=0.30:", int((Ocand.usd_day_per100 >= .3).sum()), ">=1.0:", int((Ocand.usd_day_per100 >= 1).sum()), flush=True)
print("DONE")
