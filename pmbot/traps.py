"""Far bids in quiet markets ("Ловушки", reports/174): which markets, which bids. Pure functions and the public data behind them; the bot = pmbot/bot/traps.py.

Quiet = politics, tech / AI, culture, world, business ... with a scheduled end at least a week away; finance (IPOs, market values, the Fed) joined on 25 Dec after its own
test; no sports, coins, weather, "how many tweets" (tested: not good enough). Only events with $20 000 or more traded: the smaller ones hardly ever fire. Somebody sells
more than such a book holds, the price falls 20 cents within one order and mostly comes back: a bid that waits there buys at that price.

Games (25 Dec, a test of its own): every market of a sports or esports game before it begins, no fights; the bids go ten minutes before the start (fetch_games, expected_game).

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
SEASON, COINS = frozenset("sports esports soccer nfl nba tennis".split()), frozenset("crypto crypto-prices bitcoin ethereum solana".split())
MIN_EVENT = 20000.0        # dollars traded in the whole event so far; events of $2 000 - 20 000 were tested apart: 32 purchases in 84 days, not proven
WINDOW_S = 14 * 86400
# 1, ln(1 + orders with a range >= 10 c), ln(1 + >= 5 c), ln(1 + orders), ln(1 + dollars) / 10, spread (at most 0.3) x 5, ln(1 + hours since the last trade) / 3, best bid,
# 4 (best bid - 0.5)^2: everything of the last 14 days; depth 20 c (research-2026-12-25/sweeps/ms/ranklive.py)
WEIGHTS = (-5.93, 0.25, 0.55, 0.20, -1.58, 1.01, -1.08, 2.30, -1.88)


# ---- games: the study's own words for sport and market type; the rank = a Poisson model of hours to the start, sport, type, dollars so far, price (ms/srank3.py: fitted on
# the 11 days of 2 Oct - 21 Nov; on the 6 later days it expected 86 purchases, 113 came)
NOT_INGAME = frozenset(["mlb"])                     # bids during a game: the one sport that lost on the tapes (16 purchases, -57 %), all the others earned
FIGHTS = frozenset("mma ufc boxing".split())       # their listed start is the first fight of the evening
SPORTS = (("soccer", "soccer"), ("nfl", "nfl"), ("cfb", "cfb"), ("nba", "nba"), ("cbb", "cbb"), ("ncaa-basketball", "cbb"), ("nhl", "nhl"), ("tennis", "tennis"),
          ("esports", "esports"), ("basketball", "basketball"))
LEAGUES = frozenset("nfl cfb nba cbb nhl cwbb mlb".split())
FAMS = LEAGUES | {v for _, v in SPORTS} | {"other"}             # every name `sport_of` can give
FIRST_HALF = ("first_half", "halftime")      # in the name of a kind of market (`typ`): decided when the first half ends
MANY = frozenset(("soccer", "cfb", "cbb"))    # fifty to a hundred markets a game, most of them never swept: served last by the upper ladder when orders are short
HALF_MIN = 35.0            # soccer: that is about 47 minutes after the listed start; the last bids of a ladder with `until_fams` leave these markets so many minutes after it (reports/207)
G_CONST, G_TRADED, G_USD, G_BEST = -7.615 + 0.276, 0.876, -0.081 / 5, 0.507
G_HOURS = ((1, 0.0), (3, -0.264), (6, -0.997), (12, -1.304), (24, -1.344), (1e9, -2.09))
G_SPORT = {"esports": 1.823, "tennis": 1.213, "nba": 0.940, "soccer": -1.068, "nfl": -0.221, "cfb": -1.163, "cbb": -0.066, "mlb": 0.362, "nhl": 0.002, "basketball": 0.118}
G_TYPE = {"moneyline": 1.365, "child_moneyline": 1.594, "points": 1.278, "rebounds": 1.022, "assists": 0.311, "threes": 0.329, "totals": -0.230, "spreads": 0.211,
          "map_handicap": 0.734}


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


def family(tags, extra=False):
    """"quiet", "finance" or None = not ours. `extra` (paper only): "crypto" and "season" (sports and esports markets that are not one game): they earned on both periods of the
    history, but their proof missed the bar (30 - 83 purchases each), so they are watched without money."""
    t = set(tags)
    if t & CORE and not t & NOT:
        return "quiet"
    if t & FINANCE and not t & NOT_FINANCE:
        return "finance"
    if not extra or t & {"games", "up-or-down", "elon-tweets", "tweets-markets", "mention-markets"}:
        return None
    return "season" if t & SEASON else "crypto" if t & COINS else None


def fetch_universe(get, now, end_days=7.0, min_volume=2000.0, min_event=MIN_EVENT, pause=0.2, extra=False):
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
            fam = family(tags, extra)
            if not fam:
                continue
            for m in e.get("markets") or []:
                x = market_of(m, e, tags)
                if x and x["end"] >= now + end_days * 86400 and x["vol"] >= min_volume and x["evol"] >= min_event:
                    x["fam"] = fam
                    out.append(x)
        cur = r.get("next_cursor")
        if not cur or not r["events"]:
            return out
        time.sleep(pause)


def sport_of(slug, tags):
    lg = slug.split("-")[0]
    return lg if lg in LEAGUES else next((v for k, v in SPORTS if k in tags), "other")


def fetch_games(get, now, ahead_h=48.0, cut_s=600.0, pause=0.1):
    """Every open market of the games that begin within `ahead_h` hours -> the records of market_of(); `end` = the moment our bids must be gone (`cut_s` before the listed
    start), `start`, `typ`; `fam` = the sport, `ev` = the game (one game has several event pages). A game the exchange already calls live is left out, whatever its listed start."""
    out, cur, iso = [], None, lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    while True:
        q = {"closed": "false", "limit": 50, "tag_slug": "games", "start_time_min": iso(now), "start_time_max": iso(now + ahead_h * 3600)}
        if cur:
            q["after_cursor"] = cur
        r = get(GAMMA + "/events/keyset", q)
        for e in r["events"]:
            tags = {t.get("slug") for t in e.get("tags") or []}
            if tags & FIGHTS or e.get("live") or e.get("ended"):
                continue
            for m in e.get("markets") or []:
                x = market_of({**m, "endDate": m.get("endDate") or e.get("startTime")}, e, ())
                try:
                    start = parse_ts(m.get("gameStartTime") or e["startTime"])
                except (KeyError, TypeError, ValueError):
                    continue
                if x and now + cut_s < start < now + ahead_h * 3600:
                    x.update(end=start - cut_s, start=start, typ=m.get("sportsMarketType") or "", fam=sport_of(e["slug"], tags), ev=str(e.get("gameId") or e["slug"]))
                    out.append(x)
        cur = r.get("next_cursor")
        if not cur or not r["events"]:
            return out
        time.sleep(pause)


def fetch_ingame(get, now, back_h=14.0, max_volume=100000.0, tags=("esports",), pause=0.1):
    """Every open market of the games that are being played: listed start within the last `back_h` hours (or the next two minutes), less than `max_volume` dollars traded so far; also after
    the final whistle, until the exchange closes the market -> records like fetch_games(); `end` = a day after the start (the exchange closes the market itself)."""
    out = {}
    for tag in tags:
        for x in _ingame_of(get, now, back_h, max_volume, tag, pause):
            out.setdefault(x["cid"], x)                        # a game can have several of the tags
    return list(out.values())


def held_s(m):
    """How many seconds the exchange holds a taker's order in this market before it can trade: 1 in every sport of autumn 2026 but the NBA (0). In that second a maker can still take his bid off
    (docs.polymarket.com/concepts/order-lifecycle, reports/185)."""
    try:
        return float(m.get("secondsDelay") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _ingame_of(get, now, back_h, max_volume, tag, pause):
    out, cur, iso = [], None, lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    while True:
        q = {"closed": "false", "limit": 50, "tag_slug": tag, "start_time_min": iso(now - back_h * 3600), "start_time_max": iso(now + 120)}
        if cur:
            q["after_cursor"] = cur
        r = get(GAMMA + "/events/keyset", q)
        for e in r["events"]:
            tags = {t.get("slug") for t in e.get("tags") or []}
            if "games" not in tags or tags & FIGHTS or tags & NOT_INGAME:
                continue
            for m in e.get("markets") or []:
                x = market_of({**m, "endDate": m.get("endDate") or e.get("startTime")}, e, ())
                try:
                    start = parse_ts(m.get("gameStartTime") or e["startTime"])
                except (KeyError, TypeError, ValueError):
                    continue
                if x and x["vol"] < max_volume and now - back_h * 3600 <= start <= now + 120:
                    x.update(end=start + 86400, start=start, typ=m.get("sportsMarketType") or "", fam=sport_of(e["slug"], tags), ev=str(e.get("gameId") or e["slug"]))
                    x["hold"] = held_s(m)
                    out.append(x)
        cur = r.get("next_cursor")
        if not cur or not r["events"]:
            return out
        time.sleep(pause)


# ---- the short "Up or Down" markets (reports/182): the exchange lists them a day ahead and names them by the second their window opens: hype-updown-5m-1798237500
UPDOWN_S = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400}
UPDOWN_THIN = frozenset("xau xag wti natgas zec hype bnb doge xrp".split())       # the ones that passed; BTC, ETH and SOL did not (a book that empties there is news)


def updown_slugs(now, assets, periods, ahead_s=900.0):
    """{slug: (asset, period, start of the window)} of every window that is open or opens within `ahead_s` seconds. The four-hour ones follow New York time (1, 5, 9 ... UTC in winter, 0, 4, 8
    ... in summer): both are asked for, the exchange has one of them."""
    out = {}
    for p in periods:
        n = UPDOWN_S[p]
        for shift in (0, 3600) if p == "4h" else (0,):
            t = int((now - shift) // n) * n + shift
            while t <= now or t < now + ahead_s:
                out.update({f"{a}-updown-{p}-{t}": (a, p, t) for a in assets})
                t += n
    return out


def fetch_updown(get, now, assets, periods, ahead_s=900.0, chunk=50):
    """The markets of those windows -> records like fetch_ingame(): `start` = the moment our bids may go in (`ahead_s` before the window opens), `end` = the end of the window, `typ` = its length,
    `fam` = the asset, `ev` = the market itself."""
    want, out = updown_slugs(now, assets, periods, ahead_s), []
    names = sorted(want)
    for k in range(0, len(names), chunk):
        r = get(GAMMA + "/markets", {"slug": names[k:k + chunk], "limit": 100})
        for m in r if isinstance(r, list) else r.get("data") or r.get("markets") or []:
            a, p, t = want.get(m.get("slug"), ("", "", 0))
            x = market_of(m, {"slug": m["slug"]}, ()) if a else None
            if x and [n.lower() for n in x["names"]] == ["up", "down"]:
                x.update(start=t - ahead_s, end=t + UPDOWN_S[p], typ=p, fam=a, ev=m["slug"])
                out.append(x)
    return out


# ---- all the other kinds of markets in their last week (reports/183)
WIDE_DAYS = 6.9            # the listed end at most so many days away: the bot of the quiet markets stops at seven days, and two bots in one market would take each other's orders for their own
KINDS = (("fights", {"ufc", "mma", "boxing"}), ("mentions", {"mention-markets"}), ("tweets", {"elon-tweets", "tweets-markets"}), ("updown", {"up-or-down"}),
         ("crypto", {"crypto-prices", "bitcoin", "ethereum", "solana", "xrp", "crypto"}), ("finance", {"finance", "stocks", "commodities", "equities", "indices", "fed-rates"}),
         ("sport", {"sports", "esports"}), ("weather", {"weather"}), ("politics", {"politics", "geopolitics", "world", "elections", "trump"}),
         ("culture", {"pop-culture", "movies", "music", "awards", "culture", "youtube"}), ("tech", {"tech", "ai", "science", "business", "economy"}))
KINDS_LIVE = frozenset("mentions tweets updown crypto sport culture finance politics".split())          # passed their tests; tech earned nothing in its last week, weather lost
KINDS_EARLY = frozenset({"finance", "politics"})      # these passed only while more than twelve hours are left to the listed end and $300 had been traded: later the price falls on news and closing prices
EARLY_S, EARLY_USD = 12 * 3600, 300
KINDS_JUMPY, JUMPY_S = frozenset({"crypto", "updown"}), 3600       # in the last hour the price of these jumps with the coin, and whoever is faster sells to the bid that still stands: 71 days of public trades show no
                                                                  # income there (10 purchases, +$74), and what is sold only because our bid stands they cannot show
NOT_WIDE = frozenset("games daily-temperature 5M 15M 1H 4H 5m 15m 1h 4h hourly".split())      # single games and the short Up / Down markets have bots of their own


def kind_of(tags):
    """The kind of a market by the tags of its event (the first that fits, in the order of the research), "" = not one of these."""
    t = set(tags)
    return "" if t & NOT_WIDE else next((k for k, w in KINDS if t & w), "other")


def fetch_wide(get, now, kinds, max_volume=1e6, pause=0.1):
    """Every open market of these kinds whose listed end is less than WIDE_DAYS away (or passed less than a day ago: many are traded until somebody decides them), with $20 or more traded, some of
    it in the last 24 hours -> records like fetch_ingame(): `start` = 0 (the bids may go in at once), `end` = a day after the listed end (the exchange closes the market itself), for KINDS_EARLY twelve
    hours before it (no bid outlives that moment), `typ` = the kind."""
    out, cur, iso = [], None, lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    while True:
        q = {"closed": "false", "limit": 100, "volume_min": 20, "end_date_min": iso(now - 86400), "end_date_max": iso(now + WIDE_DAYS * 86400)}
        if cur:
            q["after_cursor"] = cur
        r = get(GAMMA + "/events/keyset", q)
        for e in r["events"]:
            kind = kind_of([t.get("slug") for t in e.get("tags") or []])
            if kind not in kinds:
                continue
            for m in e.get("markets") or []:
                x = market_of(m, e, ())
                if x and 20 <= x["vol"] < max_volume and float(m.get("volume24hr") or 0) > 0 and now - 86400 <= x["end"] <= now + WIDE_DAYS * 86400:
                    end = x["end"] - EARLY_S if kind in KINDS_EARLY else max(x["end"], now) + 86400
                    if kind not in KINDS_EARLY or (end > now and x["vol"] >= EARLY_USD):
                        x.update(start=0.0, listed=x["end"], end=end, typ=kind, fam=kind)
                        out.append(x)
        cur = r.get("next_cursor")
        if not cur or not r["events"]:
            return out
        time.sleep(pause)


# ---- the daily temperature of the cities, bids on "No" only (reports/192, 208)
TEMP, TEMP_SLUGS = "temperature", ("highest-temperature-", "lowest-temperature-")      # the kind of these markets in `kinds`, by itself in its bot; the names of their events
TEMP_DAYS = 3.2            # the markets of a day open two to three days before it, and all of them are listed to end at 12:00 UTC of the day
TEMP_AFTER_S = 86400       # the bids go a day after that at the latest. The exchange closes a market when the city's day is over: half of them within 11 hours, 97 of 100 within 24, and then it leaves this list; half of the
                           # income lies in those hours, the afternoon of America (reports/208, test 4)


def fetch_temperature(get, now, max_volume=1e6, pause=0.1):
    """Every open market "Highest / Lowest temperature in CITY on DATE" -> records like fetch_wide(): `start` = 0, `listed` = the listed end, `end` = TEMP_AFTER_S after it, `typ` = `fam` = TEMP. There is no $20 a day here
    as in fetch_wide(): a new market is swept too, and the busiest ones get the places anyway."""
    out, cur, iso = [], None, lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    while True:
        q = {"closed": "false", "limit": 100, "tag_slug": "weather", "end_date_min": iso(now - TEMP_AFTER_S), "end_date_max": iso(now + TEMP_DAYS * 86400)}
        if cur:
            q["after_cursor"] = cur
        r = get(GAMMA + "/events/keyset", q)
        for e in r["events"]:
            for m in (e.get("markets") or []) if str(e.get("slug")).startswith(TEMP_SLUGS) else []:
                x = market_of(m, e, ())
                if x and x["vol"] < max_volume and [n.lower() for n in x["names"]] == ["yes", "no"] and now < x["end"] + TEMP_AFTER_S:
                    x.update(start=0.0, listed=x["end"], end=x["end"] + TEMP_AFTER_S, typ=TEMP, fam=TEMP)
                    out.append(x)
        cur = r.get("next_cursor")
        if not cur or not r["events"]:
            return out
        time.sleep(pause)


def expected_game(m, hours, best):
    """Purchases a day a bid 20 c under `best` can expect in a market of fetch_games(), `hours` before its start."""
    x = G_CONST + next(w for h, w in G_HOURS if hours <= h) + G_SPORT.get(m["fam"], 0.0) + G_TYPE.get(m["typ"], 0.0) + G_BEST * (best - 0.5)
    return math.exp(x + (G_TRADED + G_USD * math.log1p(m["vol"]) if m["vol"] > 0 else 0.0))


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
