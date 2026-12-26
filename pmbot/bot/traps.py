"""Far bids in quiet markets ("Ловушки", reports/174). Paper mode on real books, and the same code with real orders.

The rule (research of 25 Dec 2026; written down before the test, passed on 4 034 markets nobody had looked at, then recomputed on all 13 351 markets a live bot meets;
finance passed the same test apart):
  1. quiet and finance markets (pmbot/traps.py), best bid of the side 10 - 90 cents: a post-only bid rests 20 cents under the best bid of its side and follows it;
  2. somebody sells more than the book holds, the bid is filled: the other bids of that market are pulled, all shares are offered at the old best bid
     (our price + 20 cents);
  3. what is not sold after 72 hours goes to the best bid. One position a market.
On the tape, 5 shares, every market quoted: 1 Oct - 25 Nov 638 purchases, +8.7 c a share, $4.7 a day; 26 Nov - 23 Dec 362 purchases, +10.6 c, $6.5; 20 - 25 % of them lose.
With the best 1 000 bids, at most 4 of one event: $2.5 / $3.3 a day; with the best 300 $1.4 / $2.4.

what = "games" is the same rule before sports and esports games (tested apart, 17 days: 18 - 20 purchases a day, +8 / +10 c a share at 5 shares when held to the result):
every bid goes ten minutes before the listed start and expires then even if this program is dead, what was not sold by then goes to the best bid, one purchase a market.

Money: the exchange counts the balance for each market separately, so one balance stands behind bids of many markets (25 Dec: wallets were seen with 1.5 - 3.8 times
their cash resting). That also means: many bids filled at the same moment cost more than `max_positions_usd`. What holds that back: at most `max_event` bids of one event, and
every bid is pulled the moment the open positions reach the limit.

The bid follows the book: pulled at once when it stands closer to the best bid than depth - near, raised only when the higher best bid has held for `calm_s`.
Every order is cancelled by its id; NOTHING here calls cancel-all (shared wallet). The bids expire by themselves (`ttl_s`), which is the dead-man switch: this bot sends
no order heartbeat, because the exchange knows one heartbeat a key and "Заявки заранее" sends it."""
import asyncio
import collections
import contextvars
import glob
import json
import logging
import math
import os
import random
import re
import time
from dataclasses import dataclass, field, fields

import requests

from .. import traps as T
from ..config import CLOB, GAMMA
from ..http import get_json
from .bookfeed import BookFeed, PollFeed
from .conn import keep_fresh
from .live import LiveGateError, TakerLiveBroker, check_env, check_geoblock
from .maker_live import UNKNOWN_PLACE, LiveOrder, MakerLiveBroker, MakerLiveCfg, sdk_logger
from .watch import Watch

log = logging.getLogger("pmbot.traps")

FAR_END = 4e9              # "the window" of a token: it never ends
SETTLE_S = 3.0             # a bid is placed only when the best bid has stood still this long
PART_S = 120.0             # a purchase under the exchange's minimum lot waits this long for the rest of its order
DUST = 0.009
SUNK, SUNK_S = 0.02, 120.0  # nobody bids more than this for the side of a purchase, for so long: its money is lost, whatever day the market closes
LIVE_EVENT = 4             # paper: every candidate also gets the place it would have in a live list with at most this many bids of an event
FRESH = {"askp": 0.0, "next": 0, "no": 0, "lowered": 0,      # how the sale of a position goes: price of the ask, no try before, refusals in a row, last lowered;
         "last": 0, "look": 0, "up": 0, "miss": 0, "was": None}      # `offer`: last purchase, no look at the book before, since when the others ask more, looks without an answer in a row, our
                                                               # offer before this one [price, shares, until]
OFFER_S, OFFER_UP_S, OFFER_TTL_S, OFFER_OLD_S = 2.0, 5.0, 600, 10.0      # `offer`: the book is read so often; ours goes up only after the others have asked more for so long; an offer runs out by
                           # itself; a book that is late can still show the one we have taken off: so long it is nobody else's
CAP_S = 21600.0            # the exchange said "no more" ("open order limit reached", "not enough balance"): no attempt above the new number for six hours
META_S = 6 * 3600          # the library may remember a market for so long (its own limit: ten minutes)
LATE_S = 2.0               # a stream so far behind the exchange's clock is worth nothing: every bid goes until it has caught up
TWICE_S = 5.0              # the second look into the wallet before shares nobody has told of are believed to be ours
LOOK_S = 1.5               # an order that was gone when we cancelled it: the account stream has so long to tell a purchase, then the wallet is asked
ORDERS = contextvars.ContextVar("orders", default=False)      # True in a task that sends a new order: the exchange says "remaining" of the orders to it, of the cancels to the others
LOW, SPARE, SPARE_WAIT, FAST, SLOW, HEARD_S = 10, 25, 45, 0.3, 3.0, 1.0      # Traps.gap_s: orders that may go at once (60 at rest, 40 more a second)
SMALL, CANCELS_S = 20, 80.0      # bids during games: cancels in one request; what the exchange allows in a second (docs.polymarket.com, "trading rate limits", the lowest tier)
CHUNK, PACE_S = 50, 1.4    # the exchange takes 120 cancels at once from a wallet and 80 a second after that; after an update two bots of this wallet pull their bids at the same time (25 Dec: "rate limited")
OLD_S = 5.0                # ingame: "the price before the sweep" = the highest best bid of the last five seconds
MASS = 30                  # so many orders gone at the same look = the exchange took them all (the heartbeat of another bot of this key ended), not one of ours was filled
FULL_S = 90.0              # bots that share their places (`together`): no new bid for so long after "open order limit reached", then the ladders have made room
HOT = 0.95                 # of live.max_orders_hour: no new bids above that share of the runaway guard
WATCHED = 2500             # markets the process beside the bot follows (watch.py), more only when more of them have bids of ours
ROUND_S, PARTS = 5.0, 20   # every place is looked at once in so many seconds; bids during games: in so many parts, thousands of places at one go hold the loop, and a bid that has to go waits for it (reports/203)
SWEEP_S = 600.0            # the orders of the last two hours (a hundred thousand of them) are looked through this often, not every five seconds
LEAVE = 50                 # places the other live bots of this wallet get when the exchange counts the orders of the whole account


@dataclass
class TrapCfg:
    """[traps] of config/traps*.toml."""
    depth: float = 0.20              # under the best bid of the side; also what the sale asks for
    near: float = 0.02               # a bid closer than depth - near is pulled at once
    far: float = 0.03                # a bid further than depth + far for calm_s is raised
    calm_s: float = 120.0
    lo: float = 0.10                 # best bid of the side. ingame: no bid rests under a side that is cheaper than this, whatever `gap` allows (reports/193); `hi` is for the bids that wait
    hi: float = 0.90
    shares: float = 5.0              # one bid; with `rungs` the smallest one
    rungs: list = field(default_factory=list)      # a ladder: [[depth, dollars], ...], the first depth = `depth`; each bid is so many dollars of shares (at least `shares`, at most live.max_shares)
    cheap: list = field(default_factory=list)      # quiet, games: [[price, dollars], ...] = bids at fixed low prices, beside `rungs` or (rungs = []) alone; each rests only while the best bid of its side
                                     # is at least `gap` above it. What they buy is sold like the rest, at the old best bid (reports/179)
    max_bids: int = 300
    max_sides: int = 100000          # of so many market sides at most (a ladder has several bids in each)
    max_event: int = 4               # sides of one event at the same time
    max_event_positions: int = 3     # no new bid in an event with so many open positions
    min_volume: float = 2000.0       # dollars traded so far
    min_event: float = T.MIN_EVENT   # the same for the whole event
    end_days: float = 7.0
    hold_h: float = 72.0
    max_positions_usd: float = 40.0  # open positions at cost: above it every bid is pulled
    test_since: str = "2026-12-25"   # a new date = a new test: a human decision
    test_stop: float = 15.0          # no new bid after this realized loss
    test_limit: float = 40.0         # realized loss + open positions never go over this by a new bid
    feed_max_age_s: float = 60.0
    universe_every_s: float = 900.0
    rank_every_s: float = 21600.0
    ramp_from: int = 100000          # so many bids at once after a start, then ramp_per_min more every minute: time to see that the exchange and the other bots mind nothing
    ramp_per_min: float = 0.0
    what: str = "quiet"              # "quiet" = quiet and finance markets; "games" = sports and esports before the game
    ahead_h: float = 48.0            # games: markets of the games that begin within so many hours
    cut_s: float = 600.0             # games: every bid is gone and every purchase is sold so many seconds before the listed start
    skip_types: list = field(default_factory=list)      # games: kinds of markets without a bid (the exchange's `sportsMarketType`), reports/181
    rank_event: int = LIVE_EVENT     # paper: the cap of bids an event in the list a purchase is placed in (`rank`)
    parallel: int = 2                # paper: orders on their way at the same time
    extra: bool = False              # paper: also crypto and season markets (T.family), marked and outside the exam
    pull_s: float = 1.0              # ingame: a bid goes when the best bid was too near for so long (0 with the stream = at once, see on_best): quotes flicker all the time in a game (without it: 250 cancels a minute for 500 bids), and
                                     # a purchase right after the book fell is no loss either (real purchases of three wallets of this kind: +40 % on 4 683 of them)
    no_x: float = 1.0                # quiet, games: this share of the dollars in bids on the second side ("No"): one piece of news ends a "No" at that moment and every bid on it is sold to (reports/187)
    gap: float = 0.20                # ingame: `rungs` = [[price, dollars], ...], cheaper and cheaper; a bid rests only while the best bid of its side is at least so much above it (the same for `cheap`)
    poll_s: float = 0.0              # ingame, live: the best prices are asked every so many seconds (PollFeed) instead of following every change of every book; 0 = follow
    watch: bool = False              # ingame, live, with poll_s: a process of its own follows the stream of the markets with our bids and tells a fall of the price at once (watch.py, reports/184)
    patience_s: float = 0.05         # with `watch`: so long the price has to stay under the line of a bid; 0 = the first word counts (the short markets of coins: nobody holds an order back there, reports/200)
    tape: str = ""                   # with `watch`: the folder in data/ where the process that follows the stream writes the best prices and the trades down, for the research (watch.Tape)
    unheld: float = 1.0              # ingame: this share of the dollars in markets where the exchange does not hold a taker's order for a second (the NBA): nobody is quick enough there (reports/185); 0 = no bids in them at all; the ladders with a `role` 0 or 1 (reports/201)
    high: float = 0.0                # ingame: where the best bid of a side is at least this (0 = nowhere), its bids are
    high_x: float = 1.0              # so many times the dollars: the higher the price before one order runs through the book, the oftener it comes back (reports/186)
    back: float = 0.0                # ingame: what was bought is sold as soon as the best bid is back at this share of its old value (0 = always held to the end)
    back_h: float = 14.0             # ingame: games that began at most so many hours ago
    max_volume: float = 100000.0     # ingame: markets that have traded less than this
    tags: list = field(default_factory=lambda: ["esports"])      # ingame: the exchange's tags of the games
    assets: list = field(default_factory=list)      # ingame: no games at all, but the short "Up or Down" markets of these coins and commodities (T.fetch_updown, reports/182), windows of
    periods: list = field(default_factory=lambda: list(T.UPDOWN_S))      # these lengths; the bids go in
    ahead_s: float = 900.0           # so long before the window opens, and are taken off
    stop_s: float = 10.0             # so long before it ends
    kinds: list = field(default_factory=list)       # ingame: no games, but all the other markets of these kinds in their last week (T.fetch_wide, reports/183); ["temperature"] = the daily temperature of the
                                     # cities (T.fetch_temperature, reports/208), a bot of its own
    sides: list = field(default_factory=lambda: [0, 1])      # ingame: the sides of a market that get bids; [1] = only the second one ("No")
    neighbours: list = field(default_factory=list)  # state files of the live bots that can have shares in the same markets: a market where the bot of the quiet markets still holds something is
                                     # left alone, and shares of the others are never taken for a purchase of ours
    together: int = 0                # quiet, games: all bids of the traps bots of this wallet together (0 = everybody for himself). The bids during games are worth the most, so their bot takes
    yields_to: str = ""              # its places first (it writes how many it needs into this file), and this one has
    portion: float = 0.5             # so much of what is left
    orders_file: bool = False        # live: placed and cancelled bids go into files of their own (OrderLog), not into the journal
    role: str = ""                   # ingame: "mid" = a second ladder during games beside the first one, dearer bids with their own money, limits and pace (reports/195); "top" = a third one above it (reports/196)
    offer: float = 0.0               # ingame: above 0 = what was bought is offered at the best price of the other sellers less a cent and follows it, never under this share of the price before the fall (reports/196).
                                     # Less than five shares cannot be offered: they are sold by `back`
    skip_fams: list = field(default_factory=list)       # ingame: sports without a bid (T.sport_of)
    gap_fams: dict = field(default_factory=dict)        # ingame: sport -> a gap of its own, wider than `gap`
    until_fams: dict = field(default_factory=dict)      # ingame: sport -> minutes after the listed start of the game from which none of its markets has a bid any more (soccer: the markets of the first half
                                     # from T.HALF_MIN on). Near the end one goal decides, everybody sells on it, and the second and third seller reach bids of 30 cents and more (reports/207)
    pace: float = 0.0                # live: new bids a second at most; 0 = Traps.PACE. All live bots of the wallet together stay under the 40 a second the exchange takes (tests/test_traps_top.py adds up the settings)
    slack: float = 0.02              # ingame: a bid that rests stays until the best bid of its side is so far under its line. The quotes of thin markets come and go; more slack = fewer orders for the same bids (reports/198)


@dataclass
class Config:
    traps: TrapCfg
    live: MakerLiveCfg
    mode: str
    journal_dir: str
    state_file: str
    kill_file: str = "STOP"


# what a live config may ask for at most. Every number is a human decision (CLAUDE.md: no [risk] limit is raised without the owner's word)
# 25 Dec 2026, 10 shares instead of 5 and the games with real money; the dollars at stake stayed as they were ($40 bought at once, the test stops at -$15). The owner:
# "если ты уверен и все проверил я даю тебе разрешение запускать все на деньги, делай, запускай больше акций"
# The same evening the ladder ("ты можешь делать все что захочешь, анализируй чужие кошельки ... но выйди на прибыль"): several bids in a market side, together at most `ladder_usd`; the
# limits in dollars are still those of the afternoon. One sweep through a whole ladder can pass max_positions_usd and test_stop by that much.
CAPS = {"quiet": {"shares": 10.0, "max_bids": 5500, "max_event": 8, "max_event_positions": 3, "max_positions_usd": 40.0, "test_stop": 15.0, "test_limit": 40.0, "ladder_usd": 37.5},
        "games": {"shares": 10.0, "max_bids": 9000, "max_event": 40, "max_event_positions": 2, "max_positions_usd": 40.0, "test_stop": 15.0, "test_limit": 40.0, "ladder_usd": 27.5},
        # the same evening, bids during a game (reports/177), started with $1 a bid, $40 and -$15; two hours later more dollars on the cheap prices (reports/178: a stranger's wallet made $15 044
        # in 45 days with bids of $20 at 1 - 4 cents): $60 bought at once, the test stops at -$30. 25 Dec 21:15 UTC, $10 instead of $5 at 6 and 3 cents ("неделя-2 долго брат уже нужно"): a ladder of $24, the
        # $60 and the -$30 as before (reports/179)
        "ingame": {"shares": 5.0, "max_bids": 10000, "max_event": 400, "max_event_positions": 6, "max_positions_usd": 60.0, "test_stop": 30.0, "test_limit": 60.0, "ladder_usd": 24.0},
        # 25 Dec, night: the same bids in the short "Up or Down" markets (`assets`, reports/182). The owner: "я даю тебе все возможности так что думай и делай и зарабтывай!"
        "updown": {"shares": 5.0, "max_bids": 1200, "max_event": 2, "max_event_positions": 2, "max_positions_usd": 60.0, "test_stop": 30.0, "test_limit": 60.0, "ladder_usd": 30.0},
        # the same night, the same words: the same bids in all the other kinds of markets that end within a week (`kinds`, reports/183)
        "wide": {"shares": 5.0, "max_bids": 5000, "max_event": 60, "max_event_positions": 3, "max_positions_usd": 60.0, "test_stop": 30.0, "test_limit": 60.0, "ladder_usd": 30.0},
        # 26 Dec: a second ladder during games (`role`, reports/195), instead of the money of "Пары" ($40, -$15), which was never started. The owner: "возможно надйешь еще что то новое и еще запустишь,
        # что бы зарабатывали как можно больше брат!"
        "mid": {"shares": 5.0, "max_bids": 3000, "max_event": 400, "max_event_positions": 4, "max_positions_usd": 40.0, "test_stop": 15.0, "test_limit": 40.0, "ladder_usd": 10.0},
        # 26 Dec: a third ladder, 60 to 30 cents, the smallest orders the exchange takes, only in the sports where few others sell on the same news (reports/196). The owner: "я же етбя просил сделай как те
        # коешльки которые зарабатывают но лучше что бы мы их обгоняли", "если ты уверен и все проверил я даю тебе разрешение запускать все на деньги"
        "top": {"shares": 5.0, "max_bids": 4000, "max_event": 400, "max_event_positions": 4, "max_positions_usd": 25.0, "test_stop": 15.0, "test_limit": 25.0, "ladder_usd": 9.0},
        # the bids of 12, 6 and 3 cents on "No" in the markets on the daily temperature of the cities (`kinds` = ["temperature"], reports/208): a bot of its own, prepared on 26 Dec, not started; its start is the owner's word
        "weather": {"shares": 5.0, "max_bids": 2000, "max_event": 24, "max_event_positions": 2, "max_positions_usd": 40.0, "test_stop": 15.0, "test_limit": 40.0, "ladder_usd": 20.0}}
