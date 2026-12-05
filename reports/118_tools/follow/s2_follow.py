"""S2: follow-the-entries backtest. Leader openings after T0 -> follower fill = first taker BUY on the same token at >= t+delay (real tape), outcome from Gamma."""
import json, sys, os, time, random, bisect, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from api import get
from concurrent.futures import ThreadPoolExecutor
D = "https://data-api.polymarket.com"; G = "https://gamma-api.polymarket.com"
tag = sys.argv[1]; T0 = int(sys.argv[2]); T1 = int(sys.argv[3]); WL = json.load(open(sys.argv[4]))
NEED = {"sel": 40, "ctl": 40, "bot": 20}; CAP = {"sel": 100, "ctl": 40, "bot": 40}
PRE = 45 * 86400; MAXPAGES = 6; WAIT = 900; PRE_T = 900; AFTER = 3600 + WAIT; DELAYS = [30, 120, 600, 3600]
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
cands = [(g, w) for g in ("sel", "ctl", "bot") for w in WL[g]]
log("candidate wallets", len(cands))
with ThreadPoolExecutor(3) as ex: profs = list(ex.map(profile, cands))
acc = collections.defaultdict(list); nhf = collections.Counter(); nerr = 0
for pr in profs:
    if pr.get("err"): nerr += 1; continue
    if pr["hf"]: nhf[pr["g"]] += 1; continue
    if len(acc[pr["g"]]) < NEED[pr["g"]] and pr["n_all"] >= 20: acc[pr["g"]].append(pr)
log("accepted", {g: len(v) for g, v in acc.items()}, "high-frequency dropped", dict(nhf), "errors", nerr)
entries = []; wstat = {}
for g, lst in acc.items():
    for pr in lst:
        es = build_entries(pr["w"], pr["rows"])
        wstat[pr["w"]] = {"g": g, "n_all": pr["n_all"], "taker_share": pr["n_tk"] / max(1, pr["n_all"]), "n_entries": len(es)}
        if len(es) > CAP[g]: es = random.sample(es, CAP[g])
        for e in es: e["g"] = g
        entries += es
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
# ---- stage C: tapes
def fetch_tape(cid, a, b, depth=0):
    rows, cur = [], None
    for p in range(10):
        url = f"{D}/v2/trades?condition_id={cid}&taker_only=true&start={a}&end={b}&limit=1000" + (f"&cursor={cur}" if cur else "")
        d = get(url)
        if not d or not d.get("data"): return rows, (d is not None)
        rows += [(r["timestamp"], r["side"], r["outcome_index"], r["price"], r["size"]) for r in d["data"]]
        pg = d.get("pagination") or {}; cur = pg.get("next_cursor")
        if not (pg.get("has_more") and cur): return rows, True
    if depth >= 3 or b - a < 300: return rows, False
    mid = (a + b) // 2
    r1, o1 = fetch_tape(cid, a, mid, depth + 1); r2, o2 = fetch_tape(cid, mid + 1, b, depth + 1)
    return r1 + r2, o1 and o2
byc = collections.defaultdict(list)
for e in entries: byc[e["cid"]].append(e)
def tape_for(cid):
    iv = sorted((e["t"] - PRE_T, e["t"] + AFTER) for e in byc[cid]); mg = []
    for a, b in iv:
        if mg and a <= mg[-1][1] + 1: mg[-1][1] = max(mg[-1][1], b)
        else: mg.append([a, b])
    rows, ok = [], True
    for a, b in mg:
        r, o = fetch_tape(cid, a, b); rows += r; ok = ok and o
    rows.sort(key=lambda r: r[0]); return cid, rows, ok
TAPE = {}; done = [0]
with ThreadPoolExecutor(3) as ex:
    for cid, rows, ok in ex.map(tape_for, list(byc)):
        TAPE[cid] = (rows, ok); done[0] += 1
        if done[0] % 200 == 0: log("tapes", done[0], "of", len(byc))
log("tapes done", len(TAPE), "incomplete", sum(1 for v in TAPE.values() if not v[1]), "rows", sum(len(v[0]) for v in TAPE.values()))
# ---- stage D: fills
def last_price(rows, tsl, x, oi, back=1800):
    i = bisect.bisect_right(tsl, x) - 1
    while i >= 0 and rows[i][0] >= x - back:
        if rows[i][2] == oi: return rows[i][3]
        i -= 1
    return None
out = []
for e in entries:
    rows, ok = TAPE.get(e["cid"], ([], False)); tsl = [r[0] for r in rows]; t = e["t"]
    e["tape_ok"] = ok; e["fill"] = {}; e["px"] = {}
    for d in DELAYS:
        a = t + d; j = bisect.bisect_left(tsl, a); buys = []
        while j < len(rows) and rows[j][0] <= a + WAIT and len(buys) < 3:
            if rows[j][1] == "BUY" and rows[j][2] == e["oi"]: buys.append(rows[j])
            j += 1
        if buys:
            vn = sum(x[4] for x in buys)
            e["fill"][d] = [buys[0][0], buys[0][3], buys[0][4], sum(x[3] * x[4] for x in buys) / vn]
    for off in (-PRE_T, -60, 0, 30, 120, 600, 3600): e["px"][off] = last_price(rows, tsl, t + off, e["oi"])
    e["res"] = M.get(e["cid"]); out.append(e)
json.dump(out, open(f"follow_{tag}.json", "w"))
log("DONE entries", len(out), "with 120s fill", sum(1 for e in out if 120 in e["fill"]), "resolved", sum(1 for e in out if e["res"] and e["res"]["win"] is not None))
