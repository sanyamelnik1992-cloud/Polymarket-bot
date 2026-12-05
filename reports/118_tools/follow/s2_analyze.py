import json, sys, numpy as np, collections, datetime as dt
tag = sys.argv[1]
E = json.load(open(f"follow_{tag}.json")); WS = json.load(open(f"wstat_{tag}.json"))["wstat"]
DEL = [0, 30, 120, 600, 3600]
def payoff(e):
    r = e.get("res")
    if r and r.get("win") is not None: return (1.0 if r["win"] == e["oi"] else (0.5 if r["win"] == -1 else 0.0)), True
    if r and r.get("pr") and e["oi"] < len(r["pr"]): return r["pr"][e["oi"]], False
    return None, False
def fillp(e, d):
    if d == 0: return e["p"]
    f = e["fill"].get(str(d)); return f[1] if f else None
def fee(e, f):
    r = e.get("res") or {}; fs = r.get("fs")
    if r.get("fees") and isinstance(fs, dict):
        rate = fs.get("rate") or fs.get("feeRate") or 0; ex = fs.get("exponent", 1) or 1
        return rate * (f * (1 - f)) ** ex
    return 0.0
def cat(e):
    s = ((e.get("slug") or "") + " " + (e.get("ev") or "") + " " + (e.get("title") or "")).lower()
    if any(k in s for k in ["up-or-down", "updown", "-5m-", "-15m-", "above-on", "-above-"]): return "crypto-short"
    if any(k in s for k in ["temperature", "rain", "snow", "weather", "hurricane"]): return "weather"
    if any(k in s for k in ["nba", "nfl", "mlb", "nhl", "ufc", "epl", "premier-league", "la-liga", "serie-a", "bundesliga", "champions-league", "fifa", "atp", "wta", "tennis", "cricket", "dota", "cs2", "csgo", "valorant", "esports", "world-series", "super-bowl", "playoffs", "-vs-", " vs ", "vs.", "spread", "o-u", "over-under", "mls", "ncaa", "cfb", "wnba", "f1", "grand-prix", "golf", "lol-", "map-"]): return "sports"
    if any(k in s for k in ["bitcoin", "btc", "ethereum", "solana", "xrp", "crypto", "dogecoin"]): return "crypto"
    if any(k in s for k in ["fed ", "fed-", "rate-cut", "cpi", "inflation", "gdp", "recession", "unemployment", "jobs", "treasury", "yield", "s&p", "nasdaq", "stock", "oil", "gold", "earnings", "ipo", "market-cap", "tesla", "nvidia", "apple"]): return "econ/finance"
    if any(k in s for k in ["trump", "biden", "harris", "election", "president", "senate", "house", "governor", "congress", "mayor", "primary", "democrat", "republican", "minister", "parliament", "putin", "ukraine", "russia", "israel", "gaza", "iran", "china", "tariff", "shutdown", "nominee", "cabinet", "supreme-court", "vote", "party"]): return "politics"
    return "other"
def cl_se(vals, cl):
    v = np.array(vals, float); n = len(v)
    if n < 2: return float("nan")
    m = v.mean(); s = collections.defaultdict(float)
    for x, c in zip(v, cl): s[c] += x - m
    return float(np.sqrt(sum(u * u for u in s.values())) / n)
def stat(es, d, resolved_only=True, slip=0.01):
    ed, rt, cl, pr, hit = [], [], [], [], []
    for e in es:
        f = fillp(e, d); po, rs = payoff(e)
        if f is None or po is None or (resolved_only and not rs): continue
        fe = fee(e, f); cost = f + slip
        ed.append(po - cost - fe); rt.append((po - fe) / cost - 1); cl.append(e.get("ev") or e.get("slug")); pr.append(f); hit.append(po > 0.5)
    if len(ed) < 5: return None
    return dict(n=len(ed), ncl=len(set(cl)), edge=100 * np.mean(ed), edge_se=100 * cl_se(ed, cl), ret=100 * np.mean(rt), ret_se=100 * cl_se(rt, cl), hit=np.mean(hit), px=np.mean(pr))
def line(tag_, s):
    if not s: return "  %-26s n/a" % tag_
    return "  %-26s n=%5d ev=%4d  edge=%+6.2fc/sh (se %.2f, t=%+.1f)  ret=%+6.2f%%/$ (se %.2f)  hit=%.2f  avg px=%.3f" % (tag_, s["n"], s["ncl"], s["edge"], s["edge_se"], s["edge"] / s["edge_se"] if s["edge_se"] else 0, s["ret"], s["ret_se"], s["hit"], s["px"])
