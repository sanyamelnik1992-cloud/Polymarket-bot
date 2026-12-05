import sys, json, time, glob, math
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/arb")
from lib import *
import numpy as np, pandas as pd
GAP = 0.4
nrfile = sorted(glob.glob(f"{OUT}/nr_*.pkl"))[-1]; evfile = sorted(glob.glob(f"{OUT}/events_*.json"))[-1]
df = pd.read_pickle(nrfile); evs = {e["slug"]: e for e in json.load(open(evfile))}
df["edge"] = df[["yes_first", "no_first"]].max(axis=1)
sel = df.sort_values("edge", ascending=False).head(14)
print("polling events:", list(zip(sel.slug.str[:38], sel.edge.round(4))))
lad = []
lf = sorted(glob.glob(f"{OUT}/ladder_cands_*.json"))
if lf:
    lad = json.load(open(lf[-1]))[:10]
DUR = int(sys.argv[1]) if len(sys.argv) > 1 else 360
t_end = time.time() + DUR
series = {s: [] for s in sel.slug}; lser = {i: [] for i in range(len(lad))}
while time.time() < t_end:
    now = time.time()
    for s in sel.slug:
        e = evs[s]; legs = open_legs(e)
        bk = books([l["yes"] for l in legs])
        if len(bk) < len(legs): continue
        ys, yp, yf, _ = walk_yes_basket(legs, bk); ns, npf, nf, _ = walk_no_basket(legs, bk)
        series[s].append((time.time(), yf, nf, yp, npf, ys, ns))
    if lad:
        bk = books([x for c in lad for x in (c[2], c[3])])
        for i, c in enumerate(lad):
            bl, bh = bk.get(c[2]), bk.get(c[3])
            if bl and bh and bl["bids"] and bh["asks"]:
                lser[i].append((time.time(), bl["bids"][0][0] - bh["asks"][0][0]))
print("polls per event:", {s[:25]: len(v) for s, v in list(series.items())[:5]})
def runs(ts, flags):
    best = 0; cur = None
    for t, f in zip(ts, flags):
        if f:
            cur = t if cur is None else cur; best = max(best, t - cur)
        else: cur = None
    return best
res = []
for s, v in series.items():
    if len(v) < 3: continue
    ts = [x[0] for x in v]; yf = [x[1] if x[1] is not None else -9 for x in v]; nf = [x[2] if x[2] is not None else -9 for x in v]
    pos = [(a > 0 or b > 0) for a, b in zip(yf, nf)]
    res.append((s[:40], len(v), round(max(yf), 4), round(max(nf), 4), sum(pos), round(runs(ts, pos), 0), round(max(x[3] for x in v), 2), round(max(x[4] for x in v), 2), round(float(np.median([max(a, b) for a, b in zip(yf, nf)])), 4)))
print(pd.DataFrame(res, columns=["event", "polls", "max_yes_edge", "max_no_edge", "polls_pos", "longest_run_s", "max_yes_$", "max_no_$", "median_edge"]).to_string(index=False))
lr = []
for i, v in lser.items():
    if len(v) < 3: continue
    g = [x[1] for x in v]; lr.append((lad[i][0], lad[i][1][:36], len(v), round(max(g), 4), round(float(np.median(g)), 4), sum(1 for x in g if x > 0.003)))
print("ladder pairs (bid_lo - ask_hi gross; >0.003 = violation):"); print(pd.DataFrame(lr, columns=["kind", "event", "polls", "max_gross", "median_gross", "polls>0.3c"]).to_string(index=False))
# ---------- rewards census (offline from events file) + books for the best candidates
rows = []
for e in evs.values():
    for m in e["markets"]:
        if m.get("closed") or m.get("acceptingOrders") is False: continue
        cr = m.get("clobRewards") or []
        rate = sum(float(c.get("rewardsDailyRate") or 0) for c in cr)
        hold = bool(m.get("holdingRewardsEnabled"))
        try:
            toks = json.loads(m["clobTokenIds"]); yi = yes_idx(m)
        except Exception: continue
        rows.append(dict(ev=e["slug"], q=(m.get("question") or "")[:60], rate=rate, minsz=fl(m.get("rewardsMinSize")), maxsp=fl(m.get("rewardsMaxSpread")), liq=fl(m.get("liquidityClob")) or fl(m.get("liquidityNum")) or 0,
                         v24=fl(m.get("volume24hr")) or 0, bid=fl(m.get("bestBid")), ask=fl(m.get("bestAsk")), end=m.get("endDate"), hold=hold, yes=toks[yi], fee=(m.get("feeSchedule") or {}).get("rate") or 0, tags=",".join(e["tags"][:2])))
R = pd.DataFrame(rows); print("\nopen markets:", len(R), " with liquidity-reward pool:", int((R.rate > 0).sum()), " total pool $/day: %.0f" % R.rate.sum(), " holdingRewardsEnabled:", int(R.hold.sum()))
print("pool per market quantiles:", R[R.rate > 0].rate.quantile([.1, .5, .9, .99]).round(1).to_dict())
print("holding-rewards markets sample:", R[R.hold].sort_values("v24", ascending=False).head(8)[["ev", "q", "v24", "rate"]].to_string(index=False)[:1500])
C = R[(R.rate > 0) & R.bid.notna() & R.ask.notna()].copy()
C["mid"] = (C.bid + C.ask) / 2; C = C[(C.mid > 0.12) & (C.mid < 0.88) & (C.minsz.fillna(1e9) <= 200)]
C["dens"] = C.rate / (C.liq + 50)
cand = pd.concat([C.sort_values("dens", ascending=False).head(60), C.sort_values("rate", ascending=False).head(40)]).drop_duplicates("yes")
bk = books(list(cand.yes))
def qscore(book, mid, v, ours_d=None):
    qb = sum(((v - (mid - p)) / v) ** 2 * s for p, s in book["bids"] if 0 <= mid - p <= v)
    qa = sum(((v - (p - mid)) / v) ** 2 * s for p, s in book["asks"] if 0 <= p - mid <= v)
    return qb, qa
out = []
for _, r in cand.iterrows():
    b = bk.get(r.yes)
    if not b or not b["bids"] or not b["asks"]: continue
    mid = (b["bids"][0][0] + b["asks"][0][0]) / 2; v = (r.maxsp or 3) / 100.0
    qb, qa = qscore(b, mid, v)
    others = min(qb, qa)
    S = 100.0   # $100 capital -> ~100 shares each side
    d = 0.005
    w = ((v - d) / v) ** 2 if v > d else 0
    ours = w * S
    if S < (r.minsz or 0): continue
    share = ours / (ours + others) if (ours + others) > 0 else 0
    out.append(dict(q=r.q[:48], tags=r.tags, rate=r.rate, minsz=r.minsz, maxsp_c=r.maxsp, mid=round(mid, 3), liq=round(r.liq), v24=round(r.v24), others_Q=round(others), share=round(share, 3), usd_day_per100=round(share * r.rate, 2), fee=r.fee, end=(r.end or "")[:10]))
O = pd.DataFrame(out).sort_values("usd_day_per100", ascending=False)
O.to_pickle(f"{OUT}/rewards_candidates.pkl")
print("\nbest $/day per $100 (conservative share vs the sum of everyone resting inside max spread; 100 shares both sides at 0.5c from mid):")
print(O.head(22).to_string(index=False))
print("n candidates", len(O), " median $/day/$100 = %.3f" % O.usd_day_per100.median(), " >= $0.30 :", int((O.usd_day_per100 >= .3).sum()), " >= $1:", int((O.usd_day_per100 >= 1).sum()))
