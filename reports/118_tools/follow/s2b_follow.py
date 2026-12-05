"""S2: follow-the-entries backtest. Leader openings after T0 -> follower fill = first taker BUY on the same token at >= t+delay (real tape), outcome from Gamma."""
import json, sys, os, time, random, bisect, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from api import get
from concurrent.futures import ThreadPoolExecutor
D = "https://data-api.polymarket.com"; G = "https://gamma-api.polymarket.com"; C = "https://clob.polymarket.com"
tag = sys.argv[1]; T0 = int(sys.argv[2]); T1 = int(sys.argv[3]); WL = json.load(open(sys.argv[4]))
NEED = {"sel": 40, "ctl": 30, "bot": 20}; CAP = {"sel": 50, "ctl": 25, "bot": 20}; LIM = {"sel": 120, "ctl": 80, "bot": 40}
PRE = 45 * 86400; MAXPAGES = 6; WAIT = 300; PRE_T = 600; AFTER = 3600 + 600; DELAYS = [30, 120, 600, 3600]
random.seed(7)
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
def pull_rows(w, taker_only):
    rows, cur, more = [], None, False
    for p in range(MAXPAGES):
        url = f"{D}/v2/trades?user={w}&limit=1000&taker_only={'true' if taker_only else 'false'}&start={T0-PRE}&end={T1}" + (f"&cursor={cur}" if cur else "")
        d = get(url)
        if not d or not d.get("data"): return rows, False
        rows += d["data"]; pg = d.get("pagination") or {}; cur = pg.get("next_cursor")
        more = bool(pg.get("has_more") and cur)
        if not more: break
    return rows, more
def profile(item):
    g, w = item
    try:
        rows, more = pull_rows(w, False)
        if more: return {"w": w, "g": g, "hf": True}
        tr, _ = pull_rows(w, True)
        return {"w": w, "g": g, "hf": False, "rows": rows, "n_all": len(rows), "n_tk": len(tr)}
    except Exception as e:
        return {"w": w, "g": g, "err": str(e)}
def build_entries(w, rows):
    by = collections.defaultdict(list)
    for r in rows:
        if r["side"] == "BUY": by[r["token_id"]].append(r)
    out = []
    for tok, rs in by.items():
        rs.sort(key=lambda r: r["timestamp"]); cur = None
        for r in rs:
            t = r["timestamp"]; usd = r["size"] * r["price"]
            if cur is not None and t - cur["t_last"] <= 300:
                cur["usd"] += usd; cur["sh"] += r["size"]; cur["t_last"] = t; continue
            opening = (cur is None) or (t - cur["t_last"] > 14 * 86400)
            if cur is not None: out.append(cur)
            cur = {"w": w, "t": t, "t_last": t, "tok": tok, "cid": r["condition_id"], "oi": r["outcome_index"], "usd": usd, "sh": r["size"], "ev": r.get("event_slug"), "slug": r.get("slug"), "title": r.get("title"), "opening": opening, "p0": r["price"]}
        if cur is not None: out.append(cur)
    for e in out: e["p"] = e["usd"] / e["sh"] if e["sh"] else e["p0"]
    return [e for e in out if T0 <= e["t"] <= T1 - AFTER - 600 and e["opening"]]
# ---- stage A: wallets
cands = [(g, w) for g in ("sel", "ctl", "bot") for w in WL[g][:LIM[g]]]
log("candidate wallets", len(cands))
with ThreadPoolExecutor(6) as ex: profs = list(ex.map(profile, cands))
acc = collections.defaultdict(list); nhf = collections.Counter(); nerr = 0
for pr in profs:
    if pr.get("err"): nerr += 1; continue
    if pr["hf"]: nhf[pr["g"]] += 1; continue
    if len(acc[pr["g"]]) < NEED[pr["g"]] and pr["n_all"] >= 20: acc[pr["g"]].append(pr)
log("accepted", {g: len(v) for g, v in acc.items()}, "high-frequency dropped", dict(nhf), "errors", nerr)
entries = []; wstat = {}; allE = {}
for g, lst in acc.items():
    for pr in lst: allE[pr["w"]] = (g, build_entries(pr["w"], pr["rows"]), pr)
idx = collections.defaultdict(list)
for w, (g, es, pr) in allE.items():
    for e in es: idx[(e["cid"], e["oi"])].append((e["t"], w, g))
