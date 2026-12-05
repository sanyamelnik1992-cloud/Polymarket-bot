import sys, json, time, re, random, datetime as dt, collections, os, threading
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import *
D = BASE + "/data"; LG = BASE + "/logs"
def log(*a):
    with open(LG + "/crawl.log", "a") as f:
        f.write(time.strftime("%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
def utc(y, m, d): return int(dt.datetime(y, m, d, tzinfo=dt.timezone.utc).timestamp())
def iso(t): return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def parse_ts(s):
    if not s: return None
    s = str(s).strip().replace("Z", "+00:00").replace(" ", "T")
    if re.search(r"[+-]\d\d$", s): s += ":00"
    try: d = dt.datetime.fromisoformat(s)
    except Exception: return None
    if d.tzinfo is None: d = d.replace(tzinfo=dt.timezone.utc)
    return int(d.timestamp())
FLOOD = re.compile(r"(updown|up-or-down)", re.I)
def is_flood(ev):
    return bool(FLOOD.search(ev.get("slug") or "")) or "up or down" in (ev.get("title") or "").lower()

def fetch_events_window(a, b, excl=None):
    out = []; off = 0
    while True:
        p = {"closed": "true", "limit": 100, "offset": off, "order": "volume", "ascending": "false",
             "end_date_min": iso(a), "end_date_max": iso(b), "volume_min": 5000}
        if excl: p["exclude_tag_id"] = excl
        r = get_json(GAMMA + "/events", p, timeout=90)
        if isinstance(r, dict):
            if r.get("_error") == 422 and (b - a) > 7200:
                mid = (a + b) // 2
                log("split", iso(a), iso(b), "off", off)
                return out + fetch_events_window(a, mid, excl) + fetch_events_window(mid, b, excl)
            log("ERR", str(r)[:200], iso(a), iso(b), off); break
        out.extend(r)
        if len(r) < 100: break
        off += 100
    return out

def probe():
    a = utc(2026, 11, 20); b = a + 86400
    evs = fetch_events_window(a, b)
    fl = [e for e in evs if is_flood(e)]
    log("PROBE events", len(evs), "vol<5000:", sum(1 for e in evs if float(e.get("volume") or 0) < 5000), "flood", len(fl), "nonflood", len(evs) - len(fl))
    if evs:
        m0 = (evs[0].get("markets") or [{}])[0]
        log("PROBE nested market keys", sorted(m0.keys()))
    tagc = collections.Counter(); tagf = collections.Counter(); ids = {}
    for e in evs:
        f = is_flood(e)
        for t in e.get("tags") or []:
            k = str(t.get("id")); ids[k] = t.get("slug"); tagc[k] += 1
            if f: tagf[k] += 1
    log("PROBE top tags nonflood", [(ids[k], c) for k, c in collections.Counter({k: tagc[k] - tagf[k] for k in tagc}).most_common(30)])
    log("PROBE top tags flood", [(ids[k], c, tagc[k]) for k, c in tagf.most_common(15)])
    chosen = []; covered = set()
    for k, c in tagf.most_common():
        if tagc[k] and tagf[k] / tagc[k] >= 0.98:
            chosen.append(k)
            for i, e in enumerate(fl):
                if any(str(t.get("id")) == k for t in e.get("tags") or []): covered.add(i)
            if len(covered) >= 0.99 * len(fl): break
    log("PROBE chosen exclusion tags", chosen, [ids[k] for k in chosen], "cover", len(covered), "of", len(fl))
    if chosen and len(fl) >= 20:
        ev2 = fetch_events_window(a, b, excl=chosen)
        f2 = sum(is_flood(e) for e in ev2); n2 = len(ev2); nf1 = len(evs) - len(fl)
        log("PROBE verify: events", n2, "flood left", f2, "nonflood", n2 - f2, "expected nonflood", nf1)
        if f2 <= 0.05 * max(1, n2) and (n2 - f2) >= 0.97 * nf1:
            return chosen
    return None

KEEP = ["id","conditionId","question","slug","outcomes","outcomePrices","clobTokenIds","volumeNum","liquidityNum","endDate","startDate","closedTime","umaEndDate","negRisk","feesEnabled","feeType","umaResolutionStatus","groupItemTitle","orderPriceMinTickSize","lastTradePrice","resolutionSource","createdAt","sportsMarketType","gameId","gameStartTime","marketType","volume1wk","volume1mo","bestBid","bestAsk","spread"]
def crawl_events():
    excl = probe()
    log("CRAWL using exclusion", excl)
    start = utc(2025, 12, 5); end = utc(2026, 12, 6)
    wins = [(t, t + 86400) for t in range(start, end, 86400)]
    t = end
    while t < utc(2028, 1, 1):
        wins.append((t, t + 10 * 86400)); t += 10 * 86400
    seen = set(); lock = threading.Lock(); cnt = collections.Counter()
    fe = open(D + "/events.jsonl", "w"); fm = open(D + "/markets.jsonl", "w")
    lo = utc(2025, 12, 5)
    def work(w):
        try: evs = fetch_events_window(w[0], w[1], excl)
        except Exception as ex:
            log("EXC", w, repr(ex)); return
        with lock:
            cnt["windows"] += 1
            for e in evs:
                if e.get("id") in seen: continue
                seen.add(e.get("id"))
                if is_flood(e): cnt["flood_skipped"] += 1; continue
                cnt["events"] += 1
                tags = [t.get("slug") for t in (e.get("tags") or [])]
                evc = {"id": e.get("id"), "slug": e.get("slug"), "title": e.get("title"), "tags": tags, "negRisk": e.get("negRisk"),
                       "endDate": e.get("endDate"), "closedTime": e.get("closedTime"), "volume": e.get("volume"), "nmk": len(e.get("markets") or [])}
                fe.write(json.dumps(evc) + "\n")
                for m in e.get("markets") or []:
                    try:
                        outs = json.loads(m["outcomes"]) if isinstance(m.get("outcomes"), str) else m.get("outcomes")
                        pr = [float(x) for x in (json.loads(m["outcomePrices"]) if isinstance(m.get("outcomePrices"), str) else m.get("outcomePrices"))]
                    except Exception:
                        cnt["bad_market"] += 1; continue
                    if not outs or len(outs) != 2 or len(pr) != 2: cnt["non_binary"] += 1; continue
                    if float(m.get("volumeNum") or 0) < 5000: cnt["lowvol"] += 1; continue
                    ct = parse_ts(m.get("closedTime")) or parse_ts(e.get("closedTime"))
                    if ct is None or ct < lo: cnt["closed_before_window"] += 1; continue
                    rec = {k: m.get(k) for k in KEEP}
                    rec["win_idx"] = (0 if pr[0] >= 0.99 else (1 if pr[1] >= 0.99 else None))
                    rec["ev"] = evc
                    fm.write(json.dumps(rec) + "\n"); cnt["markets"] += 1
            fe.flush(); fm.flush()
            if cnt["windows"] % 25 == 0: log("CRAWL progress", dict(cnt))
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(work, wins))
    log("CRAWL done", dict(cnt))

def fetch_prices(cap):
    mk = [json.loads(l) for l in open(D + "/markets.jsonl")]
    ok = []
    for m in mk:
        if m.get("win_idx") is None: continue
        try: toks = json.loads(m["clobTokenIds"])
        except Exception: continue
        if len(toks) != 2: continue
        ts_s = parse_ts(m.get("endDate")); ts_a = parse_ts(m.get("closedTime")) or parse_ts(m["ev"].get("closedTime"))
        if not ts_s or not ts_a: continue
        m["_tok0"] = toks[0]; m["_ts_s"] = ts_s; m["_ts_a"] = ts_a
        ok.append(m)
    by = collections.defaultdict(list)
    for m in ok: by[m["ev"]["id"]].append(m)
    CATS = [("weather", {"weather","daily-temperature","highest-temperature"}),
            ("finance_updown", {"finance-updown","pyth-finance"}),
            ("crypto_price", {"crypto-prices","crypto","bitcoin","ethereum","solana","xrp"}),
            ("sports", {"sports","games"}),
            ("politics_world", {"politics","elections","world","geopolitics","us-politics","global-elections","trump","middle-east","ukraine","russia","china","israel","iran","world-affairs","foreign-policy","us-elections","primaries","congress","immigration"}),
            ("economy_finance", {"finance","economy","fed","inflation","rates","stocks","equities","commodities","business","earnings","ipo","fed-rates","jobs","gdp","economics","indicies"})]
    def cat_of(m):
        tg = set(m["ev"]["tags"] or [])
        for name, ts in CATS:
            if tg & ts: return name
        return "culture_other"
    quotas = {"sports": 2800, "politics_world": 2200, "culture_other": 2200, "economy_finance": 900, "finance_updown": 400, "crypto_price": 700, "weather": 300}
    percat = collections.defaultdict(list)
    for evid, lst in by.items():
        c = cat_of(lst[0])
        lst.sort(key=lambda m: -(m.get("volumeNum") or 0))
        kt, kr = (2, 2) if c in ("sports", "weather", "crypto_price", "finance_updown") else (3, 3)
        top = lst[:kt]; rest = lst[kt:]
        random.Random(str(evid)).shuffle(rest)
        percat[c].extend(top + rest[:kr])
    sel = []
    for c, lst in percat.items():
        random.Random(c).shuffle(lst)
        log("PRICES category", c, "candidates", len(lst), "quota", quotas.get(c, 1000))
        sel += lst[:quotas.get(c, 1000)]
    random.Random(12345).shuffle(sel)
    sel = sel[:cap]
    popc = collections.Counter(cat_of(m) for m in ok)
    json.dump(dict(popc), open(D + "/population_by_cat.json", "w"))
    log("PRICES population (valid resolved markets vol>=5k) by cat", dict(popc))
    log("PRICES selected", len(sel), "of valid", len(ok), "events", len(by))
    done = set()
    fn = D + "/prices.jsonl"
    if os.path.exists(fn):
        for l in open(fn):
            try: done.add(json.loads(l)["id"])
            except Exception: pass
    todo = [m for m in sel if m["id"] not in done]
    fp = open(fn, "a"); lock = threading.Lock(); cnt = collections.Counter()
    def work(m):
        A = get_json(CLOB + "/prices-history", {"market": m["_tok0"], "interval": "max", "fidelity": 720}, retries=2, timeout=15)
        Ah = A.get("history") if isinstance(A, dict) else None
        B = None
        if m["_ts_a"] >= m["_ts_s"] - 86400:
            r = get_json(CLOB + "/prices-history", {"market": m["_tok0"], "startTs": m["_ts_s"] - 3 * 86400, "endTs": min(m["_ts_s"] + 6 * 3600, m["_ts_a"] + 3600), "fidelity": 60}, retries=2, timeout=15)
            B = r.get("history") if isinstance(r, dict) else None
            if B is None: cnt["B_err"] += 1
        if Ah is None: cnt["A_err"] += 1
        with lock:
            fp.write(json.dumps({"id": m["id"], "A": [[x["t"], x["p"]] for x in Ah] if Ah else [], "B": [[x["t"], x["p"]] for x in B] if B else []}) + "\n")
            cnt["n"] += 1; cnt["A_empty"] += (not Ah); 
            if cnt["n"] % 100 == 0:
                fp.flush(); log("PRICES progress", dict(cnt), "of", len(todo))
    with ThreadPoolExecutor(16) as ex:
        list(ex.map(work, todo))
    fp.flush(); log("PRICES done", dict(cnt))

if __name__ == "__main__":
    if sys.argv[1] == "events": crawl_events()
    elif sys.argv[1] == "prices": fetch_prices(int(sys.argv[2]) if len(sys.argv) > 2 else 9000)
