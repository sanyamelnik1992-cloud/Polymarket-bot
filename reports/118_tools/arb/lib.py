import json, time, urllib.request, urllib.error, re, os, gzip
OUT = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/arb"
GAMMA = "https://gamma-api.polymarket.com"; CLOB = "https://clob.polymarket.com"
_last = [0.0]
def http(url, data=None, tries=6, gap=0.22, timeout=90):
    delay = 1.0
    for i in range(tries):
        dt = time.time() - _last[0]
        if dt < gap: time.sleep(gap - dt)
        _last[0] = time.time()
        h = {"User-Agent": "research-client", "Accept": "application/json", "Accept-Encoding": "gzip"}
        if data is not None: h["Content-Type"] = "application/json"
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip": raw = gzip.decompress(raw)
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(delay); delay = min(delay * 2, 20); continue
            raise
        except Exception:
            time.sleep(delay); delay = min(delay * 2, 20)
    raise RuntimeError("http fail " + url)

def fl(x):
    try:
        return float(x)
    except Exception:
        return None

MK = ["id","question","groupItemTitle","conditionId","clobTokenIds","outcomes","outcomePrices","bestBid","bestAsk","lastTradePrice",
      "spread","negRisk","negRiskOther","negRiskMarketID","endDate","closed","active","acceptingOrders","enableOrderBook",
      "volume24hr","volumeNum","liquidityNum","liquidityClob","rewardsMinSize","rewardsMaxSpread","clobRewards",
      "holdingRewardsEnabled","feeSchedule","feesEnabled","orderMinSize","orderPriceMinTickSize","umaResolutionStatus",
      "umaEndDate","closedTime","resolutionSource","startDate","acceptingOrdersTimestamp","slug"]
EK = ["id","slug","title","negRisk","enableNegRisk","negRiskAugmented","negRiskMarketID","endDate","volume24hr","liquidity","startDate","closed","active"]

def fetch_events(path, closed="false", extra="", maxoff=30000):
    if os.path.exists(path):
        return json.load(open(path))
    evs = []; off = 0
    while off < maxoff:
        try:
            d = http(f"{GAMMA}/events?active=true&closed={closed}&limit=500&offset={off}&order=volume24hr&ascending=false{extra}")
        except urllib.error.HTTPError as ex:
            print("events pagination stopped at offset", off, ex.code); break
        if not d: break
        for e in d:
            ee = {k: e.get(k) for k in EK}
            ee["tags"] = [t.get("slug") for t in (e.get("tags") or [])]
            ee["markets"] = [{k: m.get(k) for k in MK} for m in (e.get("markets") or [])]
            evs.append(ee)
        off += 500
        if len(d) < 50: break
    json.dump(evs, open(path, "w"))
    return evs

def books(tokens, chunk=75):
    """POST /books -> dict token -> {'bids':[(p,s)] desc, 'asks':[(p,s)] asc, 'ts':..}"""
    out = {}
    toks = list(tokens)
    for i in range(0, len(toks), chunk):
        part = toks[i:i + chunk]
        try:
            d = http(f"{CLOB}/books", data=json.dumps([{"token_id": t} for t in part]).encode())
        except Exception as ex:
            continue
        for b in d:
            out[b.get("asset_id")] = {
                "bids": sorted(((float(x["price"]), float(x["size"])) for x in b.get("bids", [])), reverse=True),
                "asks": sorted((float(x["price"]), float(x["size"])) for x in b.get("asks", [])),
                "ts": b.get("timestamp"), "mos": fl(b.get("min_order_size")), "tick": fl(b.get("tick_size"))}
    return out

def fee(p, rate):
    return rate * p * (1 - p) if rate else 0.0

def yes_idx(m):
    try:
        outs = json.loads(m["outcomes"])
        return outs.index("Yes") if "Yes" in outs else 0
    except Exception:
        return 0

def open_legs(e):
    legs = []
    for m in e["markets"]:
        if m.get("closed") or m.get("active") is False or m.get("acceptingOrders") is False or not m.get("enableOrderBook", True):
            continue
        try:
            toks = json.loads(m["clobTokenIds"])
        except Exception:
            continue
        if len(toks) != 2: continue
        yi = yes_idx(m)
        rate = (m.get("feeSchedule") or {}).get("rate") or 0.0
        legs.append({"m": m, "yes": toks[yi], "no": toks[1 - yi], "rate": float(rate)})
    return legs

def walk_yes_basket(legs, bk):
    """buy one YES of each leg while total (ask+fee) < 1. returns (sets, profit, first_edge, capital)"""
    lad = []
    for lg in legs:
        b = bk.get(lg["yes"])
        if not b or not b["asks"]: return 0.0, 0.0, None, 0.0
        lad.append([list(x) for x in b["asks"]])
    idx = [0] * len(legs); sets = profit = cap = 0.0; first = None
    while True:
        cost = sum(lad[i][idx[i]][0] + fee(lad[i][idx[i]][0], legs[i]["rate"]) for i in range(len(legs)))
        edge = 1 - cost
        if first is None: first = edge
        if edge <= 0: break
        q = min(lad[i][idx[i]][1] for i in range(len(legs)))
        if q <= 0: break
        sets += q; profit += q * edge; cap += q * cost
        for i in range(len(legs)):
            lad[i][idx[i]][1] -= q
            if lad[i][idx[i]][1] <= 1e-9:
                idx[i] += 1
                if idx[i] >= len(lad[i]): return sets, profit, first, cap
    return sets, profit, first, cap

def walk_no_basket(legs, bk):
    """buy NO in every leg (= sell YES to bids) while sum(NO cost) < N-1. legs w/o bids count as bid 0 (NO cost 1, unlimited)."""
    n = len(legs)
    lad = []
    for lg in legs:
        b = bk.get(lg["yes"])
        if b is None: return 0.0, 0.0, None, 0.0
        lad.append([list(x) for x in b["bids"]] + [[0.0, 1e12]])
    idx = [0] * n; sets = profit = cap = 0.0; first = None
    while True:
        cost = 0.0
        for i in range(n):
            nop = 1 - lad[i][idx[i]][0]
            cost += nop + fee(nop, legs[i]["rate"])
        edge = (n - 1) - cost
        if first is None: first = edge
        if edge <= 0: break
        q = min(lad[i][idx[i]][1] for i in range(n))
        if q <= 0 or q > 1e11: break
        sets += q; profit += q * edge; cap += q * cost
        for i in range(n):
            lad[i][idx[i]][1] -= q
            if lad[i][idx[i]][1] <= 1e-9:
                idx[i] += 1
                if idx[i] >= len(lad[i]): return sets, profit, first, cap
    return sets, profit, first, cap