ROLES = {"mid": 0.30, "top": 0.20}                             # role -> the least `gap` with real money
TOP_OUT = frozenset(("nhl", "nfl"))                            # "top" with real money: not here. A score is sold by many at the same moment, the second of them meets a bid that is still on its way out (reports/196)
TOP_SOCCER = 0.30                                              # and in soccer only this far under the best bid (reports/197): a quarter of the later sellers may reach us then, at 20 cents not so many
TOP_UNTIL = 90.0                                               # or at 20 cents, when the bids are gone 90 minutes after the start: until then they earned with every later seller counted (reports/207)
WHAT = ("quiet", "games", "ingame")


def name_of(c):
    """The bot a config is for: a key of CAPS and of Traps.PACE."""
    return c.role or ("updown" if c.assets else "weather" if c.kinds == [T.TEMP] else "wide" if c.kinds else c.what)


def caps_of(c):
    return CAPS.get(name_of(c), {})


def load_config(path, live_flag=False):
    """The config, or ValueError. A live config needs --live, a paper one refuses it; the limits of a live one are capped (CAPS)."""
    import tomllib
    with open(path, "rb") as f:
        d = tomllib.load(f)
    if set(d) - {"journal_dir", "traps", "live", "risk", "execution"}:
        raise ValueError(f"unknown keys {sorted(set(d) - {'journal_dir', 'traps', 'live', 'risk', 'execution'})}")
    out = []
    for name, cls in (("traps", TrapCfg), ("live", MakerLiveCfg)):
        extra = set(d.get(name) or {}) - {f.name for f in fields(cls)}
        if extra:
            raise ValueError(f"unknown keys in [{name}]: {sorted(extra)}")
        out.append(cls(**(d.get(name) or {})))
    c, lc = out
    mode, risk = (d.get("execution") or {}).get("mode"), d.get("risk") or {}
    if mode not in ("live", "paper") or (mode == "live") != bool(live_flag):
        raise ValueError(f"execution.mode = {mode!r} does not go with --live = {bool(live_flag)}")
    if not risk.get("state_file") or not risk.get("kill_file") or not d.get("journal_dir"):
        raise ValueError("journal_dir, risk.state_file and risk.kill_file are required")
    if mode == "live":
        for k, cap in caps_of(c).items():
            if k != "ladder_usd" and not 0 < getattr(c, k) <= cap:
                raise ValueError(f"traps.{k} = {getattr(c, k)} is outside 0 .. {cap}")
        if c.extra:
            raise ValueError("traps.extra: crypto and season markets did not pass their test, no real money there")
        if c.what == "quiet" and c.min_event < T.MIN_EVENT:
            raise ValueError(f"traps.min_event = {c.min_event}: events under {T.MIN_EVENT:.0f} dollars did not pass their test, no real money there")
    if not 0.10 <= c.depth <= 0.40 or not 0 < c.near < c.depth / 2 or c.far <= 0 or not 0.05 <= c.lo < c.hi <= 0.95 or c.shares < 5 or c.shares != int(c.shares):
        raise ValueError("traps: depth 0.10 - 0.40, near < depth / 2, 0.05 <= lo < hi <= 0.95, whole shares >= 5")
    if c.what not in WHAT or not 1 <= c.ahead_h <= 96 or not 300 <= c.cut_s <= 3600 or not 1 <= c.parallel <= 40:
        raise ValueError("traps: what = quiet | games | ingame, ahead_h 1 - 96, cut_s 300 - 3600, parallel 1 - 40")
    if c.poll_s and (c.what != "ingame" or mode != "live" or not (0.25 if c.assets else 0.5) <= c.poll_s <= 3):
        raise ValueError("traps.poll_s 0.5 - 3 (with `assets`, a hundred markets, 0.25 - 3): only the live bot of the bids during games (a paper one needs the trades)")
    if c.watch and not c.poll_s:
        raise ValueError("traps.watch: only with poll_s (who follows the stream himself needs nobody who does it for him)")
    if not 0 <= c.patience_s <= 0.2 or (c.patience_s != 0.05 and not c.watch):
        raise ValueError("traps.patience_s 0 - 0.2, only with watch")
    if c.tape and not (c.watch and re.fullmatch(r"data/[a-z0-9-]{3,40}", c.tape)):
        raise ValueError("traps.tape: a folder in data/, only with watch")
    if c.assets:
        if c.what != "ingame" or len(set(c.assets)) != len(c.assets) or not c.periods or set(c.periods) - set(T.UPDOWN_S) or not 0 <= c.ahead_s <= 3600 or not 5 <= c.stop_s <= 60:
            raise ValueError(f"traps.assets: only with what = \"ingame\"; periods of {list(T.UPDOWN_S)}, ahead_s 0 - 3600, stop_s 5 - 60")
        if mode == "live" and set(c.assets) - T.UPDOWN_THIN:
            raise ValueError(f"traps.assets: {sorted(set(c.assets) - T.UPDOWN_THIN)} did not pass the test of reports/182, no real money there")
    if c.kinds:
        if c.what != "ingame" or c.assets or len(set(c.kinds)) != len(c.kinds) or (c.kinds != [T.TEMP] and set(c.kinds) - {k for k, _ in T.KINDS}):
            raise ValueError(f"traps.kinds: only with what = \"ingame\" and without `assets`, of {[k for k, _ in T.KINDS]}, or [\"{T.TEMP}\"] alone")
        if mode == "live" and (set(c.kinds) - T.KINDS_LIVE - {T.TEMP} or not c.neighbours or not c.yields_to):
            raise ValueError(f"traps.kinds: {sorted(set(c.kinds) - T.KINDS_LIVE - {T.TEMP})} did not pass the test of reports/183, no real money there; a live bot needs `neighbours` and `yields_to`")
    if c.sides not in ([0, 1], [0], [1]) or (c.sides != [0, 1] and c.what != "ingame"):
        raise ValueError("traps.sides (ingame): [0, 1], or [0] / [1] for one side of the markets")
    if c.kinds == [T.TEMP] and mode == "live" and c.sides != [1]:
        raise ValueError(f'traps.kinds ["{T.TEMP}"]: only the bids on "No" passed the tests (sides = [1], reports/208), no real money on the other side')
    if c.role and (c.role not in ROLES or c.what != "ingame" or c.assets or c.kinds or c.unheld not in (0, 1) or (mode == "live" and (not c.neighbours or not c.yields_to or c.gap < ROLES[c.role] - 1e-9))):
        raise ValueError(f'traps.role: {" | ".join(ROLES)}, only with what = "ingame", without `assets` and `kinds`, unheld 0 or 1 (1 = also the NBA, reports/201); a live bot needs `neighbours`, `yields_to` and the gap of its test ({ROLES})')
    if c.role == "top" and mode == "live" and (TOP_OUT - set(c.skip_fams) or not c.offer):
        raise ValueError(f"traps.role top: no real money in {sorted(TOP_OUT - set(c.skip_fams))}, and only with `offer` (reports/196)")
    if c.role == "top" and mode == "live" and "soccer" not in c.skip_fams and c.gap_fams.get("soccer", c.gap) < TOP_SOCCER - 1e-9 and c.until_fams.get("soccer", 1e9) > TOP_UNTIL:
        raise ValueError(f"traps.role top: soccer with real money needs until_fams.soccer <= {TOP_UNTIL:g} (reports/207) or gap_fams.soccer >= {TOP_SOCCER} (reports/197)")
    if not (c.pace == 0 or 0.3 <= c.pace <= 24):
        raise ValueError("traps.pace: 0 (the usual one) or 0.3 - 24 new bids a second")
    if not 0.02 <= c.slack <= 0.15 or (c.slack > 0.02 + 1e-9 and (c.what != "ingame" or c.assets or c.kinds or (c.role and mode == "live"))):
        raise ValueError("traps.slack: 0.02 - 0.15, more than 0.02 only for the cheap ladder during games: the middle one failed August with 0.12 (reports/198)")
    if c.gap_fams and (c.what != "ingame" or c.assets or c.kinds or set(c.gap_fams) - T.FAMS or not all(isinstance(v, float) and c.gap <= v <= 0.40 for v in c.gap_fams.values())):
        raise ValueError(f"traps.gap_fams (ingame): sport of {sorted(T.FAMS)} = {c.gap} - 0.40")
    if c.until_fams and (c.what != "ingame" or c.assets or c.kinds or set(c.until_fams) - T.FAMS or not all(isinstance(v, float) and 30 <= v <= 300 for v in c.until_fams.values())):
        raise ValueError(f"traps.until_fams (ingame): sport of {sorted(T.FAMS)} = 30.0 - 300.0 minutes after the start")
    if (c.offer or c.skip_fams) and c.what != "ingame" or not (c.offer == 0 or 0.2 <= c.offer <= 0.9 and c.back) or set(c.skip_fams) - T.FAMS:
        raise ValueError(f"traps (ingame): offer 0 or 0.2 - 0.9 with `back` for what is too small to be offered; skip_fams of {sorted(T.FAMS)}")
    if c.together and (c.what == "ingame" or not c.yields_to or not 1000 <= c.together <= 25000 or not 0 < c.portion <= 1):
        raise ValueError("traps.together (quiet, games): 1000 - 25000 bids, with yields_to and portion 0 - 1")
    if c.skip_types and (c.what == "quiet" or not all(isinstance(x, str) and x for x in c.skip_types)):
        raise ValueError("traps.skip_types: names of kinds of markets, only with what = \"games\" or \"ingame\"")
    if c.end_days < 2 or c.min_volume < 0 or c.hold_h <= 0 or not c.max_bids or not c.max_event:
        raise ValueError("traps: end_days >= 2, hold_h > 0")
    if c.what == "ingame":
        r = [(float(q), float(u)) for q, u in c.rungs]
        if not 1 <= len(r) <= 6 or any(not a[0] > b[0] for a, b in zip(r, r[1:])) or not 0.01 <= r[-1][0] <= r[0][0] <= 0.60 or not all(1 <= u for _, u in r) or not 0.10 <= c.gap <= 0.40:
            raise ValueError("traps.rungs: one to six [price, dollars], cheaper and cheaper, 0.01 - 0.60, at least a dollar each; gap 0.10 - 0.40")
        if not (c.high == 0 and c.high_x == 1 or 0.40 <= c.high <= 0.95 and 1 < c.high_x <= 4) or (c.high and c.rungs and c.high < max(r[0][0] + c.gap, c.lo)):
            raise ValueError("traps.high 0.40 - 0.95 (at least the first rung + gap, and lo) with high_x over 1, up to 4; both or none")
        if not 0 <= c.pull_s <= 5 or not (c.back == 0 or 0.5 <= c.back <= 1):
            raise ValueError("traps: pull_s 0 - 5, back 0 or 0.5 - 1")
        if mode == "live" and c.high_x * sum(u for _, u in r) > caps_of(c)["ladder_usd"] + 1e-9:
            raise ValueError(f"traps.rungs: {c.high_x * sum(u for _, u in r):g} dollars in one market side, at most {caps_of(c)['ladder_usd']}")
        if mode == "live" and c.gap < 0.20 - 1e-9:
            raise ValueError("traps.gap: a bid nearer than 20 cents under the best bid did not pass its test, no real money there")
        if not (c.unheld == 0 or 0.1 <= c.unheld <= 1):
            raise ValueError("traps.unheld 0 (no bids in the markets without the second of hold) or 0.1 - 1: a share of the dollars")
        if not c.shares <= lc.max_shares <= 1000:
            raise ValueError("live.max_shares: traps.shares .. 1000")
    if not 0.1 <= c.no_x <= 1 or c.no_x != 1 and c.what == "ingame":
        raise ValueError("traps.no_x 0.1 - 1 (quiet, games): a share of the dollars")
    if c.cheap:
        r = [(float(q), float(u)) for q, u in c.cheap]
        if c.what == "ingame" or len(r) + len(c.rungs) > 6 or any(not a[0] > b[0] for a, b in zip(r, r[1:])) or not 0.01 <= r[-1][0] <= r[0][0] <= 0.20 or not all(1 <= u for _, u in r) or not 0.20 <= c.gap <= 0.40:
            raise ValueError("traps.cheap (quiet, games): [price, dollars], cheaper and cheaper, 0.01 - 0.20, at least a dollar each, with the rungs at most six; gap 0.20 - 0.40")
        if mode == "live" and sum(float(u) for _, u in [*c.cheap, *c.rungs]) > CAPS[c.what]["ladder_usd"] + 1e-9:
            raise ValueError(f"traps.cheap + rungs: {sum(float(u) for _, u in [*c.cheap, *c.rungs])} dollars in one market side, at most {CAPS[c.what]['ladder_usd']}")
        if not c.shares <= lc.max_shares <= 1000:
            raise ValueError("live.max_shares: traps.shares .. 1000")
    if c.what == "ingame":
        pass
    elif c.rungs:
        r = [(float(d), float(u)) for d, u in c.rungs]
        if len(r) > 6 or r[0][0] != c.depth or any(not a[0] < b[0] for a, b in zip(r, r[1:])) or r[-1][0] > 0.70 or not all(1 <= u for _, u in r):
            raise ValueError("traps.rungs: at most six [depth, dollars], the first depth = traps.depth, deeper and deeper up to 0.70, at least a dollar each")
        if mode == "live" and sum(u for _, u in r) > CAPS[c.what]["ladder_usd"] + 1e-9:
            raise ValueError(f"traps.rungs: {sum(u for _, u in r)} dollars in one market side, at most {CAPS[c.what]['ladder_usd']}")
        if not c.shares <= lc.max_shares <= 1000:
            raise ValueError("live.max_shares: traps.shares .. 1000")
    elif not c.cheap and lc.max_shares != c.shares:
        raise ValueError("live.max_shares = traps.shares")
    usd = [float(u) for _, u in [*c.rungs, *c.cheap]]
    if mode == "live" and usd and lc.max_resting_usd < c.max_bids * sum(usd) / len(usd):
        raise ValueError(f"live.max_resting_usd = {lc.max_resting_usd:g}: {c.max_bids} bids are worth about {c.max_bids * sum(usd) / len(usd):.0f} dollars, the bot would stop short of them")
    least = 60 if name_of(c) == "ingame" else 100      # the bids during games come first for the money as they do for the places
    if lc.ttl_s < 600 or lc.ttl_s > 7200 or (mode == "live" and lc.reserve_usd < least):
        raise ValueError(f"live: ttl_s 600 - 7200, reserve_usd >= {least}")
    return Config(c, lc, mode, d["journal_dir"], risk["state_file"], risk["kill_file"])


# ------------------------------------------------------------------------------------------------ orders
class OrderLog:
    """Every bid that was placed and every order that was taken off, one short line each, in hourly files of their own beside events.jsonl (orders-2026122515.csv), kept for three days:
    thousands of bids move all day and would bury the journal the reports read.
    P,time,order id,key,side,price,size,expiration      C,time,order id"""
    KEEP_H = 72

    def __init__(self, directory, clock=time.time):
        self.dir, self.clock, self.f, self.h = directory, clock, None, ""

    def write(self, kind, kw):
        now = self.clock()
        h = time.strftime("%Y%m%d%H", time.gmtime(now))
        if h != self.h:
            self.close()
            self.f, self.h = open(os.path.join(self.dir, f"orders-{h}.csv"), "a", buffering=1), h
            old = time.strftime("%Y%m%d%H", time.gmtime(now - self.KEEP_H * 3600))
            for f in glob.glob(os.path.join(os.path.dirname(os.path.abspath(self.dir)), "*", "orders-*.csv")):
                if os.path.basename(f)[7:-4] < old:
                    os.remove(f)
        t = f"{now:.3f}"
        if kind == "order_placed":
            self.f.write(f"P,{t},{kw['order_id']},{kw['key']},{kw['side']},{kw['price']:g},{kw['size']:g},{kw['expiration']}\n")
        else:
            self.f.write("".join(f"C,{t},{k}\n" for k in kw["order_ids"]))

    def close(self):
        if self.f:
            self.f.close()
        self.f, self.h = None, ""


def side_of(o):
    """"BUY" or "SELL" of an order or of a maker's part of a trade, as the library gives it."""
    x = getattr(o, "side", None)
    return str(getattr(x, "value", x) or "BUY").upper()


