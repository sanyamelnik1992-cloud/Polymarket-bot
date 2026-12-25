"""Far bids in quiet markets ("Ловушки", reports/174): which markets, which bids. Pure functions and the public data behind them; the bot = pmbot/bot/traps.py.

Quiet = politics, tech / AI, culture, world, business ... with a scheduled end at least a week away; finance (IPOs, market values, the Fed) joined on 25 Dec after its own
test; no sports, coins, weather, "how many tweets" (tested: not good enough). Only events with $20 000 or more traded: the smaller ones hardly ever fire. Somebody sells
more than such a book holds, the price falls 20 cents within one order and mostly comes back: a bid that waits there buys at that price.

Which bids: the exchange takes only so many orders from one wallet, so they are ranked by the fills a day they can expect, a Poisson model of what the tape knew the
evening before (WEIGHTS: fitted on 1 Oct - 25 Nov 2026, judged on 26 Nov - 23 Dec). By far the best sign: the market was swept in the last 14 days."""
import json
import math
import time

from .config import DATA, GAMMA

CORE = frozenset("politics geopolitics pop-culture tech business economy ai science world elections".split())
NOT = frozenset("""sports games esports crypto crypto-prices up-or-down weather soccer nfl nba tennis bitcoin ethereum solana stocks finance commodities equities
elon-tweets tweets-markets mention-markets fed-rates""".split())
FINANCE = frozenset("finance stocks commodities equities fed-rates".split())
NOT_FINANCE = NOT - FINANCE - {"weather"}
MIN_EVENT = 20000.0        # dollars traded in the whole event so far; events of $2 000 - 20 000 were tested apart: 32 purchases in 84 days, not proven
WINDOW_S = 14 * 86400
# 1, ln(1 + orders with a range >= 10 c), ln(1 + >= 5 c), ln(1 + orders), ln(1 + dollars) / 10, spread (at most 0.3) x 5, ln(1 + hours since the last trade) / 3, best bid,
# 4 (best bid - 0.5)^2: everything of the last 14 days; depth 20 c (research-2026-12-25/sweeps/ms/ranklive.py)
WEIGHTS = (-5.93, 0.25, 0.55, 0.20, -1.58, 1.01, -1.08, 2.30, -1.88)