G = collections.defaultdict(list)
for e in E: G[e["g"]].append(e)
print("entries by group", {g: len(v) for g, v in G.items()}, "wallets", collections.Counter(w["g"] for w in WS.values()))
rates = collections.Counter(((e.get("res") or {}).get("fs") or {}).get("rate") if (e.get("res") or {}).get("fees") else 0 for e in E)
print("fee rate per entry market (0 = no fee):", dict(rates), "| unresolved:", sum(1 for e in E if payoff(e)[1] is False))
print("categories (all):", dict(collections.Counter(cat(e) for e in E)))
for g in ("sel", "ctl", "bot"):
    es = G.get(g, [])
    print("\n=== GROUP", g, "entries", len(es), " (resolved-only; real tape fills at the ask after the delay; edge in cents per share)")
    for d in DEL: print(line("delay %ds" % d if d else "leader's own price", stat(es, d)))
    sub = [e for e in es if all(fillp(e, d) is not None for d in DEL) and payoff(e)[1]]
    print("  -- same-subset decay (filled at every delay, n=%d):" % len(sub))
    for d in DEL: print(line("delay %ds" % d, stat(sub, d)))
    print(line("delay 120s, slip 0c (mid)", stat(es, 120, slip=0.0))); print(line("delay 120s, slip 2c", stat(es, 120, slip=0.02)))
    print(line("delay 120s market-marked incl. unresolved", stat(es, 120, resolved_only=False)))
    fr = [e for e in es if payoff(e)[1]]
    print("  fill rate within 15 min of delay (resolved entries): " + ", ".join("%ds: %.2f" % (d, np.mean([fillp(e, d) is not None for e in fr])) for d in DEL[1:]))
sel = G.get("sel", [])
print("\n=== SEL breakdowns at delay 120s")
for lo, hi in [(0, .2), (.2, .5), (.5, .8), (.8, .95), (.95, 1.01)]:
    print(line("leader px %.2f-%.2f" % (lo, hi), stat([e for e in sel if lo <= e["p"] < hi], 120)))
for c in sorted({cat(e) for e in sel}): print(line("cat " + c, stat([e for e in sel if cat(e) == c], 120)))
for lab, f in (("taker share >= .5", lambda w: WS[w]["taker_share"] >= .5), ("taker share < .5", lambda w: WS[w]["taker_share"] < .5)): print(line(lab, stat([e for e in sel if f(e["w"])], 120)))
med = {w: np.median([e["usd"] for e in sel if e["w"] == w]) for w in {e["w"] for e in sel}}
rel = np.array([e["usd"] / med[e["w"]] for e in sel]); q = np.quantile(rel, [1 / 3, 2 / 3])
for lab, m in (("conviction low third", rel <= q[0]), ("conviction mid third", (rel > q[0]) & (rel <= q[1])), ("conviction top third", rel > q[1])): print(line(lab, stat([e for e, k in zip(sel, m) if k], 120)))
for lo, hi in [(0, 25), (25, 100), (100, 500), (500, 1e9)]: print(line("leader $ %d-%d" % (lo, min(hi, 99999)), stat([e for e in sel if lo <= e["usd"] < hi], 120)))
tmid = np.median([e["t"] for e in sel])
print(line("first half of test window", stat([e for e in sel if e["t"] <= tmid], 120)), "|", dt.datetime.fromtimestamp(tmid).date())
print(line("second half of test window", stat([e for e in sel if e["t"] > tmid], 120)))
# per wallet
pw = []
for w in {e["w"] for e in sel}:
    s = stat([e for e in sel if e["w"] == w], 120)
    if s: pw.append((w[:8], s["n"], s["edge"], s["edge_se"], WS[w]["taker_share"]))
pw.sort(key=lambda x: -x[2]); print("per wallet edge (c/share) best5:", [(a, n, round(b, 1)) for a, n, b, c, d in pw[:5]], "worst5:", [(a, n, round(b, 1)) for a, n, b, c, d in pw[-5:]], " wallets with edge>0: %d of %d" % (sum(1 for x in pw if x[2] > 0), len(pw)))
# leave-top-wallets-out
if pw:
    top = {w for w in {e["w"] for e in sel} if w[:8] in [x[0] for x in pw[:3]]}
    print(line("without best 3 wallets", stat([e for e in sel if e["w"] not in top], 120)))
# consensus among selected wallets (k computed on the UNCAPPED openings of all accepted wallets; sampled entries stratified to keep consensus ones)
for lab, key, f in (("sel-consensus k_sel=0", "k_sel", lambda k: k == 0), ("sel-consensus k_sel>=1", "k_sel", lambda k: k >= 1), ("sel-consensus k_sel>=2", "k_sel", lambda k: k >= 2), ("any-wallet k_all>=2", "k_all", lambda k: k >= 2), ("any-wallet k_all>=3", "k_all", lambda k: k >= 3)):
    print(line(lab, stat([e for e in sel if f(e.get("k_sel" if key == "k_sel" else "k_all", 0))], 120)))