for w, (g, es, pr) in allE.items():
    for e in es:
        o = [x for x in idx[(e["cid"], e["oi"])] if x[1] != w and 0 < e["t"] - x[0] <= 6 * 3600]
        e["k_all"] = len({x[1] for x in o}); e["k_sel"] = len({x[1] for x in o if x[2] == "sel"})
for w, (g, es, pr) in allE.items():
    wstat[w] = {"g": g, "n_all": pr["n_all"], "taker_share": pr["n_tk"] / max(1, pr["n_all"]), "n_entries": len(es), "n_cons": sum(1 for e in es if e["k_sel"] >= 1)}
    hi = [e for e in es if e["k_sel"] >= 1]; lo = [e for e in es if e["k_sel"] < 1]
    keep = hi[:25] + random.sample(lo, min(len(lo), max(0, CAP[g] - min(len(hi), 25))))
    for e in keep: e["g"] = g
    entries += keep
log("entries", len(entries), "markets", len({e["cid"] for e in entries}))
json.dump({"wstat": wstat}, open(f"wstat_{tag}.json", "w"))
# ---- stage B: resolution
cids = sorted({e["cid"] for e in entries}); M = {}
def gam(chunk, closed):
    q = "&".join(f"condition_ids={c}" for c in chunk)
    d = get(f"{G}/markets?{q}&limit=100" + ("&closed=true" if closed else ""))
    return d if isinstance(d, list) else []
def parse_m(m):
    try: pr = [float(x) for x in json.loads(m["outcomePrices"])]
    except Exception: pr = None
    win = None
    if pr and m.get("closed"):
        mx = max(pr)
        if mx >= 0.99: win = pr.index(mx)
        elif len(pr) == 2 and abs(pr[0] - 0.5) < 1e-6: win = -1
    return {"closed": bool(m.get("closed")), "win": win, "pr": pr, "fees": bool(m.get("feesEnabled")), "fs": m.get("feeSchedule"), "end": m.get("endDate"), "ct": m.get("closedTime"), "q": m.get("question"), "vol": m.get("volumeNum"), "lp": m.get("lastTradePrice")}
chunks = [cids[i:i + 20] for i in range(0, len(cids), 20)]
def resolve(ch):
    got = {m["conditionId"]: parse_m(m) for m in gam(ch, True)}
    rest = [c for c in ch if c not in got]
    if rest: got.update({m["conditionId"]: parse_m(m) for m in gam(rest, False)})
    return got
with ThreadPoolExecutor(3) as ex:
    for got in ex.map(resolve, chunks): M.update(got)
log("gamma resolved", len(M), "of", len(cids), "closed", sum(1 for v in M.values() if v["closed"]), "won-known", sum(1 for v in M.values() if v["win"] is not None))
json.dump(M, open(f"gamma_{tag}.json", "w"))
# ---- stage C: 1-minute price history of the bought token around every entry (1 request each) + small tape calibration sample
import bisect
def hist(e):
    t = e["t"]
    d = get(f"{C}/prices-history?market={e['tok']}&startTs={t-PRE_T}&endTs={t+AFTER}&fidelity=1")
    h = d.get("history") if isinstance(d, dict) else None
    return [(x["t"], x["p"]) for x in (h or [])]
def first_after(h, tsl, x, maxwait=WAIT):
    i = bisect.bisect_left(tsl, x)
    return h[i] if i < len(h) and h[i][0] <= x + maxwait else None
def at_or_before(h, tsl, x, back=1800):
    i = bisect.bisect_right(tsl, x) - 1
    return h[i][1] if i >= 0 and h[i][0] >= x - back else None
done = [0]
def stageC(e):
    h = hist(e); tsl = [x[0] for x in h]; t = e["t"]
    e["nh"] = len(h); e["fill"] = {}; e["px"] = {}
    for d in DELAYS:
        f = first_after(h, tsl, t + d)
        if f: e["fill"][d] = [f[0], f[1]]
    for off in (-PRE_T, -60, 0, 30, 120, 600, 3600): e["px"][off] = at_or_before(h, tsl, t + off)
    e["res"] = M.get(e["cid"])
    done[0] += 1
    if done[0] % 500 == 0: log("history", done[0], "of", len(entries))
    return e
with ThreadPoolExecutor(8) as ex: entries = list(ex.map(stageC, entries))
log("history done; entries with 120s fill:", sum(1 for e in entries if 120 in e["fill"]))
json.dump(entries, open(f"follow_{tag}.json", "w"))
log("DONE entries", len(entries), "resolved", sum(1 for e in entries if e["res"] and e["res"]["win"] is not None))
