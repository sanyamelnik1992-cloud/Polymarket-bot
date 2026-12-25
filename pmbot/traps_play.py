"""Bids of 5 and 10 cents in games that are being played ("Ловушки: в игре", reports/177): which markets, which bids. Pure functions and the public list behind them; the
bot = pmbot/bot/traps_play.py.

Somebody sells more than the thin book of a match market holds, the price falls from 20 - 98 cents to a few cents within one order and is back a minute later: a bid that waits
at 5 or 10 cents buys there. Three weeks of all public orders (13 - 19 Oct, 10 - 16 Nov, 8 - 14 Dec 2026; the rule was frozen on the last one before the others were opened).

The exchange may take only so many orders from one wallet, so the markets are ranked by the dollars an hour of play brought in those weeks, by sport and kind of market
(config/traps_play_yield.json, dollars per 100 market-hours: [first two hours, third hour])."""
import json
import os
import re
import time

from . import traps as T
from .config import GAMMA

SPORTS = ("soccer", "basketball", "tennis", "esports", "football", "hockey", "cricket", "ufc", "baseball", "table-tennis", "f1")
YIELD_FILE = os.path.join(os.path.dirname(__file__), "..", "config", "traps_play_yield.json")
GAME = re.compile(r"(.+?-\d{4}-\d\d-\d\d)")
LATE_S = 7200.0            # the second number of the table: from the third hour on


def sport(tags):
    return next((s for s in SPORTS if s in tags), "other")


def game_of(slug):
    """'uae1-sah-alw-2026-12-25-exact-score' -> 'uae1-sah-alw-2026-12-25': all events of one match are one."""
    m = GAME.match(slug)
    return m.group(1) if m else slug


def market_of(m, e, tags):
    """One Gamma market of a match -> the record the bot keeps, None when it cannot be traded or is no match."""
    slug = e.get("slug") or ""
    if not ("games" in tags or e.get("gameId")) or "updown" in slug or "up-or-down" in slug:
        return None
    x = T.market_of(m, e, tags)
    try:
        start = T.parse_ts(m.get("gameStartTime") or e["startTime"])
    except (KeyError, TypeError, ValueError):
        return None
    if x is None:
        return None
    x.update(start=start, sport=sport(tags), what=str(m.get("sportsMarketType") or ""), ev=game_of(slug), fam=sport(tags))
    return x


def fetch_games(get, now, before_s, after_s, limit=20, pause=0.05):
    """Every open market of the matches that started less than `after_s` ago or start within `before_s`. `get(url, params)` -> json."""
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))  # noqa: E731
    out, cur = {}, None
    while True:
        q = {"closed": "false", "limit": limit, "start_time_min": iso(now - after_s), "start_time_max": iso(now + before_s)}
        if cur:
            q["after_cursor"] = cur
        r = get(GAMMA + "/events/keyset", q)
        for e in r["events"]:
            tags = {t.get("slug") for t in e.get("tags") or []}
            for m in e.get("markets") or []:
                x = market_of(m, e, tags)
                if x and now - after_s < x["start"] <= now + before_s:
                    out[x["cid"]] = x
        cur = r.get("next_cursor")
        if not cur or not r["events"]:
            return list(out.values())
        time.sleep(pause)


def load_yield(path=YIELD_FILE):
    with open(path) as f:
        return {k: (float(a), float(b)) for k, (a, b) in json.load(f).items()}


def score(table, m, now):
    """Dollars per 100 hours of this market the bids brought in the study."""
    late = int(now - m["start"] >= LATE_S)
    return table.get(f"{m['sport']}|{m['what']}", table.get(m["sport"], table["other"]))[late]


def highest(hist, s, since):
    """The highest best bid of side `s` (0 / 1) from `since` on, the value that stood at `since` included. hist = [(time, best bid, best ask of outcome 0)], oldest first."""
    top = 0.0
    for t, b, a in reversed(hist):
        top = max(top, b if s == 0 else 1 - a)
        if t <= since:
            break
    return round(top, 4)
