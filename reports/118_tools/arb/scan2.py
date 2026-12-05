import sys, json, time, re, os, glob, urllib.error
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/arb")
from lib import *
import pandas as pd, numpy as np
G = 0.5
stamp = time.strftime("%Y%m%d_%H%M", time.gmtime())
path = f"{OUT}/events2_{stamp}.json"
evs = []; off = 0
while off < 2600:
    try:
        d = http(f"{GAMMA}/events?active=true&closed=false&limit=100&offset={off}&order=volume24hr&ascending=false", gap=G)
    except urllib.error.HTTPError as ex:
        print("pagination stopped", off, ex.code); break
    if not d: break
    for e in d:
        ee = {k: e.get(k) for k in EK}; ee["tags"] = [t.get("slug") for t in (e.get("tags") or [])]
        ee["markets"] = [{k: m.get(k) for k in MK} for m in (e.get("markets") or [])]; evs.append(ee)
    off += 100
json.dump(evs, open(path, "w"))
print("events2", len(evs), "markets", sum(len(e["markets"]) for e in evs), flush=True)
nr = [e for e in evs if e.get("negRisk")]
prev = set()
for f in glob.glob(f"{OUT}/nr_*.pkl"): prev |= set(pd.read_pickle(f).slug)
todo = [e for e in nr if e["slug"] not in prev]
print("negRisk events", len(nr), "already covered", len(nr) - len(todo), "to fetch", len(todo), flush=True)
toks = [l["yes"] for e in todo for l in open_legs(e)]
print("tokens", len(toks), flush=True)
t0 = time.time(); bk = books(toks, chunk=40); print("books", len(bk), "%.0fs" % (time.time() - t0), flush=True)
rows = []
for e in todo:
    legs = open_legs(e)
    if len(legs) < 2: continue
    bs = [bk.get(l["yes"]) for l in legs]
    if any(b is None for b in bs): continue
    asks = [b["asks"][0][0] if b["asks"] else None for b in bs]; bids = [b["bids"][0][0] if b["bids"] else 0.0 for b in bs]
    mids = []
    for l in legs:
        try: mids.append(float(json.loads(l["m"]["outcomePrices"])[yes_idx(l["m"])]))
        except Exception: pass
    ys, yp, yf, _ = walk_yes_basket(legs, bk); ns, npf, nf, _ = walk_no_basket(legs, bk)
    rows.append(dict(slug=e["slug"], n=len(legs), n_all=len(e["markets"]), aug=e.get("negRiskAugmented"), s_mid=sum(mids), s_ask=sum(asks) if all(a is not None for a in asks) else None, s_bid=sum(bids),
                     yes_sets=ys, yes_profit=yp, yes_first=yf, no_sets=ns, no_profit=npf, no_first=nf, vol24=e.get("volume24hr"), end=e.get("endDate"), rate=max(l["rate"] for l in legs)))
df = pd.DataFrame(rows); df.to_pickle(f"{OUT}/nr2_{stamp}.pkl")
df["complete"] = (df.n == df.n_all) & df.s_mid.between(0.93, 1.07)
c = df[df.complete].copy(); c["gross_yes"] = 1 - c.s_ask; c["gross_no"] = c.s_bid - 1; c["edge"] = c[["yes_first", "no_first"]].max(axis=1)
print("SECOND SAMPLE: negRisk events with books", len(df), "complete", len(c), "gross yes>0", int((c.gross_yes > 0).sum()), "gross no>0", int((c.gross_no > 0).sum()), "NET>0", int((c.edge > 0).sum()))
print(c.sort_values("edge", ascending=False).head(10)[["slug", "n", "s_mid", "s_ask", "s_bid", "gross_yes", "gross_no", "yes_first", "no_first", "rate", "vol24", "end"]].round(4).to_string())
# date ladders (valid kind only) among non-negRisk multi-market events
cand = []
for e in evs:
    if e.get("negRisk"): continue
    legs = open_legs(e)
    ends = {l["m"].get("endDate") for l in legs}
    if len(legs) >= 2 and len(ends) == len(legs) and re.search(r"\bby\b|\bbefore\b", (e["title"] or "").lower()):
        s = sorted(legs, key=lambda l: l["m"]["endDate"] or "")
        for i in range(len(s)):
            for j in range(i + 1, len(s)):
                a, b = fl(s[j]["m"].get("bestAsk")), fl(s[i]["m"].get("bestBid"))
                if a is not None and b is not None and b - a > 0.002: cand.append((e["slug"], s[i]["m"]["question"][:70], s[j]["m"]["question"][:70], round(b - a, 4)))
print("date-ladder first-pass violations (earlier-date bid > later-date ask by >0.2c):", len(cand))
for c_ in cand[:12]: print("  ", c_)
print("DONE", flush=True)
