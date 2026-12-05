import sys, json, time, re, datetime as dt
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/arb")
from lib import *
import numpy as np
stamp = time.strftime("%Y%m%d_%H%M", time.gmtime())
evs = fetch_events(f"{OUT}/events_{stamp}.json")
now = time.time()
print("events", len(evs), "markets", sum(len(e["markets"]) for e in evs))
# --- fee schedule census
rates = {}
for e in evs:
    for m in e["markets"]:
        fs = m.get("feeSchedule")
        r = (fs or {}).get("rate") if fs else 0
        rates.setdefault(r, []).append((e["tags"][:3], m.get("question", "")[:50]))
print("feeSchedule rate census:", {str(k): len(v) for k, v in rates.items()})
for k, v in rates.items():
    if k: print("  rate", k, "example", v[0], "feeSchedule sample", next(m.get("feeSchedule") for e in evs for m in e["markets"] if (m.get("feeSchedule") or {}).get("rate") == k))
# --- (a) negRisk partitions
nr = [e for e in evs if e.get("negRisk")]
print("negRisk events", len(nr), " with >=3 open legs:", sum(1 for e in nr if len(open_legs(e)) >= 3))
tok_all = []
for e in nr:
    for lg in open_legs(e): tok_all.append(lg["yes"])
print("tokens to fetch", len(tok_all)); t0 = time.time()
bk = books(tok_all)
print("books fetched", len(bk), "in %.0fs" % (time.time() - t0))
rows = []
for e in nr:
    legs = open_legs(e)
    if len(legs) < 2: continue
    n_all = len(e["markets"])
    bs = [bk.get(l["yes"]) for l in legs]
    if any(b is None for b in bs): continue
    asks = [b["asks"][0][0] if b["asks"] else None for b in bs]
    bids = [b["bids"][0][0] if b["bids"] else 0.0 for b in bs]
    mids = [fl(l["m"].get("outcomePrices") and json.loads(l["m"]["outcomePrices"])[yes_idx(l["m"])]) for l in legs]
    s_mid = sum(x for x in mids if x is not None)
    s_ask = sum(asks) if all(a is not None for a in asks) else None
    s_bid = sum(bids)
    ys, yp, yfirst, ycap = walk_yes_basket(legs, bk)
    ns, np_, nfirst, ncap = walk_no_basket(legs, bk)
    rows.append(dict(slug=e["slug"], n=len(legs), n_all=n_all, aug=e.get("negRiskAugmented"), s_mid=s_mid, s_ask=s_ask, s_bid=s_bid,
                     yes_sets=ys, yes_profit=yp, yes_first=yfirst, yes_cap=ycap, no_sets=ns, no_profit=np_, no_first=nfirst, no_cap=ncap,
                     vol24=e.get("volume24hr"), end=e.get("endDate"), rate=max(l["rate"] for l in legs)))
print("negRisk events with books:", len(rows))
import pandas as pd
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30); pd.set_option("display.max_colwidth", 48)
df = pd.DataFrame(rows); df.to_pickle(f"{OUT}/nr_{stamp}.pkl")
print("\n== s_ask distribution (events where every leg has an ask):")
d2 = df[df.s_ask.notna()]
print(d2.s_ask.describe(percentiles=[.01, .05, .25, .5, .75]).round(3).to_dict())
print("== s_bid distribution:"); print(df.s_bid.describe(percentiles=[.5, .75, .95, .99]).round(3).to_dict())
print("\nYES-basket (buy all YES) net-of-fee positive edge at top of book:", int((df.yes_first.fillna(-9) > 0).sum()), " total depth profit $%.2f" % df.yes_profit.sum())
print("NO-basket (buy all NO / sell all YES) net edge>0:", int((df.no_first.fillna(-9) > 0).sum()), " total depth profit $%.2f" % df.no_profit.sum())
cols = ["slug", "n", "n_all", "aug", "s_mid", "s_ask", "s_bid", "yes_first", "yes_sets", "yes_profit", "no_first", "no_sets", "no_profit", "vol24", "end"]
print("\nTOP by YES-first edge:"); print(df.sort_values("yes_first", ascending=False)[cols].head(12).round(4).to_string())
print("\nTOP by NO-first edge:"); print(df.sort_values("no_first", ascending=False)[cols].head(12).round(4).to_string())
print("\nTOP by depth profit (either):"); df["best_profit"] = df[["yes_profit", "no_profit"]].max(axis=1); print(df.sort_values("best_profit", ascending=False)[cols + ["best_profit"]].head(10).round(3).to_string())
# --- ladders (date / strike) in non-negRisk multi-market events, Gamma prices first pass
def parse_strike(t):
    t = (t or "").replace("$", "").replace(",", "")
    m = re.search(r"[-+]?\d+\.?\d*", t)
    if not m: return None
    v = float(m.group(0))
    if re.search(r"\d\s*[kK]\b", t): v *= 1000
    if re.search(r"\d\s*[mM]\b", t): v *= 1e6
    if re.search(r"\d\s*[bB]\b", t): v *= 1e9
    return v