def parse_ts(s):
    """'2026-12-31T00:00:00Z' -> unix seconds."""
    import calendar
    return calendar.timegm(time.strptime(s[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S"))


def market_of(m, e, tags):
    """One Gamma market of an event -> the record the bot keeps, None when it cannot be traded or its fields are broken."""
    try:
        if m.get("closed") or not m.get("active") or not m.get("acceptingOrders") or not m.get("enableOrderBook"):
            return None
        yes, no = json.loads(m["clobTokenIds"])
        names = json.loads(m.get("outcomes") or '["Yes", "No"]')
        return {"cid": m["conditionId"], "tok": [str(yes), str(no)], "slug": m["slug"], "ev": e["slug"], "title": m.get("question") or e.get("title") or m["slug"],
                "names": [str(x) for x in names], "end": parse_ts(m.get("endDate") or e["endDate"]), "vol": float(m.get("volumeNum") or 0.0),
                "bid": float(m.get("bestBid") or 0.0), "ask": float(m.get("bestAsk") or 1.0), "tick": float(m.get("orderPriceMinTickSize") or 0.01),
                "min": float(m.get("orderMinSize") or 5), "fee": float((m.get("feeSchedule") or {}).get("rate") or 0.0), "fam": family(tags), "evol": float(e.get("volume") or 0.0)}
    except (KeyError, TypeError, ValueError):
        return None


def family(tags):
    """"quiet", "finance" or None = not ours."""
    t = set(tags)
    if t & CORE and not t & NOT:
        return "quiet"
    return "finance" if t & FINANCE and not t & NOT_FINANCE else None


def fetch_universe(get, now, end_days=7.0, min_volume=2000.0, min_event=MIN_EVENT, pause=0.2):
    """Every open quiet or finance market that ends at least `end_days` from now, has traded `min_volume` dollars and stands in an event with `min_event` dollars.
    `get(url, params)` -> json."""
    out, cur = [], None
    first = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + end_days * 86400))
    while True:
        q = {"closed": "false", "limit": 50, "volume_min": int(max(min_event, min_volume)), "end_date_min": first}
        if cur:
            q["after_cursor"] = cur
        r = get(GAMMA + "/events/keyset", q)
        for e in r["events"]:
            tags = [t.get("slug") for t in e.get("tags") or []]
            if not family(tags):
                continue
            for m in e.get("markets") or []:
                x = market_of(m, e, tags)
                if x and x["end"] >= now + end_days * 86400 and x["vol"] >= min_volume and x["evol"] >= min_event:
                    out.append(x)
        cur = r.get("next_cursor")
        if not cur or not r["events"]:
            return out
        time.sleep(pause)


def orders_of(rows):
    """The public trades of some markets (data-api v2, taker_only=false: in one transaction the first row is the taker, the others the makers it met) ->
    {condition id: [(time, direction, first level, worst level, dollars)]}, oldest first. Prices are YES prices; direction +1 lifts the asks, -1 hits the bids."""
    out, g, key = {}, [], None

    def close():
        if len(g) < 2:
            return
        t = g[0]
        up = (t["side"] == "BUY") == (int(t["outcome_index"]) == 0)
        lv = [(float(x["price"]) if int(x["outcome_index"]) == 0 else 1 - float(x["price"]), float(x["size"])) for x in g[1:]]
        ps = [p for p, _ in lv]
        first, worst = (min(ps), max(ps)) if up else (max(ps), min(ps))
        usd = sum(n * ((1 - p) if up else p) for p, n in lv)
        out.setdefault(t["condition_id"].lower(), []).append((int(t["timestamp"]), 1 if up else -1, round(first, 4), round(worst, 4), usd))
    for x in rows:
        k = (x["condition_id"], x["transaction_hash"])
        if k != key:
            close()
            g, key = [], k
        g.append(x)
    close()
    for v in out.values():
        v.sort(key=lambda o: o[0])
    return out


def features(orders, now):
    """(k10, k5, orders, dollars, hours since the last one) of the last 14 days."""
    a = [o for o in orders if o[0] > now - WINDOW_S]
    r = [abs(o[3] - o[2]) for o in a]
    last = max((o[0] for o in orders), default=now - WINDOW_S)
    return sum(x >= 0.10 - 1e-9 for x in r), sum(x >= 0.05 - 1e-9 for x in r), len(a), sum(o[4] for o in a), max(0.0, (now - last) / 3600)


def expected_fills(f, best, spread, w=WEIGHTS):
    """Fills a day a bid 20 c under `best` can expect."""
    k10, k5, n, usd, age = f
    x = (1.0, math.log1p(k10), math.log1p(k5), math.log1p(n), math.log1p(usd) / 10, min(max(spread, 0.0), 0.3) * 5, math.log1p(age) / 3, best, 4 * (best - 0.5) ** 2)
    return math.exp(sum(a * b for a, b in zip(w, x)))


def fetch_orders(get, cids, now, since=None, pause=0.05, pages=60, workers=4):
    """orders_of() of many markets since `since` (default: 14 days ago): 20 markets a request, 1 000 rows a page, newest first. A few requests at a time: the first read
    of ~1 500 markets is several hundred pages."""
    from concurrent.futures import ThreadPoolExecutor
    since = now - WINDOW_S if since is None else since

    def one(part):
        rows, cur = [], None
        for _ in range(pages):
            q = {"condition": ",".join(part), "limit": 1000, "taker_only": "false", "start": int(since)}
            if cur:
                q["cursor"] = cur
            r = get(DATA + "/trades", q)
            rows += r["data"]
            cur = r["pagination"].get("next_cursor")
            time.sleep(pause)
            if not cur or not r["pagination"].get("has_more") or not r["data"] or r["data"][-1]["timestamp"] < since:
                break
        return {c: [o for o in v if o[0] >= since] for c, v in orders_of(rows).items()}
    out = {}
    with ThreadPoolExecutor(workers) as ex:
        for d in ex.map(one, [cids[k:k + 20] for k in range(0, len(cids), 20)]):
            out.update(d)
    return out


def choose(cands, max_bids, max_event):
    """cands = [(score, event, id)] -> the ids of the best `max_bids`, at most `max_event` of one event, best first."""
    out, n = [], {}
    for s, ev, i in sorted(cands, key=lambda c: (-c[0], str(c[2]))):
        if n.get(ev, 0) < max_event:
            n[ev] = n.get(ev, 0) + 1
            out.append(i)
            if len(out) >= max_bids:
                break
    return out


def bid_price(best, depth):
    """Whole cents, `depth` under the best bid; None when that is under a cent."""
    p = math.floor((best - depth) * 100 + 1e-6) / 100
    return p if p >= 0.01 - 1e-9 else None