for g in ("ctl",):
    print(line("ctl wallets k_all>=2", stat([e for e in G.get(g, []) if e.get("k_all", 0) >= 2], 120)))
    print(line("ctl wallets k_all==0", stat([e for e in G.get(g, []) if e.get("k_all", 0) == 0], 120)))
import datetime as _dt
def _hold(e):
    r = e.get("res") or {}; ct = r.get("ct")
    if not ct: return None
    try: return (_dt.datetime.fromisoformat(ct.replace(" ", "T").replace("+00", "+00:00") if ct.endswith("+00") else ct.replace(" ", "T")).timestamp() - e["t"]) / 86400
    except Exception: return None
for lo, hi in [(-1, 1), (1, 7), (7, 30), (30, 1e9)]:
    print(line("hold %s-%s d" % (lo if lo > 0 else 0, hi if hi < 1e8 else "inf"), stat([e for e in sel if _hold(e) is not None and lo <= _hold(e) < hi], 120)))
for lo, hi in [(0, 1e4), (1e4, 1e5), (1e5, 1e6), (1e6, 1e12)]:
    print(line("market volume $%g-%g" % (lo, hi), stat([e for e in sel if (e.get("res") or {}).get("vol") is not None and lo <= (e["res"]["vol"] or 0) < hi], 120)))
# informed vs chaser
def mv(es, a, b):
    v = [(e["px"][str(b)] - e["px"][str(a)]) for e in es if e["px"].get(str(a)) is not None and e["px"].get(str(b)) is not None]
    return (100 * np.mean(v), 100 * cl_se(v, [e.get("ev") or e.get("slug") for e in es if e["px"].get(str(a)) is not None and e["px"].get(str(b)) is not None]), len(v)) if len(v) > 5 else None
print("\n=== price path around leader entry (cents, last trade price of the bought token; sel / ctl)")
for g in ("sel", "ctl"):
    es = G.get(g, [])
    print(g, {("%d->%d" % (a, b)): (None if mv(es, a, b) is None else "%+.2f (se %.2f, n=%d)" % mv(es, a, b)) for a, b in [(-900, 0), (-60, 0), (0, 30), (0, 120), (0, 600), (0, 3600)]})
# dollar view
d = 120; per_day = collections.defaultdict(float); n = 0
for e in sel:
    f = fillp(e, d); po, rs = payoff(e)
    if f is None or not rs: continue
    per_day[dt.datetime.fromtimestamp(e["t"]).date()] += 10 * ((po - fee(e, f)) / f - 1); n += 1
days = (max(e["t"] for e in sel) - min(e["t"] for e in sel)) / 86400
v = np.array(list(per_day.values())) if per_day else np.array([0.0])
print("\n$10 per followed entry, delay 120s, resolved only: n=%d over %.0f days; sample total $%.1f, per active day mean $%.2f, worst day $%.1f, best day $%.1f" % (n, days, v.sum(), v.mean(), v.min(), v.max()))
tot = sum(ws["n_entries"] for ws in WS.values() if ws["g"] == "sel"); nw = sum(1 for ws in WS.values() if ws["g"] == "sel")
print("signals: %d selected wallets made %d openings in the test window (%.1f per day for the group, %.2f per wallet-day)" % (nw, tot, tot / max(1, days), tot / max(1, days) / max(1, nw)))
hold = [(e["res"]["ct"], e["t"]) for e in sel if e.get("res") and e["res"].get("ct")]


# leader's price vs the 1-min history level just before his trade (taker-type wallets): proxy for half-spread + bounce
tk = [e for e in E if WS[e["w"]]["taker_share"] >= 0.7 and e["px"].get("0") is not None]
if tk:
    g = np.array([100 * (e["p"] - e["px"]["0"]) for e in tk])
    print("\n=== leader (taker share>=0.7) price minus last-trade level before entry (c): n=%d mean %+.2f median %+.2f p25 %+.2f p75 %+.2f" % (len(tk), g.mean(), np.median(g), np.percentile(g, 25), np.percentile(g, 75)))
    for lo, hi in [(0, .2), (.2, .5), (.5, .8), (.8, .95), (.95, 1.01)]:
        m = np.array([lo <= e["p"] < hi for e in tk])
        if m.sum() > 5: print("   px %.2f-%.2f n=%d mean %+.2f median %+.2f" % (lo, hi, m.sum(), g[m].mean(), np.median(g[m])))
print("history coverage: entries with >=1 history sample:", sum(1 for e in E if e.get("nh")), "of", len(E))