cand = []
for e in evs:
    if e.get("negRisk"): continue
    legs = open_legs(e)
    if len(legs) < 2: continue
    title = (e["title"] or "").lower()
    ends = {l["m"].get("endDate") for l in legs}
    # date ladder
    if len(ends) == len(legs) and re.search(r"\bby\b|\bbefore\b|\bin 202", title):
        s = sorted(legs, key=lambda l: l["m"]["endDate"] or "")
        for i in range(len(s)):
            for j in range(i + 1, len(s)):
                lo, hi = s[i], s[j]   # P(lo) <= P(hi)  -> buy hi yes at ask, sell lo yes at bid  (buy lo NO)
                a, b = fl(hi["m"].get("bestAsk")), fl(lo["m"].get("bestBid"))
                if a and b and b - a > 0.003: cand.append(("date", e["slug"], lo, hi, b - a))
    # strike ladder
    ups, downs = [], []
    for l in legs:
        g = l["m"].get("groupItemTitle") or ""; q = (l["m"].get("question") or "").lower()
        k = parse_strike(g) if g else None
        if k is None: continue
        if "↓" in g or re.search(r"\bdip\b|\bbelow\b|\bunder\b|\(low\)", q): downs.append((k, l))
        elif "↑" in g or re.search(r"\babove\b|\bhit\b|\breach\b|\bexceed|\(high\)|\bat least\b|\bover\b", q): ups.append((k, l))
    for grp, inc in ((ups, False), (downs, True)):
        grp.sort(key=lambda x: x[0])
        for i in range(len(grp)):
            for j in range(i + 1, len(grp)):
                (k1, l1), (k2, l2) = grp[i], grp[j]
                must_ge, must_le = (l2, l1) if inc else (l1, l2)
                a, b = fl(must_ge["m"].get("bestAsk")), fl(must_le["m"].get("bestBid"))
                if a and b and b - a > 0.003: cand.append(("strike", e["slug"], must_le, must_ge, b - a))
print("\nladder first-pass candidates (Gamma best prices, gross violation > 0.3c):", len(cand))
byev = {}
for c in cand: byev.setdefault(c[1], []).append(c)
print("events:", len(byev))
# verify top 60 by gross
cand.sort(key=lambda c: -c[4]); sel = cand[:60]
vt = set()
for c in sel: vt.add(c[2]["yes"]); vt.add(c[3]["yes"])
vb = books(vt)
ver = []
for kind, slug, lo, hi, g in sel:
    bl, bh = vb.get(lo["yes"]), vb.get(hi["yes"])
    if not bl or not bh or not bl["bids"] or not bh["asks"]: continue
    # one pair: buy YES(hi) at ask, buy NO(lo) at 1-bid(lo)
    qty = 0; prof = 0
    la = [list(x) for x in bh["asks"]]; lb = [list(x) for x in bl["bids"]]
    ia = ib = 0
    while ia < len(la) and ib < len(lb):
        a, b = la[ia][0], lb[ib][0]
        cost = a + fee(a, hi["rate"]) + (1 - b) + fee(1 - b, lo["rate"])
        if 1 - cost <= 0: break
        q = min(la[ia][1], lb[ib][1]); qty += q; prof += q * (1 - cost)
        la[ia][1] -= q; lb[ib][1] -= q
        if la[ia][1] <= 1e-9: ia += 1
        if lb[ib][1] <= 1e-9: ib += 1
    ver.append((kind, slug, lo["m"]["question"][:45], hi["m"]["question"][:45], round(g, 4), round(bl["bids"][0][0] - bh["asks"][0][0], 4), round(qty, 1), round(prof, 2)))
print("verified on live books (top 60 gross):", len(ver), " with positive net profit:", sum(1 for v in ver if v[7] > 0), " total $%.2f" % sum(v[7] for v in ver))
for v in sorted(ver, key=lambda v: -v[7])[:15]: print(v)
json.dump([(c[0], c[1], c[2]["yes"], c[3]["yes"], c[4]) for c in cand[:200]], open(f"{OUT}/ladder_cands_{stamp}.json", "w"))
# --- overdue unresolved (bond-like)
over = []
for e in evs:
    for m in e["markets"]:
        if m.get("closed"): continue
        ed = m.get("endDate")
        if not ed: continue
        try:
            t = dt.datetime.fromisoformat(ed.replace("Z", "+00:00")).timestamp()
        except Exception:
            continue
        if t < now - 3600:
            op = fl(m.get("bestAsk")); ob = fl(m.get("bestBid"))
            over.append((e["slug"][:40], (m.get("question") or "")[:50], round((now - t) / 3600, 1), ob, op, fl(m.get("volume24hr")), m.get("umaResolutionStatus")))
print("\noverdue (endDate passed >1h ago) but still open markets:", len(over))
import collections
print("by YES best bid bucket:", collections.Counter(("0.95-1" if (o[3] or 0) >= .95 else "0.05-.95" if (o[3] or 0) >= .05 else "<0.05") for o in over))
