"""All Gamma events (open and closed) whose end date is on or after 1 May 2026, without games / up-or-down / weather / crypto prices / finance up-down.  python3 crawl.py"""
import sys, json, gzip, os, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
D = "/tmp/claude-0/s/591621585521/scratchpad/night/agents/deadline/"
sys.path.insert(0, D)
from api import get, RATE
RATE[0] = 8
G = "https://gamma-api.polymarket.com/events/keyset"
OUT = D + "dl/gamma/"
os.makedirs(OUT, exist_ok=True)
EX = [100639, 102127, 84, 1312, 104152]
MK = ["id", "conditionId", "question", "slug", "outcomes", "outcomePrices", "clobTokenIds", "volumeNum", "liquidityNum", "endDate", "startDate", "closedTime", "umaEndDate", "negRisk", "negRiskMarketID", "feesEnabled",
      "feeType", "feeSchedule", "umaResolutionStatus", "umaResolutionStatuses", "groupItemTitle", "orderPriceMinTickSize", "orderMinSize", "lastTradePrice", "resolutionSource", "createdAt", "sportsMarketType",
      "gameStartTime", "bestBid", "bestAsk", "spread", "closed", "active", "acceptingOrders", "acceptingOrdersTimestamp", "description", "automaticallyResolved", "resolvedBy", "customLiveness", "resolutionMechanism", "volume24hr", "volume1wk"]
EK = ["id", "slug", "title", "negRisk", "endDate", "startDate", "closedTime", "closed", "volume", "liquidity", "openInterest", "createdAt", "resolutionSource"]
iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")


def win(w):
    a, b = w
    p = OUT + a.strftime("%Y%m%d") + "_" + b.strftime("%Y%m%d") + ".jsonl.gz"
    if os.path.exists(p):
        return p, -1
    cur, res = None, {}
    while True:
        q = {"closed": "any", "limit": 100, "volume_min": 500, "end_date_min": iso(a), "end_date_max": iso(b - dt.timedelta(seconds=1)), "exclude_tag_id": EX}
        if cur:
            q["after_cursor"] = cur
        r = get(G, q, timeout=120)
        if "_error" in r:
            print("FAILED", a, b, r, flush=True)
            return p, -2
        ev = r.get("events") or []
        for e in ev:
            x = {k: e.get(k) for k in EK}
            x["tags"] = [t.get("slug") for t in e.get("tags") or []]
            x["series"] = [s.get("slug") for s in e.get("series") or []]
            x["markets"] = [{k: m.get(k) for k in MK if m.get(k) not in (None, "")} for m in e.get("markets") or []]
            res[x["id"]] = x
        cur = r.get("next_cursor")
        if not cur or not ev:
            break
    with gzip.open(p + ".tmp", "wt") as f:
        for x in res.values():
            f.write(json.dumps(x) + "\n")
    os.replace(p + ".tmp", p)
    return p, len(res)


U = dt.timezone.utc
W, t = [], dt.datetime(2026, 5, 1, tzinfo=U)
while t < dt.datetime(2027, 1, 10, tzinfo=U):
    W.append((t, t + dt.timedelta(days=1))); t += dt.timedelta(days=1)
while t < dt.datetime(2029, 6, 1, tzinfo=U):
    W.append((t, t + dt.timedelta(days=15))); t += dt.timedelta(days=15)
W.append((t, dt.datetime(2060, 1, 1, tzinfo=U)))
t0, n = time.time(), 0
with ThreadPoolExecutor(4) as ex:
    for i, (p, k) in enumerate(ex.map(win, W)):
        n += max(k, 0)
        if i % 20 == 0:
            print(i, "of", len(W), os.path.basename(p), k, "events so far", n, round(time.time() - t0), "s", flush=True)
print("DONE", n, "events", round(time.time() - t0), "s", flush=True)