class TrapBroker(MakerLiveBroker):
    """MakerLiveBroker for hundreds of bids and a few asks: the exchange's list of our open orders instead of one question an order, no heartbeat (see the module text)."""
    PRICE_LO, PRICE_HI = 0.01, 0.80
    MAX_PER_TOKEN = 1

    def __init__(self, lc, max_bids=300, need_usd=40.0, per_token=1, **kw):
        super().__init__(lc, **kw)
        self.MAX_ORDERS, self.need_usd, self.MAX_PER_TOKEN = max_bids + 100, need_usd, per_token
        self.sells = set()                 # ids of our asks
        self.missing = collections.Counter()   # order id -> times it was not in the exchange's list, or disagreed with it
        self.strays = collections.Counter()    # an order on our tokens that we do not know -> times it was seen in a row
        self.taker = None
        self.held = lambda token: 0.0          # shares of a token in the bot's books (set by the bot)
        self.mine = lambda token, price=None: True      # may an order on this token that we do not know be ours? (set by the bot: Traps.is_mine)
        self.holding = False                   # purchases are open (set by the bot): it must start whatever the wallet holds, they have to be sold
        self.others = lambda token: 0.0        # shares of a token that belong to another live bot of this wallet (set by the bot: Traps.shares_of_others)
        self.decided = collections.Counter()   # token -> shares of positions the result has closed: they lie in the wallet until somebody redeems them
        self.rungs = None                      # the prices of our bids, where another live bot can have orders in the same market (`kinds`): an order at any other price is never ours
        self.asking = {}                       # token -> price of an offer we have sent and not heard of (yet)
        self.old_asks = frozenset()            # ids of the offers our last run wrote down (set by the bot): a run that died left them
        self.their_asks = frozenset            # -> ids of what the other live bots of this wallet offer (set by the bot)
        self.cap, self.cap_until = None, 0.0   # the exchange said "no more": the most bids until then
        self.listed = 0                        # open orders of the whole wallet in the last list of the exchange
        self.on_full, self.full_until, self._full = None, 0.0, None      # bots that share their places: called with that number when the exchange takes no more; no new bid until then
        self.poor = collections.deque(maxlen=10)      # when the exchange found the balance too small for a bid
        self.takes = {}                        # our market sale the exchange holds back -> {trade id: (shares, dollars)}
        self.oplog = None                      # OrderLog, set by the bot
        self.urgent = False                    # the bids during games: a pull has less than a second
        self.yields = False                    # a bot whose bids wait for days: its pulls leave room for those (one signer has one allowance)
        self._gate = asyncio.Semaphore(6)
        self._twice = set()                    # tokens where the wallet has shown shares nobody told of, once
        self.late, self.unsure = {}, {}        # order id -> an order that was gone before we took it off; its token -> [since, tries, {ids}] until `look_late` has asked the wallet

    def log(self, kind, **kw):
        if self.oplog is not None and kind in ("order_placed", "order_cancelled"):
            self.oplog.write(kind, kw)
            if not kw.get("not_canceled"):
                return
            kw["order_ids"] = len(kw["order_ids"])             # "matched orders can't be canceled": that one belongs into the journal
        if kind == "order_rejected":
            self.note_refusal(str(kw.get("message", "")).lower())
            kind = "trap_refused"              # one refused far bid is routine: journalled and counted, no alarm to the phone
        if kind == "api_error" and kw.get("err") == "RateLimitError" and kw.get("op") == "cancel":
            kind = "trap_rate"                 # two bots of one wallet pull thousands of bids at the same time (every update): tried again until it is done
        super().log(kind, **kw)

    def note_refusal(self, msg):
        """"open order limit reached": what rests now is the most, and the other live bots need places too. "not enough balance": the exchange does count the bids of all markets together after
        all, then our bids stand on the money of the other live bots: go down until the reserve is free again."""
        n = sum(k not in self.sells for k in self.orders)
        if "order limit" in msg and self.on_full is not None:
            if self.mono() >= self.full_until - FULL_S + 30:   # not for every order of the same moment
                self.full_until = self.mono() + FULL_S
                self._full = asyncio.get_running_loop().create_task(self._count_full(n, msg))
            return
        if "order limit" in msg:
            if self.cap is not None and self.cap_until - self.mono() > CAP_S - 30:
                return                         # another order of the same moment
            self.cap, self.cap_until = max(1, n // 2, n - LEAVE), self.mono() + CAP_S
        elif "not enough balance" in msg or "balance is not enough" in msg:
            self.poor.append(self.mono())
            if self.poor[-1] - self.poor[0] > 120:             # one market with a word of its own: its side waits (Traps._place), the thousands of others stay. Ten within two minutes = it is the wallet
                return
            if len(self.poor) < self.poor.maxlen:
                return
            free = max(0.0, (self.balance_usd or 0.0) - self.lc.reserve_usd)
            self.cap, self.cap_until = int(n * min(1.0, free / max(self.open_usd(), 1e-9))), self.mono() + CAP_S
        else:
            return
        super().log("trap_cap", n=self.cap, resting=n, usd=round(self.open_usd(), 2), message=msg[:200])

    async def _count_full(self, n, msg):
        """The exchange takes no more orders of this wallet: how many are there?"""
        try:
            await self._ours()
        except Exception as e:  # noqa: BLE001  (then the number of the last look, at most a minute old)
            self.log("mm_live_error", where="count_full", error=str(e)[:200])
        total = max(self.listed, n)
        super().log("trap_full", n=n, total=total, message=msg[:200])
        self.on_full(total)

    def full(self):
        """No new bid now: the exchange took no more a moment ago, the ladders are making room."""
        return self.mono() < self.full_until

    def hot(self):
        """Nearly as many orders within the hour as the runaway guard allows (it would stop the bot for good): no new bid until some of them are an hour old. The rest is for our sales."""
        now = self.mono()
        while self.placed_t and now - self.placed_t[0] > 3600:
            self.placed_t.popleft()
        return len(self.placed_t) >= HOT * self.lc.max_orders_hour

    def limit(self):
        """The most bids the exchange lets us have, None = nothing known against more."""
        if self.cap is not None and self.mono() >= self.cap_until:
            self.cap = None
        return self.cap

    async def start(self):
        check_env(self._env)
        geo = check_geoblock(self._geoblock_get)
        self.log("geoblock_ok", country=geo.get("country"), region=geo.get("region"))
        if self.client is None:
            from polymarket import AsyncSecureClient
            self.client = await AsyncSecureClient.create(private_key=self._env["PMBOT_PRIVATE_KEY"], wallet=self._env.get("PMBOT_WALLET") or None,
                                                         logger=sdk_logger(self._note_lat), on_rate_limit_update=self.on_room)
            self.fresh = await keep_fresh(self.client)         # a new connection before the exchange ends the old one (10 000 requests, within the hour)
        self.meta = getattr(getattr(self.client, "_ctx", None), "order_metadata", None)
        if hasattr(getattr(self.meta, "_markets", None), "_ttl_s"):
            self.meta._markets._ttl_s = META_S
        self.wallet = str(getattr(self.client, "wallet", None) or self._env.get("PMBOT_WALLET") or "").lower()
        self.taker = TakerLiveBroker(0.0, journal=self.journal, client=self.client, env=self._env)
        await self.read_balance()
        need = self.need_usd + self.lc.reserve_usd
        if self.balance_usd is None or (self.balance_usd < need and not self.holding):
            raise LiveGateError(f"collateral {self.balance_usd} < {need:.2f} (positions {self.need_usd:.0f} + reserve {self.lc.reserve_usd:.0f} for the other live bots)")
        self.hb_ok_at = float("inf")
        self._tasks = [asyncio.create_task(self._user_stream()), asyncio.create_task(self._upkeep_loop())]
        return True

    left, left_t, left_low = None, 0.0, None      # so many new orders the whole wallet might send at once, said with the last answer to an order of ours; when; the lowest since the last status

    def on_room(self, u):
        if ORDERS.get() and u.remaining is not None:
            self.left, self.left_t = float(u.remaining), time.monotonic()
            self.left_low = self.left if self.left_low is None else min(self.left_low, self.left)

    meta = None                                # the library's memory of the markets
    fresh = None                               # the connection of the orders (conn.py)

    def note_market(self, token, cid):
        """The library asks two questions before it signs an order for a token it does not know ("which market is this?", "its tick, its contract?") and the second one again every ten
        minutes: 200 ms instead of 85 for a bid. We know the market, and neither the contract nor the tokens of a market ever change (a changed tick makes the library ask again by itself)."""
        super().note_market(token, cid)
        c = getattr(self.meta, "_conditions", None)
        if hasattr(c, "set"):
            c.set(token, cid)

    def open_usd(self):
        return sum(o.price * o.remaining for k, o in self.orders.items() if k not in self.sells)

    def expiry(self, wall, end):
        """The exchange takes an order off a minute before this."""
        return int(min(wall + self.lc.ttl_s, end + 60))

    async def send(self, **order):
        """Signed and posted in two steps (as in restbids.py): place_limit_order could answer a refusal with an on-chain approval of the wallet."""
        return await self.client.post_order(await self.client.create_limit_order(**order))

    async def place_bid(self, token, key, side, price, size, end=FAR_END):
        return await self.place(token, key, side, price, size, int(self.clock() * 1000), end_s=end)

    async def place_ask(self, token, key, side, price, size, ttl_s=86400, again_s=10.0):
        """One post-only GTD SELL of shares we hold; None when nothing rests. The shares of a fresh purchase can be sold only after it settled on chain
        (a few seconds): "not enough balance" is a reason to come back (`again_s`), not an alarm."""
        now, wall = self.mono(), self.clock()
        if self._stopping or self.fatal or token in self.suspect or now < max(self.pause.get(("ask", token), 0.0), self.backoff_until):
            return None
        self.tokens[token] = (key, side, FAR_END)
        self.placed_t.append(now)
        exp, size = int(wall + ttl_s), math.floor(size * 100 + 1e-6) / 100
        self.asking[token] = price                         # it can be sold before the answer is here: then the account stream tells of an order we do not know
        try:
            resp = await self.send(asset_id=token, side="SELL", price=f"{price:.2f}", size=f"{size:.2f}", post_only=True, expiration=exp)
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if getattr(e, "status", None) == 400 and UNKNOWN_PLACE not in msg.lower():
                self.asking.pop(token, None)
                self.pause[("ask", token)] = now + (1.0 if "crosses book" in msg else again_s)
                self.log("trap_ask_refused", key=key, side=side, price=price, size=size, message=msg[:200])
                return None
            self.suspect.add(token)                        # no answer: the ask may rest. Swept before the next order on this token
            self.log("mm_live_error", where="place_ask", error=msg[:200], token=token, key=key)
            return None
        self.asking.pop(token, None)
        if not getattr(resp, "ok", False):
            self.pause[("ask", token)] = now + (1.0 if "cross" in str(getattr(resp, "code", "")) else again_s)
            self.log("trap_ask_refused", key=key, side=side, price=price, size=size, code=getattr(resp, "code", "?"), message=str(getattr(resp, "message", ""))[:200])
            return None
        oid = resp.order_id
        self.sells.add(oid)
        o = self.known.get(oid)
        if o is None:
            o = self.known[oid] = LiveOrder(token, key, side, price, size, wall, exp)
        else:                                              # filled before the answer came (see MakerLiveBroker.place)
            filled = max(0.0, o.size - o.remaining)
            o.price, o.size, o.exp, o.t, o.remaining = price, size, exp, wall, max(0.0, size - filled)
        if o.remaining > 1e-9:
            self.orders[oid] = o
        self.log("trap_ask", order_id=oid, key=key, side=side, price=price, size=size)
        return oid

    async def fak_sell(self, token, key, side, floor, shares, wait_s=12.0):
        """Whole shares into the bids, not under `floor` -> {"price", "size"} or None. Raises when the outcome is unknown.
        Sports markets hold such an order back for a second and answer "delayed": what it sold comes over the account stream a moment later."""
        self.taker.pending_id = None
        r = await self.taker.place_fak_sell(token, key, side, floor, int(shares))
        oid = self.taker.pending_id
        if r is not None or not oid:
            return r
        got, t, q = self.takes.setdefault(oid, {}), 0.0, 0.0
        while t < wait_s:
            await self._sleep(0.5)
            t += 0.5
            n = sum(x[0] for x in got.values())
            if n >= int(shares) - DUST or (n > 0 and n == q):       # all of it, or nothing new for half a second
                break
            q = n
        self.takes.pop(oid, None)
        q, usd = (sum(x[i] for x in got.values()) for i in (0, 1))
        if q <= 0:                                             # not a word: the wallet knows
            q = self.held(token) + self.others(token) + self.decided[token] - await self.shares_of(token)
            q = min(q, shares) if q >= 0.5 else 0.0
            usd = q * floor
        self.log("trap_delayed_sale", order_id=oid, key=key, side=side, size=round(q, 4), usd=round(usd, 4), told=bool(got), waited_s=t)
        return {"price": usd / q, "size": round(q, 6)} if q > 0 else None

    _sleep = staticmethod(asyncio.sleep)

    async def shares_of(self, token):
        return (await self.taker.balance_of(token))[0]

    async def can_sell(self, token):
        """May the exchange move our shares (each of its contracts: ordinary and multi-outcome markets use different ones)? Asked once before the first bid: what cannot be
        sold must not be bought."""
        bal = await self.client.get_balance_allowance(asset_type="CONDITIONAL", token_id=token)
        ok = [v > 0 for v in (bal.allowances or {}).values()]
        self.log("trap_allowance", contracts=len(ok), ready=sum(ok))
        return bool(ok) and all(ok)

    async def _ours(self, every=False):
        """{order id: order} of every open order of the wallet on a token of this bot. The orders of the other bots are never touched, also when they follow us in a market (Traps.is_mine);
        every = also on tokens the bot has no market for yet (its start)."""
        out, total = {}, 0
        async for o in self.client.list_open_orders().iter_items():
            total += 1
            tok = str(getattr(o, "asset_id", "") or "")
            if o.id in self.orders or o.id in self.old_asks or (tok in self.tokens and (every or self.mine(tok)) and self.may_be_ours(o.id, tok, o)):
                out[o.id] = o
        self.listed = total
        return out

    def at_rung(self, price):
        return self.rungs is None or any(abs(float(price or 0) - q) < 5e-4 for q in self.rungs)

    def may_be_ours(self, oid, token, o):
        """An order of this wallet that we do not know, in a market where other live bots of the wallet have orders too (`rungs`). A bid is ours at one of our prices. Shares are offered at any price, by the others too, also at
        ours (reports/196: 60 cents is a bid of the third ladder and can be an offer of the second): ours is only what we have sent at this price without an answer, and never what another bot has written down."""
        if self.rungs is None or oid in self.known:
            return True
        price = float(getattr(o, "price", None) or 0)
        if side_of(o) != "SELL":
            return self.at_rung(price)
        return abs(self.asking.get(token, -1.0) - price) < 5e-4 and oid not in self.their_asks()

    def adopts(self, token, price, mo=None):
        if mo is not None and side_of(mo) == "SELL" and self.rungs is not None:
            return self.mine(token) and self.may_be_ours(mo.order_id, token, mo)
        return self.mine(token, price)

    async def resolve_suspect(self):
        """An order call without an answer: what of ours rests there unknown goes, and the token is free again once nothing is left. In a market of several live bots the exchange's own "cancel every order on this token" would
        take the bids and the offers of the others too, and they would notice it a minute or two later."""
        if self.rungs is None:
            return await super().resolve_suspect()
        for tok in list(self.suspect):
            q, ids = {"asset_id": tok, "market": self.markets[tok]} if tok in self.markets else {}, []
            async for o in self.client.list_open_orders(**q).iter_items():
                if str(getattr(o, "asset_id", "") or "") == tok and o.id not in self.orders and self.may_be_ours(o.id, tok, o):
                    ids.append(o.id)
            await self.cancel_ids(ids)
            if not ids:
                self.suspect.discard(tok)
                self.asking.pop(tok, None)
                self.log("mm_suspect_cleared", tokens=1)

    async def cancel(self, oids, now_ms=None, count=True):
        """Bids during games (`urgent`): small requests, up to six under way. The exchange takes a request as a whole or not at all: of 50 cancels none when 49 may go, and then all of them waited
        a second and more, longer than a stranger's order is held (26 Dec, 03:57 and 04:08 UTC, 184 and 234 cancels within a second or two). The bots whose bids wait for days leave it room."""
        oids = [o for o in oids if o in self.orders]
        if self.urgent and not self._stopping:
            got = await asyncio.gather(*(self._cancel_some(oids[k:k + SMALL], now_ms, count) for k in range(0, len(oids), SMALL)), return_exceptions=True)
            for x in got:
                if isinstance(x, BaseException):
                    raise x
            return set().union(*got)
        late, slow = set(), self.yields and not self._stopping
        for k in range(0, len(oids), CHUNK):
            if k >= (CHUNK if slow or self._stopping else 2 * CHUNK):      # after an update one bot stops while the others have to pull theirs within a tenth of a second: more than half of the 120 stays free
                await self._sleep(PACE_S * (2 if slow else 1))
            late |= await self._cancel_some(oids[k:k + CHUNK], now_ms, count)
        return late

    async def _cancel_some(self, oids, now_ms=None, count=True):
        """One request, sent again when the exchange had no room for it ("too many requests") or the connection was lost. `count=False`: the orders that were gone already wait in `unsure` for `look_late`."""
        async with self._gate:
            full, lost = 40 if self.urgent else 5, 5               # how often it may be sent again for either reason
            while True:
                try:
                    late = await super().cancel(oids, now_ms, count)
                    if not count:
                        for oid in late:
                            self.doubt(oid)
                    return late
                except Exception as e:  # noqa: BLE001
                    kind = type(e).__name__
                    full, lost = full - (kind == "RateLimitError"), lost - (kind == "TransportError")
                    if min(full, lost) < 0 or kind not in ("RateLimitError", "TransportError"):
                        raise
                    if kind == "TransportError":                   # the exchange closes a connection after 10 000 requests, the ones under way are lost: at once again, a pulled bid has less than a second
                        wait = 0.05
                    elif self.urgent:                              # it says how many may go now, 80 more every second; its own "try again" knows whole seconds only
                        n = getattr(getattr(e, "rate_limit", None), "remaining", None)
                        wait = min(1.0, max(0.05, (len(oids) - (0.0 if n is None else float(n))) / CANCELS_S))
                    else:
                        wait = float(getattr(e, "retry_after", None) or 2.0)
                    await self._sleep(wait)

    def doubt(self, oid):
        """An order that was gone before we took it off: bought, or taken off by the exchange with its market."""
        o = self.known.get(oid)
        if o is not None and o.remaining > 1e-9:               # a whole purchase the stream has already told: nothing to look for
            self.late[oid] = o
            self.unsure.setdefault(o.token, [self.clock(), 0, set()])[2].add(oid)

    async def look_late(self):
        """The orders of `doubt`, one token a call, the newest first -> the ids that are settled now. When a game ends the exchange takes all bids of its markets off (900 of ours for one NFL game, 26 Dec 04:44 UTC); two
        questions for each of them, asked inside the cancel, kept the pulls of the other games waiting for up to a second and met the limit of 200 balance questions in ten seconds. One look into the wallet a token
        is enough: the account stream tells a purchase by itself, this is the safety net. What the wallet holds and we do not know of was bought by the dearest of these orders first."""
        now, wait = self.clock(), LOOK_S if self.stream_ok else 5 * LOOK_S
        tok = next((t for t in reversed(self.unsure) if now - self.unsure[t][0] >= wait), None)
        if tok is None:
            return ()
        _, tries, oids = self.unsure.pop(tok)
        try:
            n = await self.shares_of(tok) - self.held(tok) - self.others(tok) - self.decided[tok]
        except Exception as e:  # noqa: BLE001
            if tries < 5:
                new = self.unsure.pop(tok, (0, 0, set()))
                self.unsure[tok] = [now + 2.0, tries + 1, oids | new[2]]
                return ()
            self.log("mm_live_error", where="wallet_look", error=str(e)[:200], n=len(oids))
            n = 0.0
        if n >= 0.5 and tok not in self._twice:                # what was sold a moment ago, by us or by another bot, leaves the wallet some seconds after the books: nobody has told of a purchase, so a second look
            new = self.unsure.pop(tok, (0, 0, set()))
            self._twice.add(tok)
            self.unsure[tok] = [now + TWICE_S - wait, tries, oids | new[2]]
            return ()
        self._twice.discard(tok)
        for oid in sorted(oids, key=lambda i: -self.late[i].price):
            o = self.late.pop(oid)
            q = min(n, o.remaining) if n >= 0.5 else 0.0
            if q > 1e-9:
                n -= q
                self._fill(oid, o, q, o.price, trade_id=None, status="WALLET")
                self.stats["reconciled"] += 1
        return oids

    async def cancel_ids(self, ids):
        """Orders that are not in our books (leftovers, strays), by id, at the pace the exchange allows; a refusal ("too many requests") is tried again."""
        ids = list(ids)
        for k in range(0, len(ids), CHUNK):
            if k:
                await self._sleep(PACE_S)
            for left in (3, 2, 1, 0):
                try:
                    await self.client.cancel_orders(order_ids=ids[k:k + CHUNK])
                    break
                except Exception as e:  # noqa: BLE001
                    if not left:
                        raise
                    await self._sleep(float(getattr(e, "retry_after", None) or 2.0))

    async def account(self, oid):
        """An order that is gone without a word about its fill: the wallet knows whether something was bought."""
        q, o = await super().account(oid), self.known.get(oid)
        if q > 1e-9 or o is None or o.remaining <= 1e-9 or oid in self.orders or oid in self._retry or oid in self.sells:
            return q
        try:
            n = await self.shares_of(o.token) - self.held(o.token) - self.others(o.token) - self.decided[o.token]
        except Exception as e:  # noqa: BLE001
            self.log("mm_live_error", where="wallet_look", error=str(e)[:200], key=o.key)
            return 0.0
        if n < 0.5:
            return 0.0
        q = min(n, o.remaining)
        self._fill(oid, o, q, o.price, trade_id=None, status="WALLET")
        self.stats["reconciled"] += 1
        return q

    async def reconcile(self, again=False):
        """Our list against the exchange's, two looks in a row before anything is believed: the account stream may be a moment behind."""
        seen, now, look = await self._ours(), self.clock(), {}
        for oid, o in list(self.orders.items()):
            if now - o.t < 15:
                continue
            x = seen.get(oid)
            if x is None or float(getattr(x, "size_matched", 0) or 0) - (o.size - o.remaining) > 1e-9:
                look[oid] = self.missing[oid] + 1
        self.missing = collections.Counter({k: n for k, n in look.items()})
        if len(look) >= MASS and not again:                    # all at once: the second look right away, the bids are needed back
            await self._sleep(4.0)
            return await self.reconcile(again=True)
        tot, gone = 0.0, [k for k, n in look.items() if n >= 2 and k not in seen]
        if len(gone) >= MASS:
            for oid in random.sample(gone, 3):                 # a list with a page missing looks the same: three of them are asked by name first
                try:
                    rest = str(getattr(await self.client.get_order(order_id=oid), "status", "") or "").upper() == "LIVE"
                except Exception as e:  # noqa: BLE001
                    if not 400 <= (getattr(e, "status", None) or 0) < 500 or e.status == 429:
                        raise                                  # no answer is no answer: the next look asks again
                    rest = False                               # "not found": the exchange has forgotten it
                if rest:
                    self.log("trap_short_list", n=len(gone), listed=len(seen))
                    self.missing.clear()
                    return 0.0
            self.log("trap_mass_gone", n=len(gone), left=len(self.orders) - len(gone))
            for oid in gone:
                self.missing.pop(oid, None)
                self.orders.pop(oid, None)                     # the bot may place them again; whether one was filled is asked token by token meanwhile
                self.doubt(oid)
        for oid in [k for k, n in look.items() if n >= 2 and k in self.orders]:
            self.missing.pop(oid, None)
            tot += await self.account(oid)
        odd = [oid for oid in seen if oid not in self.orders and (oid not in self.known or now - self.known[oid].t > 15)]
        self.strays = collections.Counter({oid: self.strays[oid] + 1 for oid in odd})
        stray = [oid for oid, n in self.strays.items() if n >= 2]      # one look could be an order whose answer is still on its way
        if stray:
            self.log("trap_stray", order_ids=stray)
            await self.cancel_ids(stray)
        return tot

    async def quiesce(self, why="stop"):
        """Every order of ours off the exchange, by id."""
        left = None
        try:
            await self.cancel(list(self.orders))
        except Exception as e:  # noqa: BLE001
            self.log("mm_live_error", where="quiesce_cancel", error=str(e)[:200])
        for _ in range(4):
            await asyncio.sleep(1.0)
            try:
                left = list(await self._ours())
                if not left:
                    break
                await self.cancel_ids(left)
            except Exception as e:  # noqa: BLE001
                self.log("mm_live_error", where="quiesce", error=str(e)[:200])
        if left:
            self.log("mm_live_error", where="quiesce", error=f"{len(left)} orders of ours still open: they expire by themselves within {self.lc.ttl_s} s")
        self.orders.clear()
        return len(left) if left is not None else None

    async def clear_leftovers(self, tokens):
        """Before the first bid: what an earlier run that died without its goodbye left on these tokens."""
        for t in tokens:
            self.tokens.setdefault(t, ("?", "U", FAR_END))
        ids = list(await self._ours(every=True))
        await self.cancel_ids(ids)
        if ids:
            self.log("trap_leftovers", n=len(ids))
        return len(ids)

    _swept = -1e9

    def gc(self, now_ms=None):
        now = self.clock()
        if now - self._swept < SWEEP_S:
            return
        self._swept = now
        old = [k for k, o in self.known.items() if k not in self.orders and now - o.t > 7200 and k not in self.sells]
        for k in old:
            self.known.pop(k, None)
        gone = set(old)
        for uid in [u for u in self._counted if u[1] in gone]:
            self._counted.pop(uid, None)
        for t in [t for t, (_, _, end) in self.tokens.items() if end + 6 * 3600 < now and not self.held(t)]:      # games that are long over
            self.tokens.pop(t, None)

    def _fill(self, oid, o, q, px, trade_id, status, match_ts=None, adopted=False):
        if adopted and oid not in self.sells and self._adopted_side.get(oid) == "SELL":
            self.sells.add(oid)
        super()._fill(oid, o, q, px, trade_id, status, match_ts=match_ts, adopted=adopted)

    _adopted_side = {}

    def handle_trade(self, pl):
        t = self.takes.get(getattr(pl, "taker_order_id", None))
        if t is not None and str(getattr(pl, "status", "") or "").upper() != "FAILED":
            lv = [(float(mo.matched_amount), float(mo.price) if str(mo.asset_id) == str(pl.asset_id) else 1 - float(mo.price)) for mo in getattr(pl, "maker_orders", None) or ()]
            t[pl.id] = (sum(n for n, _ in lv), sum(n * p for n, p in lv))
        self._adopted_side = {mo.order_id: str(getattr(mo.side, "value", mo.side)).upper() for mo in getattr(pl, "maker_orders", None) or () if getattr(mo, "side", None)}
        super().handle_trade(pl)


class PaperTraps:
    """The same interface without an exchange, on the real book and the real trades: a bid is filled only by a trade strictly under it, an ask only by a trade strictly
    above it, up to the size that was traded. An order starts to live and stops to live `delay_s` after the bot asked for it."""
    mode = "paper"
    balance_usd = None

    def __init__(self, lc, max_bids=300, need_usd=40.0, per_token=1, journal=None, delay_s=0.15, clock=time.time):
        self.lc, self.journal, self.delay_s, self.clock = lc, journal, delay_s, clock
        self.on_fill = self.on_unfill = self.quote = None          # quote(token) -> best bid now
        self.orders, self.sells, self.tokens, self.n = {}, set(), {}, 0
        self.by_tok = collections.defaultdict(set)
        self.stats, self.decided = collections.Counter(), collections.Counter()

    async def start(self):
        return True

    async def stop(self):
        self.orders.clear()
        self.by_tok.clear()

    async def clear_leftovers(self, tokens):
        return 0

    def health(self):
        return True, ""

    def limit(self):
        return None

    def full(self):
        return False

    def hot(self):
        return False

    def is_resting(self, oid):
        return oid in self.orders

    def open_usd(self):
        return sum(o.price * o.remaining for k, o in self.orders.items() if k not in self.sells)

    def note_market(self, token, cid):
        pass

    def latency_report(self, reset=True):
        return {}

    def gc(self, now_ms=None):
        now = self.clock()
        for oid in [k for k, o in self.orders.items() if now >= o.exp]:
            self._drop(oid)

    def _drop(self, oid):
        o = self.orders.pop(oid, None)
        if o:
            self.by_tok[o.token].discard(oid)

    async def _place(self, token, key, side, price, size, ttl_s, sell):
        self.n += 1
        oid = f"paper-{self.n}"
        await asyncio.sleep(self.delay_s)
        now = self.clock()
        self.orders[oid] = LiveOrder(token, key, side, price, size, now, now + ttl_s)
        self.by_tok[token].add(oid)
        if sell:
            self.sells.add(oid)
        self.stats["asks" if sell else "placed"] += 1
        return oid

    async def place_bid(self, token, key, side, price, size, end=FAR_END):
        return await self._place(token, key, side, price, size, min(self.lc.ttl_s, end - self.clock()), False)

    async def place_ask(self, token, key, side, price, size, ttl_s=86400, again_s=10.0):
        return await self._place(token, key, side, price, size, ttl_s, True)

    late = {}                                                  # never an order that was gone without a word (TrapBroker.look_late)

    async def look_late(self):
        return ()

    async def cancel(self, oids, now_ms=None, count=True):
        oids = list(oids)
        await asyncio.sleep(self.delay_s)
        for oid in oids:
            if oid in self.orders:
                self.stats["cancels"] += 1
                self._drop(oid)
        return set()

    async def fak_sell(self, token, key, side, floor, shares):
        await asyncio.sleep(self.delay_s)
        b = self.quote(token)
        return {"price": b, "size": float(int(shares))} if b and b >= floor - 1e-9 and int(shares) > 0 else None

    async def shares_of(self, token):
        return None

    async def can_sell(self, token):
        return True

    def tape(self, sold, q, bought, size):
        """One traded level: somebody sold `sold` at q (= bought the other token at 1 - q)."""
        for tok, hit in ((sold, lambda o, s: not s and q < o.price - 5e-4), (bought, lambda o, s: s and 1 - q > o.price + 5e-4)):
            left = size                                    # of several bids of a ladder the best one is served first, the next ones get what it left
            for oid in sorted(self.by_tok.get(tok, ()), key=lambda i: self.orders[i].price, reverse=tok == sold):
                o = self.orders[oid]
                if left > 1e-9 and hit(o, oid in self.sells):
                    n = min(o.remaining, left)
                    left -= n
                    o.remaining -= n
                    if o.remaining <= 1e-9:
                        self._drop(oid)
                    self.stats["fills"] += 1
                    self.on_fill({"order_id": oid, "token": tok, "key": o.key, "side": o.side, "price": o.price, "size": n, "ts": int(self.clock() * 1000)})


# ------------------------------------------------------------------------------------------------ the bot
class Side:
    """One possible bid: a market, one of its two tokens and a rung of the ladder. Its key: (condition id, 0 / 1) for the first rung, (condition id, 0 / 1, rung) for the deeper ones.
    d = how far under the best bid, or (`fixed`) the price itself; then `top` = the last best bid under which it might rest."""
    __slots__ = ("cid", "s", "tok", "d", "near", "far", "oid", "price", "t", "busy", "retry_at", "hi_t", "hi_min", "no", "nx", "pt", "lo_t", "fixed", "top")

    def __init__(self, cid, s, tok, d=0.20, near=0.02, far=0.03, fixed=False):
        self.fixed, self.top = fixed, 0.0
        self.cid, self.s, self.tok, self.d, self.near, self.far, self.nx = cid, s, tok, d, near, far, None      # nx: the price of an order on its way
        self.oid = self.price = self.hi_t = self.hi_min = self.pt = self.lo_t = None   # pt: when its order began to be pulled; lo_t (ingame): since when the best bid is too near
        self.t = self.retry_at = 0.0
        self.busy, self.no = False, 0          # refusals in a row


class Traps:
    PULL_AGAIN_S = 1.0
    PLACE_GAP_S = 0.085        # live: ~12 bids a second for each of the three bots of this kind, which fill their lists at the same time after an update (the exchange takes 40 orders a second from a
    PACE = {"ingame": 0.84, "quiet": 3.5, "games": 3.5, "mid": 0.784, "top": 3.9, "updown": 4.0, "wide": 4.0, "weather": 39.2}      # wallet); so divided that the cheap ladder during games has 14 a second, the middle one 15,
                               # the upper one 3, the two ladders that wait for days 3.4 each: 39 in all. With seventy games at once the cheap one needs 24 placements a minute and game (`slack` 0.12), the middle
                               # one 45 (reports/198): 14 and 15 a second hold 7 000 and 2 500 bids. "updown" and "wide" (3 each) are off since 26 Dec, there is no room for them beside "mid". `pace` in the
                               # settings goes before this table

    def __init__(self, cfg, journal, broker=None, clock=time.time, get=get_json, feed=None):
        self.cfg, self.c, self.journal, self.clock, self._get = cfg, cfg.traps, journal, clock, get
        c = self.c
        self.rungs = [(float(d), float(u)) for d, u in c.rungs] or ([] if c.cheap else [(c.depth, 0.0)])      # (depth, dollars; 0 = `shares` shares)
        self.hang = len(self.rungs)                            # so many of them hang under the best bid; the ones after them stand at a price of their own
        self.rungs += [(float(q), float(u)) for q, u in c.cheap]
        self.broker = broker or (TrapBroker if cfg.mode == "live" else PaperTraps)(cfg.live, max_bids=c.max_bids, need_usd=c.max_positions_usd, per_token=len(self.rungs), journal=journal)
        self.broker.on_fill, self.broker.on_unfill, self.broker.quote, self.broker.held, self.broker.mine = self.on_fill, self.on_unfill, self.best_of_token, self.shares_held, self.is_mine
        self.broker.urgent, self.broker.yields = c.what == "ingame", c.what != "ingame"
        if cfg.mode == "live" and (c.together or c.what == "ingame"):
            self.broker.on_full = lambda n: self.tell("full", n)
        if c.what == "ingame":                                 # an order of the wallet at another price is another bot's (`kinds`: "Ловушки", games: "Пары", reports/194): never taken for a stray one of ours
            self.broker.rungs = [q for q, _ in self.rungs]
        if c.neighbours:
            self.broker.others = self.shares_of_others
            self.broker.their_asks = lambda: (self.neighbours(), {a[3] for x in self._theirs.values() for a in x[2]})[1]
        if c.orders_file and cfg.mode == "live" and getattr(journal, "dir", None):
            self.broker.oplog = OrderLog(journal.dir, clock)
        self.feed = feed or (PollFeed(self.on_best, c.poll_s, first=self.at_work) if c.poll_s else BookFeed(self.on_best, self.on_trade))
        # the message that says the price has gone pulls the bids itself, in the same moment. 25 Dec 2026, 23:41:48.369 UTC: DOGE jumps, 0.52 -> 0.12 in the short market; 207 ms later another bot sold to
        # our bid, which was to go after 300 - 600 ms. All three purchases of that evening were of this kind and all lost (reports/183). A cancel takes 35 ms, the stream is 11 ms late
        self.fast = c.what == "ingame" and not c.poll_s and c.pull_s == 0
        self.watch, self._gone, self._near = Watch(self.lines(), self.on_fall, patience=c.patience_s, tape=c.tape) if c.watch else None, [], {}      # _near: condition id -> when a bid of ours was there last
        self.M, self.F, self.f_t = {}, {}, 0.0                 # condition id -> market; -> (read when, its orders of the last 14 days); the last full refresh
        self.sides, self.order = {}, []                        # (condition id, 0 / 1) -> Side; the chosen ones, best first
        self.expect = 0.0                                      # purchases a day the model expects of the bids that count
        self.score, self.place, self.ref, self.dirty = {}, {}, {}, set()     # ref: (condition id, 0 / 1) -> (best bid, since when it is about there)
        self._chosen, self._cap = set(), None
        self._round, self._told = [], -1e9                     # the places this round has still to look at; when the process beside the bot was told the whole list
        self.idx, self.todo = {}, set()                        # place of a side in `order`; chosen sides without a bid: with 12 000 sides the whole list is too long for every pass
        self.tok = {}                                          # token -> (condition id, 0 / 1) of every market we know
        self.pos, self.by_day, self.realized, self.bets, self.lost, self.stopped = {}, {}, 0.0, 0, 0, ""
        self._sunk = False
        self.left = []                                         # tokens an earlier run may have left orders on
        self.why, self.stats, self.wake = "", collections.Counter(), asyncio.Event()
        self._stop, self._kill, self._bg = False, (0.0, False), set()
        self.done = {}                                         # games: condition id -> start of a market where something was bought: never again
        self._sem = asyncio.Semaphore((3 if c.what == "ingame" else 1) if cfg.mode == "live" else c.parallel)      # real orders on their way at once (an answer takes 50 - 90 ms); how many a second: PACE
        self.t0, self.sellable = clock(), None
        self._waits, self._theirs = {}, {}                     # order id -> the place that waits for late_loop; state file of a neighbour -> (its time, its shares)
        self.lates, self.pulls = collections.deque(maxlen=20000), collections.deque(maxlen=20000)      # for the status: how late the loop was; from "this bid has to go" to the exchange's word that it is gone
        self.was = {}                                          # ingame, `cheap`: (condition id, side) -> its last best bids [(since, price)]
        self._of, self._free_at, self._quiet = None, 0.0, 0.0
        self.slow = 1 / 0.085 / c.pace if c.pace else self.PACE[name_of(c)]      # so many times PLACE_GAP_S lie between two new bids
        self.wants, self._places, self._looked = 0, None, -1e9      # ingame: bids that may rest now; quiet, games: the places this bot has now, read when
        self._hot = False
        self.again = max(c.shares * 0.45, min(sum(u for _, u in self.rungs), 0.25 * c.max_positions_usd))      # "positions_full" pulled thousands of bids: they come back when there is money for a
                                                               # whole purchase again, not after every dollar that comes back
        self.load_state()

    # ---------------------------------------------------------------- state
    def load_state(self):
        try:
            with open(self.cfg.state_file) as f:
                d = json.load(f)
        except FileNotFoundError:
            return
        self.pos, self.by_day = d["positions"], d["realized_by_day"]                                        # a damaged file raises: a human looks
        for p in self.pos.values():
            p.setdefault("low_t", p["t"])                      # sunk(): worth nothing at the first look = since the purchase
        ends = d.get("token_ends") or {}
        self.left = [t for t in d.get("tokens") or [] if ends.get(t, FAR_END) > self.clock()]              # games: after its cut none of our bids can be left, but the in-game bot may have some there
        if self.c.what == "games":
            over = {p["tok"] for p in self.pos.values() if p["end"] + 30 < self.clock()}                   # and in the market of a purchase too: what we offer there is known by its id
            self.left = [t for t in self.left if t not in over]
        self.broker.old_asks = frozenset(p["ask"] for p in self.pos.values() if p.get("ask"))
        self.done = d.get("done") or {}
        for p in self.pos.values():
            p.update(ask=None, busy=False, **FRESH)
        if d["test_since"] == self.c.test_since:
            self.realized, self.bets, self.lost, self.stopped = d["realized"], d["bets"], d["lost"], d["stopped"]

    def save(self):
        f = self.cfg.state_file
        os.makedirs(os.path.dirname(f) or ".", exist_ok=True)
        with open(f + ".tmp", "w") as h:
            json.dump({"test_since": self.c.test_since, "realized": round(self.realized, 6), "bets": self.bets, "lost": self.lost, "stopped": self.stopped,
                       "positions": self.pos, "realized_by_day": self.by_day, "done": self.done, "tokens": [x.tok for x in self.sides.values()] + [p["tok"] for p in self.pos.values()],
                       "token_ends": {x.tok: self.M[x.cid]["end"] for x in self.sides.values() if x.cid in self.M} if self.c.what == "games" else {},
                       "killed_day": self._day() if self.stopped else None, "kill_reason": self.stopped}, h)
        os.replace(f + ".tmp", f)

    def _day(self):
        return time.strftime("%Y-%m-%d", time.gmtime(self.clock()))

    def is_mine(self, token, price=None):
        """May an order of the wallet on this token that we do not know be ours? Two bots can have bids in one market, one after the other: "games" until ten minutes before the start, "ingame"
        from the start on. To take the other one's order for ours would be to cancel it, to take its purchase for ours would be to sell it."""
        now, m = self.clock(), self.M.get(self.tok.get(token, ("",))[0])
        if self.c.what == "quiet":                             # in their last week the markets belong to the bot of the other kinds (`kinds`)
            return m is not None or any(p["tok"] == token for p in self.pos.values())
        if self.c.what == "games":
            return (m is not None and now < m["end"] + 30) or any(p["tok"] == token and now < p["end"] + 30 for p in self.pos.values())
        return m is not None and now >= m.get("start", 0) and (price is None or any(abs(price - q) < 5e-4 for q, _ in self.rungs))

    def shares_held(self, token):
        return sum(p["n"] for p in self.pos.values() if p["tok"] == token)

    def neighbours(self):
        """{(condition id, 0 / 1): shares} of the other live bots that can stand in the same markets, from their state files (a megabyte each: read again only when it has changed)."""
        out = collections.Counter()
        for f in self.c.neighbours:
            try:
                at = os.stat(f)
                at = (at.st_mtime_ns, at.st_ino, at.st_size)   # the time alone stands still for some milliseconds: two sales in that time were one (a test on the server, 26 Dec, 06:35 UTC)
                if self._theirs.get(f, (None,))[0] != at:
                    with open(f) as h:
                        d = json.load(h)
                    had = [((p["cid"], p["s"] if "s" in p else "UD".index(p["side"])), float(p.get("n") or 0.0)) for p in (d.get("positions") or {}).values() if p.get("cid")]
                    had += [((k.split("|")[0], int(k.split("|")[1])), float(n)) for k, (n, _) in (d.get("over") or {}).items()]      # "Пары": their market is decided, the shares still lie in the wallet
                    self._theirs[f] = (at, had, [((p["cid"], p["s"]), float(p["askp"]), float(p.get("n") or 0.0), p["ask"]) for p in (d.get("positions") or {}).values()
                                                 if p.get("ask") and p.get("askp") and "s" in p])
            except (OSError, ValueError):
                continue                                       # that bot has never run; a file is replaced at once, never half written
            for k, n in self._theirs[f][1]:
                out[k] += n
        return out

    def asks_of_others(self, cid, s):
        """[(price, shares)] the other live bots of this wallet offer in this market side, from the same files."""
        self.neighbours()
        return [(q, n) for f in self.c.neighbours for k, q, n, _ in (self._theirs[f][2] if f in self._theirs else ()) if k == (cid, s)]

    def shares_of_others(self, token):
        return self.neighbours().get(self.tok.get(token), 0.0) if self.c.neighbours else 0.0

    def open_cost(self):
        return sum(p["n"] * p["price"] for p in self.pos.values())

    def at_work(self):
        """The markets whose best price matters this moment: a bid or an ask of ours rests there, or shares of ours wait for their price."""
        return {self.tok[o.token][0] for o in self.broker.orders.values() if o.token in self.tok} | {p["cid"] for p in self.pos.values()}

    def room(self):
        """Dollars of new positions allowed now."""
        return min(self.c.max_positions_usd, self.c.test_limit + min(self.realized, 0.0)) - self.open_cost()

    # ---------------------------------------------------------------- the book
    def best(self, cid, s):
        """Best bid of one side, None when unknown or empty."""
        x = self.feed.top.get(cid)
        if x is None:
            return None
        b = x[0] if s == 0 else 1 - x[1]
        return round(b, 4) if b > 1e-9 else None

    def ladder(self, cid, s):
        """The keys of the bids one market side can have."""
        yield (cid, s)
        for r in range(1, len(self.rungs)):
            yield (cid, s, r)

    def fits(self, r, b):
        """Has rung `r` a place under the best bid `b`?"""
        return T.bid_price(b, self.rungs[r][0]) is not None if r < self.hang else b >= self.rungs[r][0] + self.c.gap - 1e-9

    def line(self, d, cid=None):
        """ingame: the best bid of its side under which a bid at the price `d` rests: `gap` above it (some sports have their own, `gap_fams`), and never less than `lo`."""
        gap = self.c.gap_fams.get((self.M.get(cid) or {}).get("fam"), self.c.gap) if self.c.gap_fams else self.c.gap
        return max(d + gap, self.c.lo)

    def lines(self):
        """The prices under which a bid of ours can have to go, for the process that follows the stream."""
        return sorted({round(max(d + g, self.c.lo) - self.c.slack, 4) for d, _ in self.rungs for g in (self.c.gap, *self.c.gap_fams.values())})

    def first(self, m):
        """ingame: who gets the places and the next order when there are too few for all: the busiest markets, those are swept most often. In the upper ladder the sports without `T.MANY` markets a game come first,
        then the markets of soccer's first half once a hundred shares were traded in them, then the rest: a bid of the first two kinds brings several times as much (reports/207)."""
        n = 0 if self.c.role != "top" or m["fam"] not in T.MANY else 1 if m["fam"] == "soccer" and m["vol"] >= 100 and any(x in m["typ"] for x in T.FIRST_HALF) else 2
        return n, -m["vol"], m["cid"]

    def closing(self, m, now):
        """ingame: has the end game of this market begun (`until_fams`)? Then no bid of this ladder rests in it any more."""
        n = self.c.until_fams.get(m.get("fam")) if self.c.until_fams else None
        return n is not None and now >= m["start"] + 60 * (min(n, T.HALF_MIN) if any(x in m.get("typ", "") for x in T.FIRST_HALF) else n)

    def held(self, m):
        """ingame: may this market have bids? With `unheld` = 0 only where the exchange holds a taker's order for a second (not the NBA). With real money and more than 0 also in the NBA, where the three ladders passed
        their tests (reports/201), and nowhere else without that second."""
        return m.get("hold", 1.0) >= 1.0 or self.c.unheld > 0 and (m.get("fam") == "nba" or self.cfg.mode != "live")

    def lot(self, k, price):
        """Whole shares of a bid at `price`."""
        usd = self.rungs[k[2] if len(k) > 2 else 0][1]
        if self.c.unheld != 1.0 and self.M.get(k[0], {}).get("hold", 1.0) < 1.0:
            usd *= self.c.unheld
        if k[1] == 1:
            usd *= self.c.no_x
        if self.c.high and (self.best(k[0], k[1]) or 0.0) >= self.c.high - 1e-9:
            usd *= self.c.high_x
        return min(self.cfg.live.max_shares, max(self.c.shares, math.floor(usd / price + 1e-6)))

    def best_of_token(self, token):
        k = self.tok.get(token)
        return self.best(*k) if k else None

    def on_best(self, cid, b, a):
        now, ingame, gone = self.clock(), self.c.what == "ingame", []
        for s, v in ((0, b), (1, 1 - a)):
            if ingame or self.c.cheap:
                w = self.was.setdefault((cid, s), collections.deque())
                if not w or w[-1][1] != v:
                    w.append((now, v))
                    while len(w) > 1 and w[1][0] < now - OLD_S:
                        w.popleft()
                elif ingame:                                   # hundreds of changes a second: only the side that changed is looked at
                    continue
            r = self.ref.get((cid, s))
            if r is None or abs(v - r[0]) >= self.c.near - 1e-9:
                self.ref[(cid, s)] = (v, now)
            if self.fast:                                      # the rest (new bids, renewals) has time until the next pass
                gone += self.fallen(cid, s, v, now)
                continue
            for k in self.ladder(cid, s):
                x = self.sides.get(k)
                if x is not None:
                    self.dirty.add(k)
                    if x.oid and not x.busy:
                        self.wake.set()
        if gone:
            self.stats["fast_pulls"] += len(gone)
            self.spawn(self._pull(gone))

    def fallen(self, cid, s, v, now):
        """The bids of this side that have to go because its best bid is `v` now; they are marked, the caller pulls them."""
        gone = []
        for k in self.ladder(cid, s):
            x = self.sides.get(k)
            if x is not None and v < self.line(x.d, cid) - (self.c.slack if x.oid or x.busy else 0.0) - 1e-9:
                x.hi_t = None
                if x.oid and not x.busy:
                    x.busy, x.pt = True, now
                    gone.append(k)
                elif x.busy and self.watch is not None:
                    x.lo_t = now - self.c.pull_s - 1           # its order is on its way: it goes in the pass after the answer
        return gone

    def on_fall(self, cid, b, a):
        """The process that follows the stream (watch.py) says that the best price of a market has fallen under the line of one of our bids: they go now. The prices that are asked twice a second say
        the same up to a second later. A score moves dozens of markets at the same moment: what was told together goes in one request."""
        self.feed.tell(cid, b, a)
        now = self.clock()
        gone = [k for s, v in ((0, b), (1, 1 - a)) for k in self.fallen(cid, s, v, now)]
        if gone:
            self.stats["fast_pulls"] += len(gone)
            if not self._gone:
                asyncio.get_running_loop().call_soon(self._pull_fallen)
            self._gone += gone

    def _pull_fallen(self):
        ks, self._gone = self._gone, []
        self._pull_all(ks)

    def _pull_all(self, ks):
        """Each request by itself: a place is free again as soon as its own bid is gone. During games the bids that are nearly the best ones of their side now go first: the exchange lets 120 go at once, the rest 80 a second."""
        size = CHUNK
        if self.broker.urgent:
            size = SMALL
            ks = sorted(ks, key=lambda k: (self.best(k[0], k[1]) or 0.0) - self.sides[k].d if k in self.sides else 9.0)
        for i in range(0, len(ks), size):
            self.spawn(self._pull(ks[i:i + size]))

    def tell_watch(self, now):
        """The markets it has to follow: where bids of ours rest, are on their way or did so in the last minute (they come back three seconds after a flicker), then the best of the list, where the next
        ones may go. Once a second only whether all of the first kind are followed, the whole list every five seconds. A bot that its losses have stopped follows its purchases: the stream of 1 300 markets
        is 24 Mbit/s and a seventh of a processor, and on a Saturday every other bot of this machine waits for both."""
        here = {c for c in self.at_work() | {x.cid for x in self.sides.values() if x.nx is not None} if c in self.M}
        for cid in here:
            self._near[cid] = now
        if now - self._told < ROUND_S and here <= self.watch.told:
            return
        self._told = now
        self._near = {c: t for c, t in self._near.items() if now - t < 60 and c in self.M}
        ids = dict.fromkeys(self._near)
        for k in self.order if self.why != "test_stopped" else ():
            if len(ids) >= WATCHED:
                break
            if k[0] in self.M:
                ids.setdefault(k[0])
        self.watch.want({c: tuple(self.M[c]["tok"]) for c in ids})

    def part(self):
        """ingame: the next places of this round."""
        if not self._round:
            self._round = list(self.sides)
            self._bit = len(self._round) // PARTS + 1
        got, self._round = self._round[-self._bit:], self._round[:-self._bit]
        return got

    def before(self, cid, s):
        """The best bid of this side before what has just happened to it (ingame, `cheap`)."""
        w, now = self.was.get((cid, s)) or (), self.clock()
        return round(max((v for i, (_, v) in enumerate(w) if i + 1 == len(w) or w[i + 1][0] >= now - OLD_S), default=0.0), 4)

    def on_trade(self, cid, s, taker, price, size, ms):
        """A taker SELL hits the bids of its token at `price`; a taker BUY hits the bids of the other token at 1 - price."""
        self.stats["trades"] += 1
        m = self.M.get(cid)
        if m is None:
            return
        sold, q = (s, price) if taker == "SELL" else (1 - s, round(1 - price, 4))
        x = self.sides.get((cid, sold))
        if x is not None and x.oid and q < x.price - 5e-4:
            self.stats["through"] += 1
            self.journal.log("trap_through", slug=m["slug"], side=sold, ours=x.price, trade=q, size=size, best=self.best(cid, sold), stood_s=round(self.clock() - x.t, 1))
        for k in self.ladder(cid, sold) if len(self.rungs) > 1 else ():
            y = self.sides.get(k)
            if len(k) > 2 and y is not None and y.oid and q < y.price - 5e-4:
                self.stats[f"through_{k[2]}"] += 1
        if self.cfg.mode == "paper":
            self.broker.tape(m["tok"][sold], q, m["tok"][1 - sold], size)

    # ---------------------------------------------------------------- which bids
    def rank_ingame(self):
        """Every rung on both sides of every market of the games being played; want() decides from moment to moment which of them may rest."""
        n, keys, now = collections.Counter(), [], self.clock()
        for m in sorted(self.M.values(), key=self.first):
            for s in self.c.sides:
                if n[m["ev"]] < self.c.max_event and "start" in m and m["min"] <= self.c.shares and m["vol"] >= self.c.min_volume and m["typ"] not in self.c.skip_types and m["fam"] not in self.c.skip_fams and self.held(m) and not self.closing(m, now):
                    n[m["ev"]] += 1
                    keys += self.ladder(m["cid"], s)
        def may(k):
            t, x = self.feed.top.get(k[0]) or (self.M[k[0]]["bid"], self.M[k[0]]["ask"]), self.sides.get(k)
            return (t[0] if k[1] == 0 else 1 - t[1]) >= self.line(self.rungs[k[2] if len(k) > 2 else 0][0], k[0]) - (self.c.slack if x is not None and (x.oid or x.busy) else 0.02) - 1e-9
        fit = [may(k) for k in keys]
        if self.c.assets and len(keys) <= self.c.max_bids:     # a window of five minutes cannot wait a minute for the next list: all its places at once
            fit = [True] * len(keys)
        self.order, self.place, self.expect, self.wants = [], {}, 0.0, 0
        for k, ok in zip(keys, fit):                           # a side whose price is too low for a bid now takes no place, but it is watched. Not enough places (a Saturday afternoon): the busiest markets
            #                                                    keep all their bids, the last ones get none: 1 500 markets make 97 % of the income (reports/193)
            self.wants += ok
            if self.wants > self.c.max_bids:
                self.wants = self.c.max_bids
                break
            self.order.append(k)
        if self.cfg.mode == "live":                            # those of the short markets and of the other kinds stand beside the common number
            self.tell("wants" + (f"-{name_of(self.c)}" if name_of(self.c) != "ingame" else ""))
        for k in self.order:
            if k not in self.sides:
                self.sides[k] = Side(k[0], k[1], self.M[k[0]]["tok"][k[1]], self.rungs[k[2] if len(k) > 2 else 0][0], 0.0, 0.0)
            self.dirty.add(k)
        return self.listed(len(keys))

    def tell(self, name="wants", n=None):
        """What the traps bots of this wallet tell each other, in the state directory of the bot "during games": `wants` = the bids it needs places for (the others make room, `yields_to`);
        `wants-mid`, `wants-updown`, `wants-wide` = the same of the bots beside it, counted only when the exchange is full; `full` = the open orders of the wallet when the exchange took no more, told by
        whoever was refused."""
        f = os.path.join(os.path.dirname(self.c.yields_to or self.cfg.state_file), name + ".json")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f"{f}.{os.getpid()}", "w") as h:
            json.dump({"t": round(self.clock(), 1), "wants": self.wants} if n is None else {"t": round(self.clock(), 1), "total": n}, h)
        os.replace(f"{f}.{os.getpid()}", f)

    def told(self, name, key, now, old):
        """A number another bot told less than `old` seconds ago, None = nothing."""
        try:
            with open(os.path.join(os.path.dirname(self.c.yields_to), name)) as f:
                d = json.load(f)
            return float(d[key]) if now - d["t"] < old else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def places(self, now):
        """quiet, games: how many bids this bot may have now, None = as many as it likes."""
        if self.c.together and not 0 <= now - self._looked < 10:
            self._looked = now
            n, full = self.told(os.path.basename(self.c.yields_to), "wants", now, 900), self.told("full.json", "total", now, CAP_S)
            beside = sum(self.told(os.path.basename(f), "wants", now, 900) or 0.0 for f in glob.glob(os.path.join(os.path.dirname(self.c.yields_to), "wants-*.json"))) if full is not None else 0.0
            most = self.c.together if full is None else min(self.c.together, full - 4 * LEAVE - beside)
            n = 0 if n is None else n * 1.1 + 100              # quotes move: some more of its bids may rest a moment later. An old file = that bot is off
            self._places = max(100, int(self.c.portion * (most - n)) // 100 * 100)      # in hundreds: the last bids of the list would come and go all the time
        return self._places

    def want_ingame(self, k, x, m, now):
        """A fixed price; the bid rests only while the best bid of its side is `gap` above it and at least `lo` (`slack` nearer before it is pulled). So only an order that starts up there and runs through the
        book down to us can reach it; whoever leaves a bid standing while the price walks down loses (research of 25 Dec 2026)."""
        b = self.best(x.cid, x.s) or 0.0
        if now < m["start"] or (self.c.assets and now >= m["end"] - self.c.stop_s) or self.closing(m, now) or f"{x.cid}|{x.s}|{x.d:g}" in self.done:
            x.hi_t = x.lo_t = None
            return None
        if b >= self.line(x.d, x.cid) - (self.c.slack if x.oid else 0.0) - 1e-9:
            x.lo_t = None
            if x.oid:
                if self.c.high and b >= self.c.high + 0.03 - 1e-9 and self.lot(k, x.d) > 1.5 * self.broker.orders[x.oid].size:
                    return None                                # the side has gone up: a bid with the dollars of its new price instead. One that came down keeps its size until it is renewed
                return x.d
            x.hi_t = x.hi_t or now
            return x.d if now - x.hi_t >= SETTLE_S else None
        x.lo_t = x.lo_t or now
        if now - x.lo_t < self.c.pull_s:                       # maybe only a flicker of the quotes: what rests stays, what waits goes on waiting
            return x.d if x.oid else None
        x.hi_t = None
        return None

    def rank(self):
        """The bids worth having now. A bid that stands keeps its place against a slightly better one."""
        if self.c.what == "ingame":
            return self.rank_ingame()
        now, cands, small, games = self.clock(), [], set(), self.c.what == "games"            # small: paper only, outside the exam
        crowded = collections.Counter(p["ev"] for p in self.pos.values())
        held = {p["cid"] for p in self.pos.values()}
        for cid, m in self.M.items():
            if cid in held or cid in self.done or crowded[m["ev"]] >= self.c.max_event_positions or m["min"] > self.c.shares or (games and (now >= m["end"] or m["typ"] in self.c.skip_types)):
                continue
            if not games and (m["evol"] < T.MIN_EVENT or m["fam"] in ("crypto", "season")):
                small |= {(cid, 0), (cid, 1)}
            t = self.feed.top.get(cid) or (m["bid"], m["ask"])
            f = None if games else T.features(self.F.get(cid.lower(), (0, ()))[1], now)
            for s in (0, 1):
                b = t[0] if s == 0 else 1 - t[1]
                if not self.c.lo - 1e-9 <= b <= self.c.hi + 1e-9 or not any(self.fits(r, b) for r in range(len(self.rungs))):
                    continue
                k = (cid, s)
                self.score[k] = T.expected_game(m, (m["start"] - now) / 3600, b) if games else T.expected_fills(f, b, t[1] - t[0])
                cands.append((self.score[k] * (1.25 if k in self.sides and self.sides[k].oid else 1.0), m["ev"], k))
        sides = T.choose(cands, min(self.c.max_bids, self.c.max_sides), self.c.max_event)
        self.place = {k: i for i, k in enumerate(T.choose([x for x in cands if x[2] not in small], len(cands), self.c.rank_event) if self.cfg.mode == "paper" else sides)}
        self.order = sides
        if len(self.rungs) > 1:                                # every rung the price leaves room for, the best sides first, until the places are used up
            self.order = []
            for cid, s in sides:
                t = self.feed.top.get(cid) or (self.M[cid]["bid"], self.M[cid]["ask"])
                b = t[0] if s == 0 else 1 - t[1]
                self.order += [k for r, k in enumerate(self.ladder(cid, s)) if self.fits(r, b)]
                if len(self.order) >= self.c.max_bids:
                    break
            del self.order[self.c.max_bids:]
        self.expect = sum(self.score[k] for k in self.order if len(k) == 2 and k not in small)
        for k in self.order:
            if k not in self.sides:
                r = k[2] if len(k) > 2 else 0
                d = self.rungs[r][0]
                w = d / self.rungs[0][0] if r < self.hang else 0.0      # a deeper bid may stray further: 10 % of its depth nearer, 15 % further
                self.sides[k] = Side(k[0], k[1], self.M[k[0]]["tok"][k[1]], d, self.c.near * w, self.c.far * w, r >= self.hang)
            self.dirty.add(k)
        return self.listed(len(cands))

    def listed(self, n):
        """`order` is new: the places without a bid, and the sides that are no longer in it."""
        chosen = set(self.order)
        self.idx = {k: i for i, k in enumerate(self.order)}
        self.todo, self._quiet = {k for k in self.order if not self.sides[k].oid and not self.sides[k].busy}, 0.0
        for k in [k for k in self.sides if k not in chosen]:
            self.dirty.add(k)                                  # its bid is pulled, then the side is forgotten
        self.follow()
        self.wake.set()
        return n

    def near(self, m):
        """Is one of its sides in (or close to) the price range?"""
        t = self.feed.top.get(m["cid"]) or (m["bid"], m["ask"])
        return any(self.c.lo - 0.03 <= b <= self.c.hi + 0.03 for b in (t[0], 1 - t[1]))

    def follow(self):
        ids = {k[0] for k in self.sides} | {p["cid"] for p in self.pos.values()}
        if self.cfg.mode == "paper" and self.c.max_bids >= 10000:
            ids |= {cid for cid, m in self.M.items() if self.near(m)}
        self.feed.want({cid: tuple(self.M[cid]["tok"]) for cid in ids if cid in self.M})

    def want(self, k, now):
        """The price a bid should have here now, None = no bid."""
        x, c = self.sides[k], self.c
        if k not in self._chosen or self.why:
            return None
        if c.what == "ingame":
            m = self.M.get(x.cid)
            if m is None or (x.oid and self.broker.orders[x.oid].remaining < self.broker.orders[x.oid].size - DUST):
                return None
            if c.kinds and (now >= m["end"] - (0 if x.oid else 150) or (m["typ"] in T.KINDS_JUMPY and 0 <= m.get("listed", 0) - now < T.JUMPY_S)):
                return None                                    # finance and politics: twelve hours before the listed end (T.fetch_wide); coins: not in the last hour
            if f"{x.cid}|{x.s}" not in self.pos and sum(p["ev"] == m["ev"] for p in self.pos.values()) >= c.max_event_positions:
                return None
            return self.want_ingame(k, x, m, now)
        if c.what == "games":
            m = self.M.get(x.cid)
            if m is None or now >= m["end"] - (0 if x.oid else 150):      # the exchange takes no order that would expire within three minutes
                return None
        for p in self.pos.values():
            if p["cid"] == x.cid:                              # a purchase under the minimum lot waits for the rest of its order
                return x.price if p["s"] == x.s and x.oid and p["n"] < 5 - DUST and now - p["t"] < PART_S else None      # (with a ladder: all the bids of that side wait)
        if c.what == "games" and (x.cid in self.done or sum(p["ev"] == m["ev"] for p in self.pos.values()) >= c.max_event_positions):
            return None
        if x.oid and self.broker.orders[x.oid].remaining < self.broker.orders[x.oid].size - DUST:
            return None                                        # the rest of a bid whose first part is sold already: a whole one instead
        b = self.best(x.cid, x.s)
        slack = 0.02 if x.oid else 0.0
        if b is None or not c.lo - slack - 1e-9 <= b <= c.hi + slack + 1e-9:
            return None
        if x.fixed:                                            # stays where it is, or goes when the best bid comes down to it
            if b < x.d + c.gap - slack - 1e-9:
                return None
            x.top = b
            return x.d if x.oid or now - self.ref.get((x.cid, x.s), (0, now))[1] >= SETTLE_S else None
        w = T.bid_price(b, x.d)
        if not x.oid:
            return w if now - self.ref.get((x.cid, x.s), (0, now))[1] >= SETTLE_S else None
        gap = b - x.price
        if gap < x.d - x.near - 1e-9:
            return w
        if gap <= x.d + x.far + 1e-9:
            x.hi_t = None
            return x.price
        if x.hi_t is None:
            x.hi_t, x.hi_min = now, b
        x.hi_min = min(x.hi_min, b)
        return T.bid_price(x.hi_min, x.d) if now - x.hi_t >= c.calm_s else x.price

    def sunk(self, now):
        """Dollars in open purchases that are lost already: for two minutes nobody has bid more than 2 cents for their side. The market itself may close hours later."""
        out = 0.0
        for p in self.pos.values():
            if p["cid"] not in self.feed.top:                  # after a start: not asked yet
                continue
            if (self.best(p["cid"], p["s"]) or 0.0) > SUNK + 1e-9:
                p.pop("low_t", None)
            elif now - p.setdefault("low_t", now) >= SUNK_S:
                out += p["paid"] - p["got"]
        return out

    def gone_for_good(self, now):
        """Is the loss of the test reached with the purchases that are worth nothing any more? 26 Dec 2026: "Средние" (stop -$15) had booked -$4.97, held $19.84 of dead purchases and went on buying."""
        sunk = self.sunk(now) if self.pos else 0.0
        over = sunk > 0 and self.realized - sunk <= -self.c.test_stop + 1e-9
        if over and not self._sunk:
            self.journal.log("kill", mode=self.cfg.mode, reason=f"тест «Ловушек» потерял {sunk - self.realized:.2f}$ (предел {self.c.test_stop:g}$): закрыто {self.realized:+.2f}$, ещё {sunk:.2f}$ в покупках, которые уже ничего не стоят")
        self._sunk = over
        return over

    def gate(self, now):
        """Why no bid may rest now, or ""."""
        if self._stop:
            return "stop"
        if self.stopped or self.gone_for_good(now):
            return "test_stopped"
        if self.sellable is False:
            return "cannot_sell"
        if now - self._kill[0] >= 0.5 or now < self._kill[0]:
            self._kill = (now, os.path.exists(self.cfg.kill_file))
        if self._kill[1]:
            return "kill_file"
        if self.feed.age() > self.c.feed_max_age_s:
            return "feed_silent"
        if self.fast and self.feed.lag() > LATE_S:
            return "feed_late"
        if self.room() < (self.again if self.why == "positions_full" else self.c.shares * 0.45):      # the usual price of a bid: a cheaper one could still fit, but the limit is reached
            return "positions_full"
        why, b = self.broker.health()[1], self.broker.balance_usd
        if why in ("broker_fatal", "low_balance"):
            return why
        # "low_balance" pulled thousands of bids: they come back when there is money for a whole ladder, not for the next cent
        return "low_balance" if self.why == "low_balance" and b is not None and b < self.cfg.live.reserve_usd + self.again else ""

    def step(self):
        """One pass: pull what must go, place what is missing, best first."""
        now = self.clock()
        cap = min((n for n in (self.broker.limit(), self.places(now)) if n is not None), default=None)
        if self._of is not self.order or cap != self._cap:     # not on every pass: thousands of bids, hundreds of passes a second
            self._chosen, self._of = set(self.order if cap is None else self.order[:cap]), self.order
        if cap != self._cap:                                   # the exchange takes fewer (or again more) bids: the worst ones go
            self._cap = cap
            self.dirty |= set(self.sides)
        why, self.why = self.why, self.gate(now)
        if why != self.why:
            self.journal.log("trap_gate", why=self.why, before=why)
            self.dirty |= set(self.sides)
        pull, renew = [], self.cfg.live.ttl_s * 0.6
        for k in list(self.dirty):
            x = self.sides.get(k)
            if x is None or x.busy:
                if x is None:
                    self.dirty.discard(k)
                continue
            if x.oid and not self.broker.is_resting(x.oid):    # filled, expired, or removed by the exchange
                x.oid = x.price = x.hi_t = None
                x.retry_at = now + 2.0
                self.todo.add(k)
            if x.oid:
                w = self.want(k, now)
                if w is None or abs(w - x.price) > 1e-9 or (now - x.t > renew and not self.lasts(x, now)):
                    pull.append(k)
                elif x.hi_t is None and x.lo_t is None:
                    self.dirty.discard(k)
            else:
                self.dirty.discard(k)                          # nothing rests here: `todo` brings the bid
                if k not in self.idx:                          # one that is only out of places now stays: the next change of `places` may bring its bid back
                    del self.sides[k]
        if pull:
            for k in pull:
                self.sides[k].busy, self.sides[k].pt = True, now
            if self.broker.urgent:
                self._pull_all(pull)
            else:
                self.spawn(self._pull(pull))
        hot = self.broker.hot()
        if hot != self._hot:
            self._hot = hot
            self.journal.log("trap_hot", on=hot, resting=len(self.broker.orders))
        if self.todo and not self.why and now >= self._quiet and not hot and not self.broker.full() and self.broker.health()[0]:
            n, most = 0, int(self.c.ramp_from + self.c.ramp_per_min * (now - self.t0) / 60)
            for k in self.order[:most] if len(self.todo) > 500 else sorted((k for k in self.todo if self.idx.get(k, most) < most), key=self.idx.__getitem__):
                if n >= 6 or len(self._bg) > 20 * (1 + (self.c.what == "ingame")) or k not in self._chosen:
                    break
                if k not in self.todo:
                    continue
                x = self.sides.get(k)
                if x is None or x.oid or x.busy:               # a busy one comes back when its order is done
                    self.todo.discard(k)
                    continue
                if now < x.retry_at:
                    continue
                w = self.want(k, now)
                if w is None:
                    x.retry_at = now + 1.0
                    continue
                x.busy, n = True, n + 1
                self.todo.discard(k)
                self.spawn(self._place(k, w))
            if n < 6:
                self._quiet = now + 0.1                        # no other waiting place could have a bid: thousands of them are not asked again on every change of a quote
        return len(pull)

    def lasts(self, x, now):
        """Games, `kinds`: the order already lives as long as it may (it expires at the cut): no renewal."""
        m = self.M.get(x.cid) if self.c.what == "games" or self.c.kinds else None
        return m is not None and self.broker.orders[x.oid].exp >= m["end"] - 1

    def spawn(self, coro):
        t = asyncio.get_running_loop().create_task(coro)
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)

    async def _pull(self, ks):
        oids = {self.sides[k].oid: k for k in ks}
        try:
            await self.broker.cancel(list(oids), count=False)
        except Exception as e:  # noqa: BLE001  (the broker journalled it; the order is still believed resting)
            self.stats["cancel_error"] += 1
            log.warning("cancel: %s", str(e)[:200])
            await asyncio.sleep(self.PULL_AGAIN_S)             # "too many requests" or no line: not again in the next pass
        for oid, k in oids.items():
            if oid in self.broker.late:                        # gone before us: the place stays busy until the wallet has been asked (late_loop)
                self._waits[oid] = k
            else:
                self._free(oid, k, True)
        self.wake.set()

    def _free(self, oid, k, pulled=False):
        x = self.sides.get(k)
        if x is None or x.oid != oid:                          # the market has left the list meanwhile (and may be back with new places)
            return
        x.busy = False
        if not self.broker.is_resting(oid):
            if pulled and x.pt is not None:
                self.pulls.append(max(0.0, self.clock() - x.pt))
            x.oid = x.price = x.hi_t = None
            self.todo.add(k)
        self.dirty.add(k)

    async def late_loop(self):
        """Orders that were gone when they were to be pulled, a token at a time and at most eight a second: all our bots together may ask 200 balances in ten seconds."""
        while not self._stop:
            try:
                oids = await self.broker.look_late()
                for oid in oids:
                    k = self._waits.pop(oid, None)
                    if k is not None:
                        self._free(oid, k)
                if oids:
                    self.wake.set()
            except Exception as e:  # noqa: BLE001
                self.journal.log("trap_error", where="late_loop", error=repr(e)[:300])
                await asyncio.sleep(1.0)
            await asyncio.sleep(0.125)

    def gap_s(self):
        """Seconds from one new bid to the next. `pace` is the share of this bot in the 40 orders a second the exchange takes from the wallet; most of the time the shares of the others lie idle (26 Dec: the two
        ladders that wait for days have 6.6 and need one or two, on a Saturday the ladders during games want 80). The exchange says with every answer how many might go at once, 60 at rest, one count for all bots:
        as long as that is plenty a bot goes faster, those during games first, those that wait for days only when nobody else needs it; near the end everybody goes slower, for the order that must not be refused."""
        g, b = self.PLACE_GAP_S * self.slow, self.broker
        left = getattr(b, "left", None)
        if left is None or time.monotonic() - b.left_t > HEARD_S:
            return g
        return g * (SLOW if left < LOW else FAST if left >= (SPARE if self.c.what == "ingame" else SPARE_WAIT) else 1.0)

    async def _place(self, k, price):
        x, oid, cid = self.sides[k], None, k[0]
        x.nx = price
        ORDERS.set(True)                                       # (this task only)
        try:
            async with self._sem:
                if self.cfg.mode == "live":
                    t = max(time.monotonic(), self._free_at)
                    self._free_at = t + self.gap_s()
                    await asyncio.sleep(max(0.0, t - time.monotonic()))
                    price = self.want(k, self.clock())         # the book did not wait for its turn: after a start, or when a whole match stirs, that can take seconds
                if price is None:
                    x.busy, x.nx, x.retry_at = False, None, self.clock() + 1.0
                    self.stats["late_place"] += 1
                    self.todo.add(k)
                    return
                x.nx = price
                self.broker.note_market(x.tok, cid)
                end = self.M[cid]["end"] if self.c.what != "quiet" and cid in self.M else FAR_END
                if self.c.assets:                              # the exchange takes no order that would expire within three minutes: in the last ones of a window only `stop_s` takes the bids off
                    end = max(end, self.clock() + 150)
                oid = await self.broker.place_bid(x.tok, self.key(cid), "UD"[k[1]], price, self.lot(k, price), end)
        except Exception as e:  # noqa: BLE001
            self.journal.log("trap_error", where="place", error=repr(e)[:200])
        x.busy, x.nx = False, None
        if oid:
            x.oid, x.price, x.t, x.hi_t, x.no = oid, price, self.clock(), None, 0
            self.stats["placed"] += 1
        else:                                                  # refused: 20 s, 40 s ... 10 minutes (a market that takes no orders must not eat the wallet's 40 orders a second)
            x.retry_at, x.no = self.clock() + min(600.0, 20.0 * 2 ** min(x.no, 5)), x.no + 1
            self.todo.add(k)
        self.dirty.add(k)
        self.wake.set()

    # ---------------------------------------------------------------- fills
    def key(self, cid):
        return self.M[cid]["slug"] if cid in self.M else cid

    def depth_of(self, cid, s, f):
        """How deep the bid of this fill stood: by its order, by its price while the answer to the order is on its way, else the first rung. A bid at a fixed price stood under the best bid of
        the seconds before, or (the news of the purchase came late) under the last one it was allowed to rest under."""
        ks = [(k, self.sides[k]) for k in self.ladder(cid, s) if k in self.sides]
        for hit in (lambda x: x.oid == f["order_id"], lambda x: x.nx is not None and abs(x.nx - f["price"]) < 5e-4, lambda x: x.price is not None and abs(x.price - f["price"]) < 5e-4):
            x = next((x for _, x in ks if hit(x)), None)
            if x is not None:
                return round(max(self.c.gap, max(self.before(cid, s), x.top) - f["price"]), 4) if x.fixed else x.d
        return self.rungs[0][0] if self.hang else self.c.gap

    def on_fill(self, f):
        """Called by the broker once for every fill of ours, bids and asks."""
        if f["order_id"] in self.broker.sells:
            p = next((p for p in self.pos.values() if p["tok"] == f["token"]), None)
            if p is not None:
                self.sold(p, f["size"], f["price"], 0.0, "ask")
            return
        k = self.tok.get(f["token"])
        if k is None:
            self.journal.log("trap_error", where="fill", error=f"unknown token {f['token'][:12]}")
            return
        cid, s = k
        m, now, pid = self.M.get(cid), self.clock(), f"{cid}|{s}"
        p = self.pos.get(pid)
        first, deep = p is None, self.depth_of(cid, s, f)
        x = next((self.sides[z] for z in self.ladder(cid, s) if z in self.sides and self.sides[z].oid == f["order_id"]), None)
        late = round(1000 * (now - x.pt)) if x is not None and x.busy and x.pt else None      # ms since its cancel was sent: a bid that was too slow on its way out
        if first:
            m = m or {"slug": f["key"], "ev": "?", "title": f["key"], "names": ["Yes", "No"], "fee": 0.05, "end": now + 86400, "tok": ["", ""], "fam": None, "evol": T.MIN_EVENT}
            p = self.pos[pid] = {"cid": cid, "s": s, "tok": f["token"], "other": m["tok"][1 - s], "slug": m["slug"], "ev": m["ev"], "title": m["title"], "name": m["names"][s], "fee": m["fee"],
                                 "end": m["end"], "n": 0.0, "price": f["price"], "t": round(now, 1), "target": round(min(0.99, f["price"] + deep), 2), "deep": deep,
                                 "best": self.best(cid, s), "score": round(self.score.get(k, 0.0), 5), "rank": self.place.get(k),
                                 "fam": m["fam"] if m["evol"] >= T.MIN_EVENT or self.c.what != "quiet" else "small", "bought": 0.0, "paid": 0.0, "got": 0.0, "ask": None, "busy": False, **FRESH}
            self.bets += 1
            if self.c.what == "games":
                self.done[cid] = m["end"] + self.c.cut_s
        p["deep"], p["target"] = max(p.get("deep", deep), deep), min(p["target"], round(min(0.99, f["price"] + deep), 2))      # every rung stood under (about) the same best bid
        if self.c.what == "ingame":                            # each rung of a side buys once
            p["deep"], p["target"] = min(p["deep"], deep), 1.0
            p["old"] = max(p.get("old", 0.0), self.before(cid, s))
            self.done[f"{cid}|{s}|{deep:g}"] = now
        p["last"] = now
        p["price"] = round((p["n"] * p["price"] + f["size"] * f["price"]) / (p["n"] + f["size"]), 6)
        p["n"], p["bought"], p["paid"] = round(p["n"] + f["size"], 6), round(p["bought"] + f["size"], 6), round(p["paid"] + f["size"] * f["price"], 6)
        self.save()
        self.journal.log("fill", mode=self.cfg.mode, key=p["slug"], side="UD"[s], price=f["price"], size=f["size"], order_id=f["order_id"], n=p["n"], target=p["target"],
                         best=p["best"], score=p["score"], rank=p.get("rank"), fam=p.get("fam"), depth=deep, first=first, pull_ms=late, old=p.get("old"), vol=round((m or {}).get("vol", 0.0)), to_end_h=round((p["end"] - now) / 3600, 2))
        self.dirty |= {k for z in (0, 1) for k in self.ladder(cid, z) if k in self.sides}
        self.wake.set()

    def on_unfill(self, f):
        """A trade that failed on chain after it was counted."""
        for pid, p in list(self.pos.items()):
            if p["slug"] == f["key"] and "UD"[p["s"]] == f["side"]:
                if f["order_id"] in self.broker.sells:
                    p["n"], p["got"] = round(p["n"] + f["size"], 6), round(p["got"] - f["size"] * f["price"], 6)
                else:
                    p["n"], p["bought"], p["paid"] = (round(p[a] - b, 6) for a, b in (("n", f["size"]), ("bought", f["size"]), ("paid", f["size"] * f["price"])))
                    if p["n"] <= DUST and p["got"] == 0:
                        del self.pos[pid]
                self.save()
                return

    def sold(self, p, n, price, fee, how):
        p["n"], p["got"] = round(p["n"] - n, 6), round(p["got"] + n * price - fee, 6)
        self.journal.log("trap_sale", mode=self.cfg.mode, key=p["slug"], side="UD"[p["s"]], size=n, price=round(price, 4), fee=round(fee, 4), how=how, left=p["n"])
        if p["n"] <= DUST:
            self.close(p, how)
        self.save()

    def close(self, p, how):
        """The position is over: one `settle` record, the way /status and the digests read it."""
        self.pos.pop(f"{p['cid']}|{p['s']}", None)
        pnl, day = p["got"] - p["paid"], self._day()
        self.realized += pnl
        self.lost += pnl < 0
        self.by_day[day] = round(self.by_day.get(day, 0.0) + pnl, 6)
        held = (self.clock() - p["t"]) / 3600
        self.journal.log("settle", mode=self.cfg.mode, key=p["slug"], winner=p["name"], cost=round(p["paid"], 4), pnl=round(pnl, 4), how=how, held_h=round(held, 2),
                         shares=p["bought"], price=p["price"], side="UD"[p["s"]], score=p["score"], rank=p.get("rank"), fam=p.get("fam"), deep=p.get("deep"), total=round(self.realized, 4),
                         text=f"{p['title'][:90]}\n«{p['name']}» {p['bought']:g} шт: куплено за {p['paid']:.2f}$, получено {p['got']:.2f}$ (через {held:.1f} ч)")
        if not self.stopped and self.realized <= -self.c.test_stop + 1e-9:
            self.stopped = f"тест «Ловушек» потерял {-self.realized:.2f}$ (предел {self.c.test_stop:g}$)"
            self.journal.log("kill", mode=self.cfg.mode, reason=self.stopped)
        self.save()

    # ---------------------------------------------------------------- selling
    async def tend(self, p):
        """One open position: an ask at the old best bid, after hold_h the best bid."""
        now, key, side = self.clock(), p["slug"], "UD"[p["s"]]
        b, late = self.best(p["cid"], p["s"]), now >= p["end"] if self.c.what == "games" else now - p["t"] >= self.c.hold_h * 3600
        if self.cfg.mode == "live" and not p.get("told") and p["n"] > 0 and now - p["t"] >= 1:       # one message for all the bids a sweep has reached
            p["told"] = True
            what = "окна" if self.c.assets else "рынка" if self.c.kinds else "матча"
            then = f"продаём по {p['target']:.2f}" if self.c.what != "ingame" else f"сразу выставляю на продажу чуть дешевле других (до падения было {p['old']:.2f})" if self.c.offer and p.get("old") and p["n"] >= 5 else f"продадим, если цена вернётся к {p['old']:.2f}, иначе держим до конца {what}" if self.c.back and p.get("old") else f"держим до конца {what}"
            self.journal.log("probe", mode="live", text=f"сработала ловушка: {p['n']:g} шт «{p['name']}» по {p['price']:.2f} ({p['n'] * p['price']:.2f}$), {then} · {p['title'][:90]}")
        if self.c.what == "ingame":
            return await (self.offer(p, b, now) if self.c.offer else self.sell_back(p, b, now))
        if p["ask"] and not self.broker.is_resting(p["ask"]):
            p["ask"] = None
        if p["no"] >= 10 and not p["ask"] and now - p["t"] > 900:                    # refused again and again: are the shares there at all?
            p["no"] = 0
            await self.recount(p)
        elif late or (p["n"] < 5 - 1e-6 and not p["ask"]):     # too late, or too few shares for a resting order: into the bids
            floor = max(0.01, math.floor((b or 0) * 100 - 2 + 1e-6) / 100) if late else p["target"]
            if p["n"] < 1 or b is None or b < floor - 1e-9 or now < p["next"]:
                return
            if p["ask"]:
                await self.broker.cancel([p["ask"]])
                p["ask"] = None
                return                                         # what filled meanwhile is counted first
            p["next"] = now + (300 if late and self.c.what == "quiet" else 20)
            r = await self.broker.fak_sell(p["tok"], key, side, floor, p["n"])
            p["no"] = 0 if r else p["no"] + 1
            if r:
                self.sold(p, r["size"], r["price"], p["fee"] * r["price"] * (1 - r["price"]) * r["size"], "time" if late else "bids")
                if 0 < p["n"] < 1:
                    p["n"] = 0.0                               # less than one share cannot be sold: written off
                    self.close(p, "time" if late else "bids")
        else:
            price = min(0.99, max(p["target"], math.ceil(((b or 0) + 0.01) * 100 - 1e-6) / 100))
            if p["ask"]:
                more = p["n"] - self.broker.orders[p["ask"]].remaining >= 1          # the bid went on filling after its first part was offered
                if (p["askp"] > price + 0.005 or more) and now - p["lowered"] >= 60:           # the book went down again: no need to ask more than the rule
                    p["lowered"] = now
                    await self.broker.cancel([p["ask"]])
                    p["ask"] = None                            # the new one on the next pass, after the last fills of this one were counted
            elif now >= p["next"]:
                p["ask"], p["askp"] = await self.broker.place_ask(p["tok"], key, side, price, p["n"]), price
                p["no"] = 0 if p["ask"] else p["no"] + 1       # a fresh purchase cannot be sold for some seconds
                p["next"] = 0 if p["ask"] else now + min(300, 3 * p["no"])

    def offer_at(self, p, book, o, now=0.0):
        """The price of our offer on this book of the whole market: a cent under the cheapest five shares of the others, above the best bid, never under `offer` x the price before the fall (nobody shall lure it down
        with five cheap shares). Nobody else sells: the price before. What another bot of this wallet offers there is ours too, or the two would undercut each other down to the bids; the same for our own offer of
        a moment ago in a book that is late."""
        own, was = collections.Counter(), p.get("was")
        for q, n in [*self.asks_of_others(p["cid"], p["s"]), *([(o.price, o.remaining)] if o is not None else []), *([was[:2]] if was and now < was[2] else [])]:
            own[round(q, 4)] += n
        n, best, old = 0.0, None, p.get("old") or p["price"]
        for q, size in sorted((float(x["price"]), float(x["size"])) for x in book.get("asks") or []):
            n += max(0.0, size - own[round(q, 4)])
            if n >= 5 - 1e-6:
                best = q
                break
        bid = max((float(x["price"]) for x in book.get("bids") or []), default=0.0)
        q = old if best is None else math.ceil(best * 100 - 1e-6) / 100 - 0.01
        q = round(min(0.99, max(q, math.floor(bid * 100 + 1e-6) / 100 + 0.01, math.ceil(self.c.offer * old * 100 - 1e-6) / 100)), 2)
        return None if bid >= q - 1e-9 else q                  # somebody pays 99 cents: no offer can stand above that

    async def offer(self, p, b, now):
        """ingame, `offer`. The shares stand at the best price of the other sellers less a cent, from the moment they can be sold to the end of the market. After one order that ran through a thin book the next buyer
        takes them within a minute or two at about the price before; after a goal they go at the new price, before it has fallen on. Every order counted this earns a quarter more than the sale at 90 % of the old price,
        with half its worst day (reports/196: chosen on 84 days, confirmed on two months nobody had looked at)."""
        o = self.broker.orders.get(p["ask"]) if p["ask"] else None
        if o is None:
            p["ask"] = None                                    # sold, run out, or taken off by the exchange with its market
            if p["n"] < 5 - 1e-6:                              # too few for an order that rests
                return await self.sell_back(p, b, now)
        elif p["n"] < 5 - 1e-6:
            return                                             # the rest of an offer: it stays where it is, a new one would be too small
        if now - p["last"] < SETTLE_S or now < max(p["look"], p["next"]):
            return
        p["look"] = now + OFFER_S
        try:
            q = self.offer_at(p, await asyncio.to_thread(self._get, CLOB + "/book", {"token_id": p["tok"]}), o, now)
        except Exception as e:  # noqa: BLE001  (no answer, or the market is over: what rests stays, the result comes by itself)
            p["miss"] += 1
            p["look"] = now + min(60, 5 * p["miss"])
            self.stats["book_error"] += 1
            log.warning("book of %s: %s", p["slug"], str(e)[:120])
            return
        p["miss"] = 0
        if q is None:                                          # 26 Dec 2026, 10:45 UTC: ten shares bought at 30 and 40 cents, worth 99 five seconds later; the offer at 99 was refused ("order crosses book") for half an hour
            return await self.sell_back(p, b, now) if o is None else None
        if o is not None:
            p["up"] = (p["up"] or now) if q > o.price + 0.005 else 0
            if not (q < o.price - 0.005 or p["up"] and now - p["up"] >= OFFER_UP_S or p["n"] - o.remaining >= 1 or now - o.t > OFFER_TTL_S / 2):
                return
            p["was"] = [o.price, o.remaining, now + OFFER_OLD_S]
            gone = await self.broker.cancel([p["ask"]])
            p["ask"], p["up"] = None, 0
            if gone:                                           # sold in this very moment: the account stream tells how many, then the next look
                p["look"] = self.clock() + 1
                return
        if p["n"] < 5 - 1e-6 or self.pos.get(f"{p['cid']}|{p['s']}") is not p:
            return
        p["ask"], p["askp"] = await self.broker.place_ask(p["tok"], p["slug"], "UD"[p["s"]], q, p["n"], ttl_s=OFFER_TTL_S, again_s=2.0), q
        p["no"] = 0 if p["ask"] else p["no"] + 1               # a fresh purchase cannot be sold for some seconds
        p["next"] = 0 if p["ask"] else now + min(60, 2 * p["no"])
        self.save()                                            # the other bots of the wallet read there what we offer

    async def sell_back(self, p, b, now):
        """ingame. Somebody ran through an empty book and the quotes are back where they were: the shares go to the bids, at most two cents under the best one, as long as that is `back` of the
        old price. Where the price did not come back (a goal), they are held to the end: at a cent or two there is nothing to sell. On the tapes this earns about as much as holding everything,
        with a third less money in open positions and half the drawdown."""
        old = p.get("old") or 0.0
        if not self.c.back or p["n"] < 1 or b is None or now < p["next"] or old < p["price"] + 0.05 or b < self.c.back * old - 1e-9:
            return
        floor = max(math.ceil(self.c.back * old * 100 - 1e-6), math.floor(b * 100 - 2 + 1e-6)) / 100
        p["next"] = now + 5
        r = await self.broker.fak_sell(p["tok"], p["slug"], "UD"[p["s"]], floor, p["n"])
        p["no"] = 0 if r else p["no"] + 1
        if not r:                                              # a fresh purchase cannot be sold for some seconds; nobody there at this price
            p["next"] = now + min(120, 5 * p["no"])
            return
        self.sold(p, r["size"], r["price"], p["fee"] * r["price"] * (1 - r["price"]) * r["size"], "back")
        if 0 < p["n"] < 1:
            p["n"] = 0.0                                       # less than one share cannot be sold: written off
            self.close(p, "back")

    async def position_loop(self):
        while not self._stop:
            for p in list(self.pos.values()):
                if p["busy"]:
                    continue
                p["busy"] = True
                try:
                    await self.tend(p)
                except Exception as e:  # noqa: BLE001  (a sale without an answer: the wallet knows what is left)
                    self.stats["sale_error"] += 1
                    self.journal.log("trap_error", where="sale", key=p["slug"], error=repr(e)[:200])
                    p["next"], p["no"] = self.clock() + 600, 99
                finally:
                    p["busy"] = False
            await self.nap(1.0)

    async def recount(self, p):
        try:
            n = await self.broker.shares_of(p["tok"])
        except Exception as e:  # noqa: BLE001
            self.journal.log("trap_error", where="recount", key=p["slug"], error=repr(e)[:200])
            return
        if n is not None and n < p["n"] - 0.01 and self.clock() - p["t"] > 900:       # a fresh purchase may still be on its way into the wallet
            b = self.best(p["cid"], p["s"]) or p["price"]
            self.sold(p, round(p["n"] - n, 6), b, 0.0, "recount")

    def resolved(self, m):
        """Payout of one share of each token once the market is over, else None."""
        try:
            pr = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
        except ValueError:
            return None
        return pr if m.get("closed") and len(pr) == 2 and abs(sum(pr) - 1) < 1e-6 and (str(m.get("umaResolutionStatus") or "").lower() == "resolved" or max(pr) > 0.999) else None

    async def result_loop(self):
        while not self._stop:
            for p in list(self.pos.values()):
                try:
                    r = await asyncio.to_thread(self._get, GAMMA + "/markets", {"condition_ids": p["cid"], "closed": "true"})
                    ms = r if isinstance(r, list) else r.get("data") or r.get("markets") or []
                    pay = self.resolved(ms[0]) if ms else None
                except Exception as e:  # noqa: BLE001
                    log.warning("result of %s: %s", p["slug"], str(e)[:120])
                    continue
                if pay is not None and f"{p['cid']}|{p['s']}" in self.pos:
                    if p["ask"]:
                        await self.broker.cancel([p["ask"]])
                    self.broker.decided[p["tok"]] += p["n"]
                    self.sold(p, p["n"], pay[p["s"]], 0.0, "result")
            await self.nap(60 if self.c.assets else 300 if self.c.what == "ingame" else 900)

    # ---------------------------------------------------------------- the lists
    async def universe_loop(self):
        while not self._stop:
            try:
                now = self.clock()
                if self.c.what == "games":
                    U = await asyncio.to_thread(T.fetch_games, self._get, now, self.c.ahead_h, self.c.cut_s)
                    ends = {m["cid"]: m["end"] for m in U}
                    for p in self.pos.values():
                        p["end"] = ends.get(p["cid"], p["end"])        # the listed start moves
                    self.done = {c: t for c, t in self.done.items() if t > now - 2 * 86400}
                elif self.c.what == "ingame":
                    if self.c.assets:
                        U = await asyncio.to_thread(T.fetch_updown, self._get, now, self.c.assets, self.c.periods, self.c.ahead_s)
                    elif self.c.kinds:                         # not where another live bot has shares: two sales of the same purchase
                        U = await (asyncio.to_thread(T.fetch_temperature, self._get, now, self.c.max_volume) if self.c.kinds == [T.TEMP] else asyncio.to_thread(T.fetch_wide, self._get, now, self.c.kinds, self.c.max_volume))
                        taken = {c for (c, _), n in self.neighbours().items() if n > DUST}
                        U = [m for m in U if m["cid"] not in taken]
                    else:
                        U = [m for m in await asyncio.to_thread(T.fetch_ingame, self._get, now, self.c.back_h, self.c.max_volume, self.c.tags) if self.held(m)]
                    self.done = {c: t for c, t in self.done.items() if t > now - (9 if self.c.kinds else 2) * 86400}      # a rung of a market side buys once
                else:
                    U = await asyncio.to_thread(T.fetch_universe, self._get, now, self.c.end_days, self.c.min_volume, self.c.min_event, 0.2, self.c.extra)
                held = {p["cid"] for p in self.pos.values()}
                for d in (self.ref, self.score, self.place, self.was) if self.c.what != "quiet" else ():      # 14 000 new markets every day
                    for k in [k for k in d if k[0] not in self.M and k not in self.sides]:
                        del d[k]
                self.M = {**{c: m for c, m in self.M.items() if c in held}, **{m["cid"]: m for m in U}}
                self.tok.update({t: (m["cid"], s) for m in U for s, t in enumerate(m["tok"])})
                near = [m["cid"] for m in U if self.near(m)] if self.c.what == "quiet" else []          # only these can have a bid soon; the others are read when they come near
                miss, old = [c for c in near if c.lower() not in self.F], [c for c in near if c.lower() in self.F]
                if miss:
                    got = await asyncio.to_thread(T.fetch_orders, self._get, miss, now)
                    self.F.update({c.lower(): (now, got.get(c.lower(), [])) for c in miss})
                if old and now - self.f_t >= self.c.rank_every_s:      # what was traded since the last read
                    since = min(self.F[c.lower()][0] for c in old)
                    got = await asyncio.to_thread(T.fetch_orders, self._get, old, now, since)
                    self.F.update({c.lower(): (now, [o for o in self.F[c.lower()][1] if now - T.WINDOW_S < o[0] < since] + got.get(c.lower(), [])) for c in old})
                self.f_t = now if not self.f_t or now - self.f_t >= self.c.rank_every_s else self.f_t
                if self.sellable is None and U:
                    self.sellable = await self.broker.can_sell(U[0]["tok"][0])
                    if not self.sellable:
                        self.journal.log("mm_live_error", mode=self.cfg.mode, where="allowance", error="the exchange may not move the shares of this wallet: no bid is placed")
                n = self.rank()
                self.save()
                self.journal.log("trap_rank", markets=len(U), sides=n, chosen=len(self.order), read=len(miss),
                                 top=[(self.key(k[0])[:50], k[1], round(self.score.get(k, 0.0), 4)) for k in [k for k in self.order if len(k) == 2][:8]], in_sides=len({k[:2] for k in self.order}), expect=round(self.expect, 2), small=sum(m["evol"] < T.MIN_EVENT for m in U) if self.c.what == "quiet" else 0, extra=sum(m["fam"] in ("crypto", "season") for m in U),
                                 finance=sum(m["fam"] == "finance" for m in U))
            except Exception as e:  # noqa: BLE001
                self.stats["universe_error"] += 1
                self.journal.log("feed_error", feed="universe", error=repr(e)[:200])
                await self.nap(60)
                continue
            await self.nap(self.c.universe_every_s)

    def log_status(self):
        low, self.broker.left_low = getattr(self.broker, "left_low", None), None
        now, bids, line = self.clock(), [o for k, o in self.broker.orders.items() if k not in self.broker.sells], getattr(self.broker, "fresh", None)
        marks = sum(p["n"] * (self.best(p["cid"], p["s"]) or 0.0) + p["got"] - p["paid"] for p in self.pos.values())
        self.journal.log("status", open_worst=round(self.open_cost(), 2), places=self._places, wants=self.wants, resting=len(bids), resting_usd=round(self.broker.open_usd(), 2), chosen=len(self.order), why=self.why,
                         positions=len(self.pos), asks=sum(k in self.broker.sells for k in self.broker.orders), marks=round(marks, 2), total=round(self.realized, 4), bets=self.bets, lost=self.lost, room=round(self.room(), 2),
                         stats=dict(self.stats), broker=dict(self.broker.stats), conn=[line.turns, line.n] if line else None, latency=self.broker.latency_report(), feed=dict(self.feed.stats), feed_age=round(self.feed.age(), 1), watch=self.watch.report() if self.watch else None,
                         orders_left=low, oldest_h=round(max(((now - p["t"]) / 3600 for p in self.pos.values()), default=0.0), 1), loop_ms=self.spread(self.lates), pull_ms=self.spread(self.pulls))

    @staticmethod
    def spread(d):
        """Milliseconds: the middle one, 95 and 99 of 100, the worst; the next ten minutes begin empty."""
        v = sorted(d)
        d.clear()
        return [round(1000 * v[min(len(v) - 1, int(len(v) * q))], 1) for q in (0.5, 0.95, 0.99, 1.0)] if v else None

    async def pulse(self):
        """How late this loop comes to what is due: a bid that has to go waits for it too."""
        while not self._stop:
            t = time.monotonic()
            await asyncio.sleep(0.05)
            self.lates.append(time.monotonic() - t - 0.05)

    async def nap(self, s):
        t = time.monotonic() + s
        while not self._stop and time.monotonic() < t:
            await asyncio.sleep(min(1.0, max(0.01, t - time.monotonic())))

    async def run(self):
        if self.stopped and not self.pos:
            self.journal.log("trap_refused", reason=self.stopped)
            log.warning("the test is over: %s", self.stopped)
            return
        self.broker.need_usd, self.broker.holding = self.again, bool(self.pos)       # `gate` keeps the bids off as long as the wallet has less than the reserve
        await self.broker.start()
        await self.broker.clear_leftovers(self.left)
        self.journal.log("start", mode=self.cfg.mode, depth=self.c.depth, shares=self.c.shares, rungs=self.c.rungs, cheap=self.c.cheap, max_bids=self.c.max_bids, max_positions_usd=self.c.max_positions_usd,
                         test_stop=self.c.test_stop, open=len(self.pos), total=round(self.realized, 4))
        self.M = {p["cid"]: {"cid": p["cid"], "tok": self._pair(p), "slug": p["slug"], "ev": p["ev"], "title": p["title"], "names": ["Yes", "No"], "end": p["end"], "vol": 0.0,
                             "bid": 0.0, "ask": 1.0, "tick": 0.01, "min": 5.0, "fee": p["fee"], "fam": p.get("fam"), "evol": T.MIN_EVENT} for p in self.pos.values() if p.get("other")}
        self.tok = {t: (c, s) for c, m in self.M.items() for s, t in enumerate(m["tok"])}
        for t, (c, s) in self.tok.items():
            self.broker.tokens.setdefault(t, (self.M[c]["slug"], "UD"[s], FAR_END))
        self.follow()
        tasks = [asyncio.create_task(f()) for f in (self.feed.run, self.universe_loop, self.position_loop, self.result_loop, self.pulse, self.late_loop, *([self.watch.run] if self.watch else []))]
        status, scan, told = time.monotonic(), 0.0, 0.0
        try:
            while not self._stop and not (self.stopped and not self.pos):
                try:
                    await asyncio.wait_for(self.wake.wait(), 0.25)
                except asyncio.TimeoutError:
                    pass
                self.wake.clear()
                t = time.monotonic()
                if t - scan >= (ROUND_S / PARTS if self.c.what == "ingame" else ROUND_S):      # the raising of bids, the renewal of old ones and the forgotten orders need the clock, not the book
                    scan = t
                    self.dirty.update(self.part() if self.c.what == "ingame" else self.sides)
                    self.broker.gc()
                try:
                    if self.watch and t - told >= 1:
                        told = t
                        self.tell_watch(self.clock())
                    self.step()
                except Exception as e:  # noqa: BLE001
                    self.stats["step_error"] += 1
                    if self.stats["step_error"] <= 5:
                        self.journal.log("trap_error", where="step", error=repr(e)[:300])
                    await asyncio.sleep(1.0)
                if t - status >= 600:
                    status = t
                    self.log_status()
                await asyncio.sleep(0.05)
        finally:
            self._stop = self.feed.stop = self.broker._stopping = True   # no new order from here on
            if self.watch:
                self.watch.stop = True
            await asyncio.gather(*self._bg, return_exceptions=True)      # an order on its way first, then every order is pulled, then the rest is closed
            try:
                await self.broker.stop()
            finally:
                for x in tasks:
                    x.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                if self.watch:
                    await self.watch.end()
            self.save()
            self.log_status()
            self.journal.log("stopped", mode=self.cfg.mode, open=len(self.pos), total=round(self.realized, 4))

    @staticmethod
    def _pair(p):
        return [p["tok"], p["other"]] if p["s"] == 0 else [p["other"], p["tok"]]
