""" "Ловушки" (pmbot/traps.py, pmbot/bot/traps.py, reports/174): the bids follow the rule that was tested, the money limits hold, orders are only ever cancelled by id."""
import asyncio
import collections
import json
import os
import re
import time
import types

import pytest

from pmbot import notify, ops
from pmbot import traps as T
from pmbot.bot import bookfeed as bf
from pmbot.bot import traps as tb
from test_maker_live import ENV, OK_GEO, WALLET, FakeClient, J, Pager, trade

ROOT = os.path.join(os.path.dirname(__file__), "..")
PAPER, LIVE = (os.path.join(ROOT, "config", f) for f in ("traps.toml", "traps_live.toml"))
NOW = 1798200000.0

tb.Traps.PLACE_GAP_S = 0.0            # the pace of real orders (its own test sets it)


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------------------------------------ the markets and the ranking
def gamma_market(i, bid=.50, ask=.52, **kw):
    return {"conditionId": f"0xc{i}", "clobTokenIds": json.dumps([f"y{i}", f"n{i}"]), "outcomes": '["Yes", "No"]', "slug": f"m{i}", "question": f"Market {i}?", "active": True,
            "closed": False, "acceptingOrders": True, "enableOrderBook": True, "endDate": "2027-03-31T00:00:00Z", "volumeNum": 5000, "bestBid": bid, "bestAsk": ask,
            "orderPriceMinTickSize": 0.01, "orderMinSize": 5, "feeSchedule": {"rate": 0.04}, **kw}


def test_only_quiet_open_markets_that_end_later():
    ev = lambda slug, tags, ms, usd=50000: {"slug": slug, "tags": [{"slug": t} for t in tags], "endDate": "2027-03-31T00:00:00Z", "markets": ms, "volume": usd}  # noqa: E731
    pages = [{"events": [ev("a", ["politics"], [gamma_market(1), gamma_market(2, closed=True), gamma_market(3, volumeNum=100)]),
                         ev("b", ["politics", "sports"], [gamma_market(4)]), ev("c", ["crypto"], [gamma_market(5)])], "next_cursor": "x"},
             {"events": [ev("d", ["ai", "tech"], [gamma_market(6), gamma_market(7, endDate="2026-12-28T00:00:00Z"), gamma_market(8, clobTokenIds="broken")]),
                         ev("e", ["finance", "ipo"], [gamma_market(9)]), ev("f", ["politics"], [gamma_market(10)], usd=19999), ev("g", ["politics", "finance"], [gamma_market(11)]),
                         ev("h", ["finance", "crypto"], [gamma_market(12)])], "next_cursor": None}]
    asked = []

    def get(url, q):
        asked.append(q)
        return pages[len(asked) - 1]
    U = T.fetch_universe(get, NOW, pause=0)
    assert [(m["slug"], m["fam"]) for m in U] == [("m1", "quiet"), ("m6", "quiet"), ("m9", "finance"), ("m11", "finance")]
    assert asked[1]["after_cursor"] == "x" and asked[0]["end_date_min"] == "2027-01-01T12:00:00Z" and asked[0]["volume_min"] == 20000
    asked.clear()
    assert [m["slug"] for m in T.fetch_universe(get, NOW, min_event=2000.0, pause=0)] == ["m1", "m6", "m9", "m10", "m11"] and asked[0]["volume_min"] == 2000      # paper
    asked.clear()                                                              # the paper twin also watches crypto and season markets
    assert [(m["slug"], m["fam"]) for m in T.fetch_universe(get, NOW, pause=0, extra=True)] == [("m1", "quiet"), ("m4", "season"), ("m5", "crypto"), ("m6", "quiet"), ("m9", "finance"),
                                                                                                 ("m11", "finance"), ("m12", "crypto")]
    assert T.family(["sports", "games", "nba"], True) is None and T.family(["crypto", "up-or-down"], True) is None and T.family(["weather"], True) is None and T.family(["nba"]) is None
    m = U[0]
    assert m["tok"] == ["y1", "n1"] and m["fee"] == .04 and m["min"] == 5 and m["end"] == T.parse_ts("2027-03-31T00:00:00Z")


def rows(cid, tx, t, taker, makers):
    """A transaction as the data-api gives it: the taker first, then the makers it met."""
    s, o = taker
    return [{"condition_id": cid, "transaction_hash": tx, "timestamp": t, "side": s, "outcome_index": o, "price": .5, "size": 1}] + [
        {"condition_id": cid, "transaction_hash": tx, "timestamp": t, "side": ms, "outcome_index": mo, "price": p, "size": n} for ms, mo, p, n in makers]


def test_an_order_is_its_makers_from_the_first_to_the_worst_level():
    R = rows("0xA", "t2", NOW - 50, ("SELL", 0), [("BUY", 0, .50, 10), ("BUY", 0, .41, 5), ("SELL", 1, .62, 5)]) \
        + rows("0xA", "t1", NOW - 90, ("BUY", 1), [("BUY", 0, .55, 2)]) + rows("0xA", "t0", NOW - 99, ("BUY", 0), [("SELL", 0, .60, 4), ("BUY", 1, .33, 4)]) \
        + rows("0xB", "t9", NOW - 9, ("BUY", 0), [])
    o = T.orders_of(R)
    assert set(o) == {"0xa"} and [x[0] for x in o["0xa"]] == [NOW - 99, NOW - 90, NOW - 50]           # a row without its maker says nothing about the book
    assert [x[1] for x in o["0xa"]] == [1, -1, -1]                                                    # buying NO hits the YES bids
    assert o["0xa"][2][2:4] == (.50, .38) and o["0xa"][0][2:4] == (.60, .67)
    k10, k5, n, usd, age = T.features(o["0xa"], NOW)
    assert (k10, k5, n) == (1, 2, 3) and usd == pytest.approx(10 * .5 + 5 * .41 + 5 * .38 + 2 * .55 + 4 * .40 + 4 * .33) and age == pytest.approx(50 / 3600)
    assert T.features([], NOW) == (0, 0, 0, 0, 336.0)
    assert T.features(o["0xa"], NOW + 20 * 86400)[2] == 0                                             # only the last 14 days


def test_swept_markets_come_first():
    calm, swept = (0, 0, 40, 2000., 2.), (3, 6, 40, 2000., 2.)
    assert T.expected_fills(swept, .6, .02) > 3 * T.expected_fills(calm, .6, .02) > 0
    assert T.expected_fills(calm, .6, .02) == pytest.approx(0.004617, abs=2e-6)                      # pins the weights of the study
    c = [(9, "e1", "a"), (8, "e1", "b"), (7, "e1", "c"), (1, "e2", "d"), (2, "e3", "e")]
    assert T.choose(c, 3, 2) == ["a", "b", "e"] and T.choose(c, 9, 9) == ["a", "b", "c", "e", "d"]


def test_bids_are_whole_cents_under_the_best():
    assert [T.bid_price(b, .20) for b in (.50, .505, .509, .21, .205, .90)] == [.30, .30, .30, .01, None, .70]


def test_history_is_read_in_pages_and_only_the_new_part():
    calls = []

    def get(url, q):
        calls.append(q)
        first = "cursor" not in q
        t = NOW - (100 if first else 200)
        return {"data": rows("0xA", "a" if first else "b", t, ("SELL", 0), [("BUY", 0, .5, 1)]), "pagination": {"next_cursor": "n" if first else None, "has_more": first}}
    o = T.fetch_orders(get, ["0xA"], NOW, pause=0)
    assert [x[0] for x in o["0xa"]] == [NOW - 200, NOW - 100] and calls[0]["taker_only"] == "false" and calls[0]["start"] == NOW - T.WINDOW_S
    calls.clear()
    assert [x[0] for x in T.fetch_orders(get, ["0xA"], NOW, since=NOW - 150, pause=0)["0xa"]] == [NOW - 100]
    n = len(calls)
    T.fetch_orders(get, [f"0x{i}" for i in range(45)], NOW, pause=0)
    assert len(calls) - n == 6 and max(len(q["condition"].split(",")) for q in calls) == 20           # the exchange answers at most 20 markets a request


# ------------------------------------------------------------------------------------------------ the feed
def make_feed(books=None):
    seen, trades = {}, []
    f = bf.BookFeed(lambda i, b, a: seen.setdefault(i, []).append((b, a)), lambda *a: trades.append(a), books=books or (lambda toks: []), mono=lambda: f.t)
    f.t = 100.0
    return f, seen, trades


def test_feed_reads_best_prices_and_trades():
    f, seen, trades = make_feed()
    f.want({"m": ("1", "2")})
    msg = '{"market":"0x","price_changes":[{"asset_id":"1","price":"0.4","size":"0","side":"BUY","hash":"h","best_bid":"0.41","best_ask":"0.45"},{"asset_id":"2","price":"0.6","size":"0","side":"SELL","hash":"h","best_bid":"0.55","best_ask":"0.59"}],"event_type":"price_change"}'
    f.message(msg)
    f.message(msg)
    assert seen["m"] == [(.41, .45)]                                                                  # told once, when it changed
    f.message(json.dumps([{"event_type": "book", "asset_id": "1", "bids": [{"price": "0.3"}, {"price": "0.44"}], "asks": []}]))
    f.message(json.dumps({"event_type": "last_trade_price", "asset_id": "2", "side": "SELL", "price": "0.4", "size": "7", "timestamp": "5"}))
    f.message("PONG")
    assert seen["m"][-1] == (.44, 1.0) and trades == [("m", 1, "SELL", .4, 7.0, 5)]
    f.want({})
    f.message(msg)
    assert len(seen["m"]) == 2 and not f.tok and not f.top and f.age() == 0


def test_an_old_answer_does_not_overwrite_the_stream():
    async def go():
        books = lambda toks: [(t, .10, .90) for t in toks]  # noqa: E731
        f, seen, _ = make_feed(books)
        f.want({"m": ("1", "2"), "k": ("3", "4")})
        await f.snapshot()
        assert f.top == {"m": (.10, .90), "k": (.10, .90)} and not f.need

        def late(toks):                                       # the stream speaks while the REST answer is on its way
            f.t += 1
            f.message('{"market":"0x","price_changes":[{"asset_id":"1","best_bid":"0.50","best_ask":"0.52"}]}')
            return [(t, .20, .80) for t in toks]
        f._books, f.need = late, {"m", "k"}
        await f.snapshot()
        assert f.top == {"m": (.50, .52), "k": (.20, .80)}
        f.t += 61
        assert f.age() > 60
    run(go())


def test_the_prices_of_many_markets_are_asked_together():
    """PollFeed: every best price each round, 250 markets a request, told only when it changed; a market without an answer for 15 s counts as empty."""
    async def go():
        clock, asked, seen, P = [100.0], [], {}, {str(i): (.40, .45) for i in range(600)}

        def post(toks):
            asked.append(len(toks))
            if post.down:
                raise OSError("no line")
            return {t: P[t] for t in toks if t != "7"}
        post.down = False
        f = bf.PollFeed(lambda i, b, a: seen.setdefault(i, []).append((b, a)), 1.5, post, lambda: clock[0])
        assert f.age() == 0
        f.want({f"m{i}": (str(i), f"n{i}") for i in range(600)})
        await f.round()
        assert sorted(asked) == [100, 250, 250] and f.top["m3"] == (.40, .45) and "m7" not in f.top and f.age() == 0
        P["3"] = (.10, .20)
        clock[0] += 1.5
        await f.round()
        assert seen["m3"] == [(.40, .45), (.10, .20)] and seen["m4"] == [(.40, .45)] and f.stats["changes"] == 600           # 599 at first, one more now
        f.want({"m3": ("3", "n3"), "m4": ("4", "n4")})
        assert set(f.top) == {"m3", "m4"}
        post.down = True
        clock[0] += 5
        await f.round()
        assert f.age() == 5 and f.stats["lost"] == 1 and len(seen["m3"]) == 2                                                    # a lost answer alone changes nothing
        clock[0] += 11
        await f.round()
        assert seen["m3"][-1] == seen["m4"][-1] == (0.0, 1.0) and f.age() == 16                                                  # too long: no bid rests blindly
        post.down = False
        await f.round()
        assert f.top == {"m3": (.10, .20), "m4": (.40, .45)} and f.age() == 0
        f.want({})
        clock[0] += 60
        assert f.age() == 0 and not f.top
        f.want({"m5": ("5", "n5")})
        assert f.age() == 0                                                                                                     # the silence begins with the first market

        n, f.every = [0], 0.0
        async def broken():
            n[0] += 1
            f.stop = n[0] == 2
            raise ValueError("x")
        f.round = broken
        await f.run()
        assert n[0] == 2 and f.stats["round_error"] == 2                                                                          # a broken round does not end the feed
    run(go())


def test_with_thousands_of_markets_the_ones_with_our_bids_are_asked_first(monkeypatch):
    """PollFeed on a Saturday afternoon: 8 000 markets are 32 requests, the exchange takes 50 a second."""
    async def go():
        clock, asked, P = [100.0], [], {str(i): (.40, .45) for i in range(8000)}

        def post(toks):
            asked.append(list(toks))
            return {t: P[t] for t in toks}
        ours = {f"m{i}" for i in range(0, 8000, 5)} | {"gone"}
        f = bf.PollFeed(lambda i, b, a: None, .5, post, lambda: clock[0], first=lambda: ours)
        f.want({f"m{i}": (str(i), f"n{i}") for i in range(8000)})
        for k in range(1, 4):
            asked.clear()
            n = await f.round()
            got = {t for x in asked for t in x}
            assert n == len(asked) == 15 and len(got) == sum(map(len, asked)) == 1600 + 2134 and {str(i) for i in range(0, 8000, 5)} <= got
            clock[0] += .5
            assert len(f.top) == min(8000, 1600 + 2134 * k)                         # after three rounds every market was asked
        old = min(f.seen.values())
        await f.round()
        assert min(f.seen.values()) > old                                           # the ones that waited longest are next
        f.want({f"m{i}": (str(i), f"n{i}") for i in range(2000)})
        asked.clear()
        assert await f.round() == 8 and sum(map(len, asked)) == 2000                # few markets: all of them every round

        slept = []

        async def nap(s):
            slept.append(round(s, 3))
            f.stop = True
        async def many():
            return 32
        f.round = many
        monkeypatch.setattr(bf.asyncio, "sleep", nap)
        await f.run()
        assert slept[-1] == .8                                                      # 32 requests: not faster than 40 a second
    run(go())


def test_the_answer_of_the_price_list(monkeypatch):
    class S:
        def post(self, url, json, timeout, headers):
            S.sent = (url, json)
            return type("R", (), {"raise_for_status": lambda s: None, "json": lambda s: {"1": {"BUY": "0.36", "SELL": "0.38"}, "2": {"SELL": "0.17"}}})()
    monkeypatch.setattr(bf._LOCAL, "s", S(), raising=False)
    assert bf.post_prices(["1", "2", "3"]) == {"1": (.36, .38), "2": (0.0, .17), "3": (0.0, 1.0)}                                  # BUY = the best bid, SELL = the best ask
    assert S.sent[0].endswith("/prices") and len(S.sent[1]) == 6 and S.sent[1][0] == {"token_id": "1", "side": "BUY"}


# ------------------------------------------------------------------------------------------------ the bot
class Feed:
    def __init__(self, bot):
        self.bot, self.top, self.silent, self.late, self.stats, self.stop = bot, {}, 0.0, 0.0, collections.Counter(), False

    def want(self, ids):
        self.ids = ids

    def age(self):
        return self.silent

    def lag(self):
        return self.late

    async def run(self):
        while not self.stop:
            await asyncio.sleep(.01)

    def set(self, cid, b, a):
        self.top[cid] = (b, a)
        self.bot.on_best(cid, b, a)


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


def make(tmp_path, live=False, n=3, client=None, clock=None, **kw):
    """A bot with n markets at 0.50 / 0.52, ranked, its books known for a while."""
    cfg = tb.load_config(LIVE if live else PAPER, live_flag=live)
    plain = {"cheap": [], "gap": .20, "hi": .90, "max_bids": 5500, "no_x": 1.0} if live else {}
    for k, v in {"ramp_from": 1000, "shares": 5, "rungs": [], "max_event": 4, "hold_h": 72.0, "together": 0, "yields_to": "", **plain, **kw}.items():      # the arithmetic of most tests is that of one bid of 5 shares; the ladder and the cheap bids have their own ones
        setattr(cfg.traps, k, v)
    cfg.live.ttl_s = 3600
    cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j")
    ck, j = clock or Clock(), J()
    if live:
        br = tb.TrapBroker(cfg.live, max_bids=cfg.traps.max_bids, need_usd=cfg.traps.max_positions_usd, journal=j, client=client or Client(), geoblock_get=OK_GEO, env=ENV, clock=ck)
        br.stream_ok, br.hb_ok_at, br.balance_usd, br.wallet = True, float("inf"), 300.0, WALLET.lower()
        br.taker = Taker(br.client)
    else:
        br = tb.PaperTraps(cfg.live, journal=j, delay_s=0, clock=ck)
    b = tb.Traps(cfg, j, broker=br, clock=ck, get=None)
    b.feed = Feed(b)
    b.M = {f"0xc{i}": T.market_of(gamma_market(i), {"slug": f"e{i}", "volume": 50000}, ["politics"]) for i in range(1, n + 1)}
    b.tok = {t: (c, s) for c, m in b.M.items() for s, t in enumerate(m["tok"])}
    for c in b.M:
        b.feed.set(c, .50, .52)
    b.rank()
    ck.t += 5
    return b, ck, j


async def steps(b, n=3):
    for _ in range(n):
        b.step()
        while b._bg:
            await asyncio.sleep(0)


def bids(b):
    return {(o.key, o.side): round(o.price, 2) for k, o in b.broker.orders.items() if k not in b.broker.sells}


def test_bids_rest_twenty_cents_under_both_sides_and_follow(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=1)
        await steps(b)
        assert bids(b) == {("m1", "U"): .30, ("m1", "D"): .28}                 # the best NO bid is 1 - 0.52
        b.feed.set("0xc1", .49, .52)                                           # one cent: stays (18 - 23 cents is the band)
        await steps(b)
        assert bids(b)[("m1", "U")] == .30 and b.broker.stats["cancels"] == 0
        b.feed.set("0xc1", .47, .52)                                           # too close: pulled at once, placed again when the book stands still
        await steps(b)
        assert ("m1", "U") not in bids(b)
        ck.t += 3.1
        await steps(b)
        assert bids(b) == {("m1", "U"): .27, ("m1", "D"): .28}
        b.feed.set("0xc1", .56, .60)                                           # up: raised only after two calm minutes, to 20 c under the LOWEST best bid of that time
        await steps(b)
        ck.t += 60
        b.feed.set("0xc1", .54, .60)
        b.dirty |= set(b.sides)
        await steps(b)
        assert bids(b)[("m1", "U")] == .27
        b.feed.set("0xc1", .58, .60)
        ck.t += 61
        b.dirty |= set(b.sides)
        await steps(b)
        ck.t += 4
        await steps(b)
        assert bids(b)[("m1", "U")] == .38 or bids(b)[("m1", "U")] == .34      # pulled for 0.34, placed under the best bid of the moment
        assert bids(b)[("m1", "D")] == .20                                     # the other side went down with 1 - 0.60 at once
        b.feed.set("0xc1", .95, .97)                                           # out of 10 - 90 cents: nothing rests
        await steps(b)
        assert not bids(b)
    run(go())


def test_a_purchase_is_offered_at_the_old_best_and_the_other_bids_go(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=2)
        await steps(b)
        assert len(bids(b)) == 4
        b.on_trade("0xc1", 0, "SELL", .30, 50, 0)                              # at our price: maybe not ours, not counted
        assert not b.pos
        b.on_trade("0xc1", 0, "SELL", .29, 3, 0)                               # through it: 3 of our 5
        await steps(b)
        p = b.pos["0xc1|0"]
        assert p["n"] == 3 and p["target"] == .50 and bids(b) == {("m1", "U"): .30, ("m2", "U"): .30, ("m2", "D"): .28}
        b.on_trade("0xc1", 1, "BUY", .72, 40, 0)                               # buying NO at 0.72 = selling YES at 0.28
        await steps(b)
        assert b.pos["0xc1|0"]["n"] == 5 and bids(b) == {("m2", "U"): .30, ("m2", "D"): .28} and b.bets == 1
        await b.tend(p)
        ask = [o for k, o in b.broker.orders.items() if k in b.broker.sells]
        assert len(ask) == 1 and ask[0].price == .51 and ask[0].size == 5      # the book is back at 0.50 / 0.52: one cent above its best bid
        b.feed.set("0xc1", .35, .52)
        ck.t += 61
        await b.tend(p)
        await b.tend(p)
        ask = [o for k, o in b.broker.orders.items() if k in b.broker.sells]
        assert [o.price for o in ask] == [.50]                                 # the best bid is lower now: the price of the rule
        b.on_trade("0xc1", 0, "BUY", .50, 99, 0)
        assert b.pos
        b.on_trade("0xc1", 0, "BUY", .51, 99, 0)
        s = j.of("settle")[0]
        assert not b.pos and s["pnl"] == pytest.approx(5 * .2) and b.realized == pytest.approx(1.0) and s["how"] == "ask"
        assert json.load(open(b.cfg.state_file))["realized_by_day"] == {"2026-12-25": pytest.approx(1.0)}
        b.rank()
        ck.t += 5
        await steps(b)
        assert len(bids(b)) == 4                                               # sold: the market is open for the next one
    run(go())


def test_a_small_part_is_sold_into_the_bids_and_late_ones_too(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=1)
        await steps(b)
        b.on_trade("0xc1", 0, "SELL", .20, 2, 0)
        p = b.pos["0xc1|0"]
        await b.tend(p)
        assert b.pos == {} and j.of("settle")[0]["pnl"] == pytest.approx(2 * (.50 - .30 - .04 * .25))         # best bid 0.50 = the target: sold, the fee paid
        b.rank()
        ck.t += 130
        await steps(b)
        b.on_trade("0xc1", 0, "SELL", .10, 99, 0)
        b.feed.set("0xc1", .15, .30)
        p = b.pos["0xc1|0"]
        await b.tend(p)
        ck.t += 72 * 3600 + 1
        await b.tend(p)                                                        # the ask is pulled first
        await b.tend(p)
        s = j.of("settle")[1]
        assert not b.pos and s["how"] == "time" and s["pnl"] == pytest.approx(5 * (.15 - .30) - .04 * .15 * .85 * 5) and b.lost == 1
    run(go())


def test_the_result_of_the_market_closes_a_position(tmp_path):
    b, _, _ = make(tmp_path)
    assert b.resolved({"closed": True, "outcomePrices": '["1", "0"]', "umaResolutionStatus": "resolved"}) == [1, 0]
    assert b.resolved({"closed": True, "outcomePrices": '["0.5", "0.5"]', "umaResolutionStatus": "resolved"}) == [.5, .5]
    assert b.resolved({"closed": False, "outcomePrices": '["1", "0"]'}) is None and b.resolved({"closed": True, "outcomePrices": '["0.5", "0.5"]'}) is None


def test_no_more_bids_when_the_money_is_in_positions(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=60, max_event=4)
        await steps(b, 30)
        assert len(b.broker.orders) == 120
        for i in range(1, 40):                                                 # one sweep after another, faster than anything
            if not bids(b).get((f"m{i}", "U")):
                break
            oid = next(k for k, o in b.broker.orders.items() if o.key == f"m{i}" and o.side == "U")
            b.broker.client.open.pop(oid)
            b.broker.handle_trade(trade(f"t{i}", "MATCHED", (oid, 5, .30, WALLET, f"y{i}")))
            await steps(b, 1)
        assert 37 <= b.open_cost() <= 40.01 and not bids(b) and b.why == "positions_full" and j.of("trap_gate")[-1]["why"] == "positions_full"
        assert not b.broker.client.open
    run(go())


def test_the_test_stops_for_good_at_its_loss(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=60)
        await steps(b, 30)
        n = 0
        while not b.stopped:
            n += 1
            key = f"m{n}"
            oid = next(k for k, o in b.broker.orders.items() if o.key == key and o.side == "U")
            b.broker.handle_trade(trade(f"t{n}", "MATCHED", (oid, 5, .30, WALLET, f"y{n}")))
            b.sold(b.pos[f"0xc{n}|0"], 5, .0, 0.0, "result")
            await steps(b, 2)
        assert n == 10 and b.realized == pytest.approx(-15) and len(j.of("kill")) == 1 and not bids(b)
        b2, _, _ = make(tmp_path, live=True, n=3, clock=ck)
        assert b2.stopped and b2.realized == pytest.approx(-15)
        await steps(b2)
        assert not bids(b2)
        b3 = tb.Traps(b2.cfg, J(), broker=b2.broker, clock=ck)
        b3.c.test_since = "2027-01-10"                                         # a human wrote a new date: a new test
        b3.load_state()
        assert b3.by_day and not make(tmp_path / "x", live=True)[0].stopped
    run(go())


def test_purchases_that_are_worth_nothing_count_for_the_stop_before_their_market_closes(tmp_path):
    """26 Dec 2026: "Средние" (stop -$15) had booked -$4.97, held four dead purchases of $19.84 in games that were not over yet, and went on buying."""
    async def go():
        b, ck, j = make(tmp_path, live=True, n=60)
        await steps(b, 30)
        for n in range(1, 13):                                                 # twelve purchases of $1.50; the sides of ten of them are worth nothing soon
            oid = next(k for k, o in b.broker.orders.items() if o.key == f"m{n}" and o.side == "U")
            b.broker.handle_trade(trade(f"t{n}", "MATCHED", (oid, 5, .30, WALLET, f"y{n}")))
            if n < 10:
                b.feed.set(f"0xc{n}", .01, .03)
        b.feed.set("0xc10", .02, .04)                                          # two cents is nothing too
        await steps(b, 3)
        assert len(b.pos) == 12 and b.realized == 0 and not b.stopped and b.why == "" and bids(b)
        ck.t += tb.SUNK_S - 20
        await steps(b, 3)
        assert b.why == "" and bids(b)                                         # not two minutes yet
        ck.t += 30
        await steps(b, 4)
        assert b.sunk(ck.t) == pytest.approx(15) and b.why == "test_stopped" and not bids(b) and not b.stopped
        assert len(j.of("kill")) == 1 and "закрыто +0.00$, ещё 15.00$" in j.of("kill")[0]["reason"]
        assert len(b.pos) == 12                                                # they are still for sale
        b2, _, j2 = make(tmp_path, live=True, n=60, clock=ck)                  # a new start of the bot: the prices are not known yet, then the same answer
        b2.feed.top.clear()
        assert b2.sunk(ck.t) == 0
        for n in range(1, 13):
            b2.feed.set(f"0xc{n}", *(.01, .03) if n < 11 else (.55, .57))
        assert b2.gate(ck.t) == "test_stopped" and len(j2.of("kill")) == 1
        b.feed.set("0xc1", .40, .42)                                           # one of them comes back to life: that money is not lost
        ck.t += 2
        await steps(b, 3)
        assert b.sunk(ck.t) == pytest.approx(13.5) and b.why == "" and bids(b) and "low_t" not in b.pos["0xc1|0"]
        b.feed.set("0xc1", .01, .42)
        await steps(b, 3)
        assert b.why == "" and b.sunk(ck.t) == pytest.approx(13.5)             # two minutes again
        for n in range(1, 11):                                                 # the markets close: booked, and the test is over for good
            b.sold(b.pos[f"0xc{n}|0"], 5, .0, 0.0, "result")
        assert b.stopped and b.realized == pytest.approx(-15) and b.sunk(ck.t) == 0 and len(j.of("kill")) == 2
    run(go())


@pytest.mark.parametrize("what", ["kill_file", "feed_silent"])
def test_bids_are_pulled_when_something_is_wrong(tmp_path, what):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=5)
        await steps(b, 4)
        assert len(b.broker.client.open) == 10
        if what == "kill_file":
            open(b.cfg.kill_file, "w").close()
        else:
            b.feed.silent = 61
        ck.t += 1
        await steps(b, 3)
        assert not b.broker.client.open and b.why == what
        if what == "kill_file":
            os.remove(b.cfg.kill_file)
        b.feed.silent = 0
        ck.t += 5
        await steps(b, 4)
        assert len(b.broker.client.open) == 10
    run(go())


def test_state_survives_a_restart(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=2)
        await steps(b)
        b.on_trade("0xc1", 0, "SELL", .10, 99, 0)
        c, _, _ = make(tmp_path, n=2, clock=ck)
        p = c.pos["0xc1|0"]
        assert p["n"] == 5 and p["ask"] is None and p["other"] == "n1" and set(c.left) >= {"y1", "n1", "y2", "n2"}
        await steps(c)
        assert bids(c) == {("m2", "U"): .30, ("m2", "D"): .28}                 # still one position a market
        json.dump({"broken": 1}, open(b.cfg.state_file, "w"))
        with pytest.raises(KeyError):
            make(tmp_path, n=2, clock=ck)                                      # a damaged file is for a human
    run(go())


@pytest.mark.parametrize("lad", [False, True])
def test_the_whole_run_starts_works_and_leaves_nothing(tmp_path, monkeypatch, lad):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=3)
        want = 7
        if lad:                                                                # the live settings as they are: a ladder in every market side
            b, ck, j = ladder(tmp_path, live=True, n=3)
            b.sides.clear()
            want = 1 + 3 * 7
        cl = b.broker.client
        cl.open["old"] = {"asset_id": "y1", "price": "0.20", "size": "5.00", "side": "BUY"}
        cl.open["other bot"] = {"asset_id": "btc", "price": "0.95", "size": "5.00", "side": "BUY"}
        b.left = ["y1"]
        b._get = None
        monkeypatch.setattr(T, "fetch_universe", lambda get, now, d, v, e, pause, extra: list(b2.values()))
        monkeypatch.setattr(T, "fetch_orders", lambda get, cids, now, since=None: {})
        b2, b.M = dict(b.M), {}

        async def start():
            b.broker.hb_ok_at = float("inf")
            return True
        b.broker.start = start
        import time as _t
        ck_real = _t.time()
        b.clock = b.broker.clock = lambda: NOW + (_t.time() - ck_real) * 100   # a hundred times faster
        task = asyncio.create_task(b.run())
        for _ in range(200):
            await asyncio.sleep(.02)
            if len(cl.open) == want and j.of("trap_rank"):
                break
        assert len(cl.open) == want and "old" not in cl.open                   # six bids (or three ladders on both sides) and the order of the other bot
        assert j.of("trap_rank") and not [e for t in ("feed_error", "trap_error", "mm_live_error") for e in j.of(t)]
        b._stop = True
        await asyncio.wait_for(task, 20)
        assert set(cl.open) == {"other bot"} and j.of("stopped") and not any("cancel_all" in str(c) or c == "hb" for c in cl.calls)
    run(go())


# ------------------------------------------------------------------------------------------------ real orders
class Client(FakeClient):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.shares, self.gone, self.allow = {}, set(), {"a": 1, "b": 1, "c": 1}

    async def get_balance_allowance(self, asset_type, token_id=None):
        if asset_type == "COLLATERAL":
            return await super().get_balance_allowance(asset_type)
        return types.SimpleNamespace(balance=self.shares.get(token_id, 0) * 1e6, allowances=self.allow)

    async def create_limit_order(self, **kw):
        return kw

    async def post_order(self, signed):
        return await FakeClient.place_limit_order(self, **signed)

    async def place_limit_order(self, **kw):
        raise AssertionError("the library's own approval path must stay out of reach")

    async def cancel_market_orders(self, **kw):
        assert kw.get("asset_id"), "only ever the orders of one token"
        return await super().cancel_market_orders(**kw)

    def list_open_orders(self, **kw):
        return Pager([types.SimpleNamespace(id=k, asset_id=v["asset_id"], price=v.get("price"), side=v.get("side"), size_matched=self.matched.get(k, 0)) for k, v in self.open.items() if k not in self.gone])


class Taker:
    pending_id = None

    def __init__(self, client):
        self.c, self.sales = client, []

    async def balance_of(self, token):
        return self.c.shares.get(token, 0.0), True

    async def place_fak_sell(self, token, key, side, floor, shares):
        self.sales.append((token, floor, shares))
        return {"price": floor, "size": shares}


def test_live_orders_are_small_post_only_and_expire(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=2)
        await steps(b)
        cl = b.broker.client
        assert len(cl.open) == 4
        for o in cl.open.values():
            assert o["side"] == "BUY" and o["post_only"] and o["size"] == "5.00" and o["price"] in ("0.30", "0.28") and o["expiration"] == int(ck.t + 3600)
        ck.t += 2200                                                           # past 60 % of its life: placed anew
        b.dirty |= set(b.sides)
        await steps(b, 4)
        assert len(cl.open) == 4 and all(o["expiration"] == int(ck.t + 3600) for o in cl.open.values())
        assert b.broker.open_usd() == pytest.approx(5 * 2 * (.30 + .28))
    run(go())


def test_the_exchange_takes_no_more_orders(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=20)
        cl = b.broker.client
        real = cl.post_order

        async def post(signed):
            if len(cl.open) >= 7:
                return types.SimpleNamespace(ok=False, code="rejected", message="open order limit reached")
            return await real(signed)
        cl.post_order = post
        await steps(b, 12)
        n = len(j.of("trap_refused"))
        assert len(cl.open) == 3 and 1 <= n <= 7 and [(c["resting"], c["n"]) for c in j.of("trap_cap")] == [(7, 3)]         # half of a few, all but 50 of many
        assert {b.tok[o["asset_id"]] for o in cl.open.values()} == set(b.order[:3])
        ck.t += 3600
        await steps(b, 12)
        assert len(j.of("trap_refused")) == n and b.broker.limit() == 3        # no hammering: the next try in six hours
        b.broker.cap_until = 0.0                                               # six hours later: the next ranking tries all of them again
        b.rank()
        await steps(b, 12)
        assert len(j.of("trap_cap")) == 2 and b.broker.limit() == 3
    run(go())


def test_bids_go_down_when_the_exchange_counts_all_markets_together(tmp_path):
    """Then our bids would stand on the money "Ступени" need: they shrink until the reserve is free again, and stay there."""
    async def go():
        b, ck, j = make(tmp_path, live=True, n=60)
        cl = b.broker.client
        real, spent = cl.post_order, lambda: sum(float(o["price"]) * float(o["size"]) for o in cl.open.values())
        b.broker.balance_usd = 170.0

        async def post(signed):
            if spent() + float(signed["price"]) * 5 > 100:
                return types.SimpleNamespace(ok=False, code="rejected", message="not enough balance / allowance: the balance is not enough -> balance: 170000000, required amount: 171000000")
            return await real(signed)
        cl.post_order = post
        await steps(b, 60)
        assert 40 <= spent() <= 50 and j.of("trap_cap")[0]["n"] == len(cl.open)          # 170 on the wallet, 120 of it for the others
        best = {b.tok[o["asset_id"]] for o in cl.open.values()}
        assert best == set(b.order[:len(best)])                                # the best bids stay
        n = len(j.of("trap_refused"))
        ck.t += 3600
        await steps(b, 10)
        assert len(j.of("trap_refused")) == n and spent() <= 50
    run(go())


def test_the_sale_is_an_ask_of_ours_and_its_fill_is_not_a_purchase(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=1)
        await steps(b)
        cl = b.broker.client
        oid = next(k for k, o in b.broker.orders.items() if o.side == "U")
        cl.open.pop(oid)
        b.broker.handle_trade(trade("t1", "MATCHED", (oid, 5, .30, WALLET, "y1")))
        await steps(b)
        assert not cl.open                                                     # the other side was pulled
        p = b.pos["0xc1|0"]
        b.feed.set("0xc1", .28, .52)

        class No(Exception):
            status = 400
        cl.place_error = No("not enough balance / allowance")                  # not in the wallet yet
        await b.tend(p)
        assert not j.of("probe")                                               # the rest of the sweep may still be on its way: told after a second
        ck.t += 1
        await b.tend(p)
        assert "сработала ловушка" in j.of("probe")[0]["text"] and "по 0.30 (1.50$), продаём по 0.50" in j.of("probe")[0]["text"]
        assert not p["ask"] and b.broker.cap is None and p["next"] > ck.t
        cl.place_error = None
        ck.t += 5
        b.broker.pause.clear()
        await b.tend(p)
        a = cl.open[p["ask"]]
        assert a["side"] == "SELL" and a["post_only"] and a["price"] == "0.50" and a["size"] == "5.00" and b.broker.open_usd() == 0
        b.broker.handle_trade(trade("t2", "MATCHED", (p["ask"], 2, .50, WALLET, "y1")))
        b.broker.handle_trade(trade("t2", "CONFIRMED", (p["ask"], 2, .50, WALLET, "y1")))
        assert p["n"] == 3 and b.bets == 1
        b.broker.handle_trade(trade("t3", "MATCHED", (p["ask"], 3, .50, WALLET, "y1")))
        assert not b.pos and b.realized == pytest.approx(1.0) and j.of("settle")[0]["pnl"] == pytest.approx(1.0)
    run(go())


def test_the_exchange_list_is_believed_only_on_the_second_look(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=2)
        await steps(b)
        br, cl = b.broker, b.broker.client
        ck.t += 20
        oid = next(k for k, o in br.orders.items() if o.key == "m1" and o.side == "U")
        cl.gone.add(oid)                                                       # filled, and the stream said nothing
        cl.matched[oid], cl.status[oid] = 5, "MATCHED"
        assert await br.reconcile() == 0 and oid in br.orders
        assert await br.reconcile() == 5 and b.pos["0xc1|0"]["n"] == 5 and oid not in br.orders
        o2 = next(k for k, o in br.orders.items() if o.key == "m2" and o.side == "U")
        cl.gone.add(o2)                                                        # gone, the exchange knows nothing about it, but the shares are in the wallet
        cl.shares["y2"] = 5.0

        async def lost(order_id):
            raise RuntimeError("not found")
        cl.get_order = lost
        for _ in range(2):
            await br.reconcile()
        for _ in range(3):
            for x in list(br._retry):
                br._retry.discard(x)
                await br.account(x)
        assert b.pos["0xc2|0"]["n"] == 5 and b.bets == 2
        o3 = next(k for k, o in br.orders.items() if o.key == "m2" and o.side == "D")
        cl.gone.add(o3)                                                        # gone and nothing bought: the bid is simply placed again
        for _ in range(2):
            await br.reconcile()
        for _ in range(3):
            for x in list(br._retry):
                br._retry.discard(x)
                await br.account(x)
        assert o3 not in br.orders and "0xc2|1" not in b.pos
    run(go())


def test_unknown_orders_on_our_tokens_are_cancelled_others_never(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=1)
        await steps(b)
        cl = b.broker.client
        cl.open["ghost"] = {"asset_id": "y1"}
        cl.open["lock"] = {"asset_id": "btc"}
        await b.broker.reconcile()
        assert "ghost" in cl.open                                              # the answer to it may still be on its way
        await b.broker.reconcile()
        assert "ghost" not in cl.open and "lock" in cl.open and len(cl.open) == 3
        assert await b.broker.quiesce() == 0 and set(cl.open) == {"lock"}
    run(go())


def test_live_config_is_a_small_test_and_paper_is_paper(tmp_path):
    c = tb.load_config(LIVE, live_flag=True)
    assert (c.traps.shares, c.traps.max_positions_usd, c.traps.test_stop, c.traps.test_limit, c.traps.max_bids, c.traps.max_event, c.traps.min_event) == (5, 40, 15, 40, 3000, 8, 20000)
    p = tb.load_config(PAPER)
    assert p.mode == "paper" and p.state_file != c.state_file and p.journal_dir != c.journal_dir
    assert c.traps.cheap == [[.15, 15.0], [.05, 15.0]] and c.traps.no_x == .5 and not c.traps.rungs and (c.traps.gap, c.traps.lo, c.traps.hi, c.traps.end_days) == (.25, .10, .95, 7)         # reports/187
    same = "lo min_volume".split()
    assert p.traps.shares == 5 and all(getattr(p.traps, k) == getattr(c.traps, k) for k in same)       # the paper bot goes on with the first rule: one bid of 5 shares 20 cents under the price
    with pytest.raises(ValueError):
        tb.load_config(LIVE)
    with pytest.raises(ValueError):
        tb.load_config(PAPER, live_flag=True)
    text = open(LIVE).read()
    for a, bad in (("\nshares = 5\n", "\nshares = 15\n"), ("max_shares = 500", "max_shares = 1500"), ("max_bids = 3000", "max_bids = 5501"), ("min_event = 20000.0", "min_event = 2000.0"), ("max_positions_usd = 40.0", "max_positions_usd = 41.0"), ("test_stop = 15.0", "test_stop = 16.0"),
                   ("depth = 0.20", "depth = 0.05"), ("reserve_usd = 120.0", "reserve_usd = 50.0"), ("ttl_s = 7200", "ttl_s = 90000"), ("hold_h = 24.0", "typo = 1\nhold_h = 24.0"),
                   ("cheap = [[0.15, 15.0], [0.05, 15.0]]", "cheap = [[0.15, 20.0], [0.05, 20.0]]"), ("max_event = 8", "max_event = 9"), ("max_positions_usd = 40.0", "max_positions_usd = nan"), ("min_event = 20000.0", "min_event = 20000.0\nextra = true")):
        f = tmp_path / "bad.toml"
        assert a in text
        f.write_text(text.replace(a, bad, 1))
        with pytest.raises(ValueError):
            tb.load_config(str(f), live_flag=True)


def test_live_start_needs_the_money_and_sends_no_heartbeat(tmp_path):
    async def go():
        for usd, ok in ((150, False), (161, True)):
            cl = Client(usd)
            cfg = tb.load_config(LIVE, live_flag=True)
            br = tb.TrapBroker(cfg.live, max_bids=300, need_usd=40, journal=J(), client=cl, geoblock_get=OK_GEO, env=ENV)
            br._user_stream = br._upkeep_loop = lambda: asyncio.sleep(0)
            if ok:
                assert await br.start() and br.health()[1] == "user_stream_down"
                assert "hb" not in cl.calls
            else:
                with pytest.raises(tb.LiveGateError):
                    await br.start()
    run(go())


def test_after_a_start_the_bids_grow_slowly(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=60, ramp_from=10, ramp_per_min=4.0)
        await steps(b, 20)
        assert len(b.broker.client.open) == 10                                 # 5 s after the start
        ck.t += 600
        await steps(b, 30)
        assert len(b.broker.client.open) == 50 and set(list(b.order)[:50]) == {(b.tok[o["asset_id"]]) for o in b.broker.client.open.values()}      # the best ones first
    run(go())


def test_a_small_event_is_watched_on_paper_but_does_not_count(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=3)
        b.M["0xc1"]["evol"] = 5000.0
        b.M["0xc2"]["fam"] = "finance"
        b.rank()
        assert len(b.order) == 6 and ("0xc1", 0) not in b.place and sorted(b.place.values()) == [0, 1, 2, 3]
        assert b.expect == pytest.approx(sum(b.score[k] for k in b.place))
        await steps(b)
        for c in ("0xc1", "0xc2", "0xc3"):
            b.on_trade(c, 0, "SELL", .10, 99, 0)
        assert [(f["fam"], f["rank"] is None) for f in j.of("fill")] == [("small", True), ("finance", False), ("quiet", False)]
        b.sold(b.pos["0xc1|0"], 5, .50, 0.0, "ask")
        assert j.of("settle")[0]["fam"] == "small" and j.of("settle")[0]["rank"] is None
    run(go())


def test_real_orders_go_one_at_a_time(tmp_path):
    """The exchange counts the orders a second of the whole wallet: after a mass removal the bids come back without taking the places of "Ступени"."""
    async def go():
        b, ck, j = make(tmp_path, live=True, n=30)
        cl, now, most = b.broker.client, [0], [0]
        real = cl.post_order

        async def post(signed):
            now[0] += 1
            most[0] = max(most[0], now[0])
            await asyncio.sleep(0)
            now[0] -= 1
            return await real(signed)
        cl.post_order = post
        await steps(b, 20)
        assert len(cl.open) == 60 and most[0] == 1
    run(go())


def test_units_are_known_everywhere():
    svc = lambda u: open(os.path.join(ROOT, "deploy", u + ".service")).read()  # noqa: E731
    u, p = "pmbot-traps-live", "pmbot-traps"
    assert "scripts/run_traps.py --config config/traps_live.toml --live" in svc(u) and "KillSignal=SIGINT" in svc(u) and "EnvironmentFile" in svc(u)
    assert "--live" not in svc(p) and "EnvironmentFile" not in svc(p) and "--config config/traps.toml" in svc(p)       # the paper twin has no keys at all
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    once, auto = (re.search(rf'(?m)^{k}="([^"]*)"', inst).group(1).split() for k in ("START_ONCE", "AUTOSTART"))
    for x in (u, p, "pmbot-traps-games", "pmbot-traps-games-live"):
        assert f"ConditionPathExists=!__REPO__/data/state/off-{x}\n" in svc(x) and x in ops.BOT_UNITS
        assert x in [y.split("@")[0] for y in once] and x in auto
        for f in ("install_units.sh", "autoupdate.sh"):
            assert f" {x} " in open(os.path.join(ROOT, "deploy", f)).read()
    assert ops.unit_is_live(u) and not ops.unit_is_live(p)
    assert ops.bot_paths(u) == ("data/journal-traps-live", "data/state/traps_live/risk.json", "live")
    assert ops.bot_paths(p) == ("data/journal-traps", "data/state/traps/risk.json", "paper")
    assert ops.bot_paths("pmbot-traps-games") == ("data/journal-traps-games", "data/state/traps_games/risk.json", "paper") and "--live" not in svc("pmbot-traps-games")
    assert ops.unit_is_live("pmbot-traps-games-live") and "--live" in svc("pmbot-traps-games-live") and "по 2 дешёвые заявки на 10$, до 9000 заявок · купленного не больше 40$ (один обвал может добавить до 20$)" in notify.limits("pmbot-traps-games-live")
    lim = notify.limits(u)
    assert "по 2 дешёвые заявки на 15$ (на «Нет» 7.5$)" in lim and "до 3000 заявок" in lim and "не больше 40$ (один обвал может добавить до 30$)" in lim and "−15$" in lim
    assert notify.limits(p) is not None


def test_a_result_is_told_in_plain_words(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=1)
        await steps(b)
        oid = next(k for k, o in b.broker.orders.items() if o.side == "D")
        b.broker.handle_trade(trade("t1", "MATCHED", (oid, 5, .28, WALLET, "n1")))
        ck.t += 7200
        await b.tend(b.pos["0xc1|1"])
        b.sold(b.pos["0xc1|1"], 5, .48, 0.0, "ask")
        s = {**j.of("settle")[0], "mode": "live"}
        m = notify.event_message("settle", s, unit="pmbot-traps-live", mode="live")
        assert "✅" in m and "Ловушки" in m and "«No» 5 шт: куплено за 1.40$, получено 2.40$ (через 2.0 ч)" in m and "Market 1?" in m and "1.00" in m
        assert notify.event_message("probe", {"text": j.of("probe")[0]["text"]}, unit="pmbot-traps-live", mode="live")
    run(go())


def test_nothing_is_bought_that_cannot_be_sold(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=2)
        cl = b.broker.client
        assert await b.broker.can_sell("y1") is True
        cl.allow = {"a": 1, "b": 0, "c": 1}
        assert await b.broker.can_sell("y1") is False and j.of("trap_allowance")[-1] == {"mode": "live", "contracts": 3, "ready": 2}
        await steps(b)
        b.sellable = False
        await steps(b)
        assert not cl.open and b.why == "cannot_sell"
    run(go())


# ------------------------------------------------------------------------------------------------ games
GAMES = os.path.join(ROOT, "config", "traps_games.toml")


def game(slug="nba-a-b", tags=("sports", "nba", "games"), start="2026-12-25T18:00:00Z", ms=None, **kw):
    return {"slug": slug, "tags": [{"slug": t} for t in tags], "startTime": start, "volume": 9000, "gameId": 77, "markets": ms or [], **kw}


def gm(i, start="2026-12-25 18:00:00+00", **kw):
    return gamma_market(i, **{"gameStartTime": start, "sportsMarketType": "moneyline", "endDate": None, **kw})


def test_games_are_the_open_markets_before_the_start():
    pages = [{"events": [game(ms=[gm(1), gm(2, closed=True), gm(3, start="2026-12-25 12:05:00+00")]), game("nba-a-b-more", ms=[gm(4, volumeNum=0)]),
                         game("ufc-x-y", ("sports", "ufc", "games"), ms=[gm(5)]), game("cs2-c-d", ("games", "esports"), ms=[gm(6)], gameId=None, live=True)], "next_cursor": "x"},
             {"events": [game("epl-e-f", ("games", "soccer"), ms=[gm(7, start="2026-12-28 18:00:00+00"), gm(8, start=None)], gameId=78), game("x", ("games",), start=None, ms=[gm(9, start=None)])],
              "next_cursor": None}]
    asked = []

    def get(url, q):
        asked.append(q)
        return pages[len(asked) - 1]
    U = T.fetch_games(get, NOW, pause=0)                                                              # NOW = 25 Dec 12:00 UTC
    assert [(m["slug"], m["fam"], m["ev"]) for m in U] == [("m1", "nba", "77"), ("m4", "nba", "77"), ("m8", "soccer", "78")]
    assert asked[0]["tag_slug"] == "games" and asked[0]["start_time_min"] == "2026-12-25T12:00:00Z" and asked[0]["start_time_max"] == "2026-12-27T12:00:00Z"
    assert U[0]["start"] == T.parse_ts("2026-12-25T18:00:00Z") and U[0]["end"] == U[0]["start"] - 600 and U[0]["typ"] == "moneyline"


def test_bids_close_to_the_game_come_first():
    m = {"fam": "nba", "typ": "moneyline", "vol": 1000.0}
    assert T.expected_game(m, .5, .5) == pytest.approx(0.01398, abs=2e-5)                             # pins the weights of the study
    assert T.expected_game(m, .5, .5) > T.expected_game(m, 2, .5) > T.expected_game(m, 5, .5) > T.expected_game(m, 40, .5) > 0
    assert T.expected_game({**m, "fam": "esports"}, 5, .5) > 2 * T.expected_game(m, 5, .5) and T.expected_game({**m, "vol": 0.0}, 5, .5) < T.expected_game(m, 5, .5)
    assert [T.sport_of(s, t) for s, t in (("nba-a", ()), ("cs2-a", ("esports",)), ("utr-a", ("games", "tennis")), ("kbl-a", ("basketball",)), ("x", ()))] \
        == ["nba", "esports", "tennis", "basketball", "other"]


def make_games(tmp_path, n=2, start_in=7200.0, broker=None, **kw):
    cfg = tb.load_config(GAMES)
    for k, v in kw.items():
        setattr(cfg.traps, k, v)
    cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j")
    ck, j = Clock(), J()
    br = broker or tb.PaperTraps(cfg.live, journal=j, delay_s=0, clock=ck)
    if broker:
        br.clock = ck
    b = tb.Traps(cfg, j, broker=br, clock=ck, get=None)
    b.feed = Feed(b)
    for i in range(1, n + 1):
        m = T.market_of(gm(i, endDate="2026-12-25T18:00:00Z"), {"slug": f"e{i}", "volume": 900}, [])
        b.M[f"0xc{i}"] = {**m, "start": NOW + start_in, "end": NOW + start_in - 600, "typ": "moneyline", "fam": "nba", "ev": "g1"}
    b.tok = {t: (c, s) for c, m in b.M.items() for s, t in enumerate(m["tok"])}
    for c in b.M:
        b.feed.set(c, .50, .52)
    b.rank()
    ck.t += 5
    return b, ck, j


def test_the_bids_are_gone_before_the_game(tmp_path):
    async def go():
        b, ck, j = make_games(tmp_path)
        await steps(b)
        assert len(bids(b)) == 4 and b.place[("0xc1", 0)] < 4 and all(o.exp == pytest.approx(NOW + 6600) for o in b.broker.orders.values())      # they expire at the cut by themselves
        ck.t = NOW + 6000                                                                             # older than 0.6 of the life of an order, but it lasts to the end: no renewal
        b.dirty |= set(b.sides)
        await steps(b)
        assert len(bids(b)) == 4 and b.broker.stats["cancels"] == 0
        b.M["0xc2"]["end"] = NOW + 5900                                                               # the start was moved: earlier than now
        b.dirty |= set(b.sides)
        await steps(b)
        assert {k for k, _ in bids(b)} == {"m1"}
        b.M["0xc2"]["end"] = NOW + 6100                                                               # a bid that would live for less than 150 s is not placed
        b.dirty |= set(b.sides)
        await steps(b)
        assert {k for k, _ in bids(b)} == {"m1"}
        ck.t = NOW + 6601
        b.dirty |= set(b.sides)
        await steps(b)
        assert not bids(b)
        b.rank()
        assert not b.order
    run(go())


def test_a_purchase_is_sold_before_the_game_and_never_repeated(tmp_path):
    async def go():
        b, ck, j = make_games(tmp_path)
        await steps(b)
        b.on_trade("0xc1", 0, "SELL", .29, 50, 0)
        await steps(b)
        p = b.pos["0xc1|0"]
        assert p["n"] == 5 and p["target"] == .50 and p["fam"] == "nba" and {k for k, _ in bids(b)} == {"m2"}
        await b.tend(p)
        assert [(o.price, o.size) for k, o in b.broker.orders.items() if k in b.broker.sells] == [(.51, 5)]      # the best bid is still 0.50: a cent above it
        b.feed.set("0xc1", .40, .44)
        ck.t = p["end"] + 1                                                                           # nobody took our ask: out at the best bid, minus the fee
        await b.tend(p)
        ck.t += 1
        await b.tend(p)
        assert not b.pos and b.realized == pytest.approx(5 * (.40 - .30) - .04 * .4 * .6 * 5) and j.of("settle")[-1]["how"] == "time"
        ck.t = NOW + 100
        b.rank()
        ck.t += 5
        await steps(b)
        assert {k for k, _ in bids(b)} == {"m2"} and "0xc1" in b.done                                 # one purchase a market
        c = tb.Traps(b.cfg, j, broker=b.broker, clock=ck, get=None)
        assert c.done == b.done                                                                       # also after a restart
    run(go())


def test_enough_of_one_game(tmp_path):
    async def go():
        b, ck, j = make_games(tmp_path, n=4, max_event_positions=2)
        await steps(b)
        assert len(bids(b)) == 8
        b.on_trade("0xc1", 0, "SELL", .29, 50, 0)
        await steps(b)
        assert {k for k, _ in bids(b)} == {"m2", "m3", "m4"}
        b.on_trade("0xc2", 0, "SELL", .29, 50, 0)
        b.dirty |= set(b.sides)
        await steps(b)
        assert not bids(b)
    run(go())


def test_the_list_of_games_moves_the_sale_with_the_start(tmp_path):
    async def go():
        b, ck, j = make_games(tmp_path)
        await steps(b)
        b.on_trade("0xc1", 0, "SELL", .29, 50, 0)
        page = {"events": [game(start="2026-12-25T20:00:00Z", ms=[gm(1, start="2026-12-25 20:00:00+00"), gm(2, start="2026-12-25 20:00:00+00")])], "next_cursor": None}
        b._get = lambda url, q: page
        t = asyncio.create_task(b.universe_loop())
        for _ in range(200):
            await asyncio.sleep(.005)
            if j.of("trap_rank"):
                break
        b._stop = True
        await t
        assert b.pos["0xc1|0"]["end"] == T.parse_ts("2026-12-25T20:00:00Z") - 600 and b.M["0xc2"]["start"] == T.parse_ts("2026-12-25T20:00:00Z")
        assert not j.of("feed_error") and not j.of("trap_error")
    run(go())


def test_no_bid_in_a_market_about_one_player(tmp_path):
    """reports/181: before a game the points of a player fall when he is out, and stay there."""
    async def go():
        b, ck, j = make_games(tmp_path, n=3, skip_types=["points", "assists"])
        b.M["0xc2"]["typ"] = "points"
        b.rank()
        await steps(b)
        assert {k for k, _ in bids(b)} == {"m1", "m3"} and {k[0] for k in b.order} == {"0xc1", "0xc3"}
        b.M["0xc3"]["typ"] = "assists"                             # a bid that rests there already goes with the next list
        b.rank()
        await steps(b)
        assert {k for k, _ in bids(b)} == {"m1"}
    run(go())
    live = tb.load_config(os.path.join(ROOT, "config", "traps_games_live.toml"), live_flag=True).traps
    assert {"points", "rebounds", "assists"} < set(live.skip_types) and not set(live.skip_types) & {"moneyline", "totals", "spreads"} and not tb.load_config(GAMES).traps.skip_types      # the paper twin keeps them all
    text = open(PAPER).read()
    assert text.count("[traps]\n") == 1
    (tmp_path / "x.toml").write_text(text.replace("[traps]\n", '[traps]\nskip_types = ["points"]\n'))
    with pytest.raises(ValueError):
        tb.load_config(str(tmp_path / "x.toml"))


def test_the_live_games_keep_their_limits(tmp_path):
    f = os.path.join(ROOT, "config", "traps_games_live.toml")
    c = tb.load_config(f, live_flag=True)
    assert (c.traps.what, c.traps.shares, c.traps.max_bids, c.traps.max_positions_usd, c.traps.test_stop, c.traps.max_event_positions, c.live.reserve_usd) == ("games", 5, 9000, 40, 15, 2, 120)
    assert c.state_file != tb.load_config(LIVE, live_flag=True).state_file and c.journal_dir == "data/journal-traps-games-live"
    br = tb.TrapBroker(c.live, client=Client(), geoblock_get=OK_GEO, env=ENV)
    assert br.expiry(NOW, NOW + 1000) == NOW + 1060 and br.expiry(NOW, tb.FAR_END) == NOW + 7200     # the exchange takes an order off a minute before its time
    for a, b in (("max_bids = 9000", "max_bids = 9001"), ("\nshares = 5 ", "\nshares = 15 "), ("max_positions_usd = 40.0", "max_positions_usd = 80.0"), ("test_stop = 15.0", "test_stop = 30.0"),
                 ("max_event = 40", "max_event = 41"), ("max_event_positions = 2", "max_event_positions = 3"), ("reserve_usd = 120.0", "reserve_usd = 50.0"), ("cut_s = 600.0", "cut_s = 60.0")):
        text = open(f).read()
        assert text.count(a) == 1, a
        (tmp_path / "x.toml").write_text(text.replace(a, b))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag=True)


def test_a_real_games_bid_ends_with_its_market(tmp_path):
    """The real broker: the expiration of every order is the cut, and the pull at the cut goes by order id."""
    async def go():
        cfg, ck, j = tb.load_config(os.path.join(ROOT, "config", "traps_games_live.toml"), live_flag=True), Clock(), J()
        br = tb.TrapBroker(cfg.live, max_bids=cfg.traps.max_bids, need_usd=40.0, journal=j, client=Client(), geoblock_get=OK_GEO, env=ENV, clock=ck)
        br.stream_ok, br.hb_ok_at, br.balance_usd, br.wallet, br.taker = True, float("inf"), 300.0, WALLET.lower(), Taker(br.client)
        b, ck, j = make_games(tmp_path, start_in=4000.0, broker=br)
        await steps(b)
        cl = br.client
        assert len(cl.open) == 4 and {o["expiration"] for o in cl.open.values()} == {int(NOW + 4000 - 600 + 60)}
        ck.t = NOW + 3401
        b.dirty |= set(b.sides)
        await steps(b)
        assert not cl.open and not br.orders
    run(go())


def test_every_side_without_a_bid_is_remembered(tmp_path):
    """Books, ranks, pauses and purchases at random: a chosen side whose bid is missing is always in `todo`, and in the end every bid rests again."""
    import random

    async def go():
        for seed in range(4):
            rnd = random.Random(seed)
            b, ck, j = make(tmp_path / str(seed), n=40, max_bids=60)
            for i in range(300):
                ck.t += rnd.choice((.1, .5, 2, 7, 40))
                for _ in range(rnd.randrange(6)):
                    c, m = f"0xc{rnd.randrange(1, 41)}", rnd.uniform(.05, .95)
                    b.feed.set(c, round(m, 2), round(min(1.0, m + .02), 2))
                if rnd.random() < .1:
                    b.on_trade(f"0xc{rnd.randrange(1, 41)}", rnd.randrange(2), "SELL", .02, rnd.choice((2, 50)), 0)
                if rnd.random() < .05:
                    b.rank()
                if rnd.random() < .03:
                    b.feed.silent = 0.0 if b.feed.silent else 99.0
                if rnd.random() < .05:
                    for oid in rnd.sample(list(b.broker.orders), min(5, len(b.broker.orders))):
                        b.broker._drop(oid)                    # the exchange took them away
                if rnd.random() < .5:
                    b.dirty |= set(b.sides)                    # the scan of every five seconds
                b.step()
                for _ in range(rnd.randrange(4)):
                    await asyncio.sleep(0)
                for k in b._chosen:
                    x = b.sides.get(k)
                    assert x is None or x.busy or x.oid or k in b.todo, (seed, i, k)
            b.feed.silent = 0.0
            for m in b.M:
                b.feed.set(m, .50, .52)
            b.rank()
            ck.t += 130
            for _ in range(80):
                ck.t += 1.5
                b.dirty |= set(b.sides)
                await steps(b, 1)
            held = {p["cid"] for p in b.pos.values()}
            assert {k for k in b.order if k[0] not in held} == {k for k, x in b.sides.items() if x.oid and k[0] not in held}
    run(go())


def test_a_sale_the_exchange_holds_back_is_counted_once(tmp_path):
    """Sports markets answer a market order with "delayed": no refusal, the fill comes over the account stream; without a word the wallet decides."""
    async def go():
        for told, left in ((True, 0.0), (False, 0.0), (False, 5.0)):
            b, ck, j = make(tmp_path / f"{told}{left}", live=True, n=1)
            await steps(b)
            br = b.broker
            oid = next(k for k, o in br.orders.items() if o.side == "U")
            br.handle_trade(trade("t1", "MATCHED", (oid, 5, .30, WALLET, "y1")))
            p = b.pos["0xc1|0"]
            sent = []

            async def held_back(token, key, side, floor, shares):
                sent.append(shares)
                br.taker.pending_id = "fak1"
                return None
            br.taker.place_fak_sell = held_back

            async def nap(s):
                if told and len(sent) == 1 and "fak1" in br.takes and not br.takes["fak1"]:
                    mk = lambda q, px, tok: types.SimpleNamespace(order_id="other", matched_amount=str(q), price=str(px), maker_address="0xdead", asset_id=tok)  # noqa: E731
                    for st in ("MATCHED", "CONFIRMED"):                        # the same trade is told twice
                        br.handle_trade(types.SimpleNamespace(id="T9", status=st, matched_at=None, taker_order_id="fak1", asset_id="y1", maker_orders=[mk(3, .47, "y1"), mk(2, .54, "n1")]))
            br._sleep = nap
            br.client.shares["y1"] = left
            ck.t += b.c.hold_h * 3600 + 1
            await b.tend(p)
            if p["ask"] is None and not sent:
                ck.t += 1
                await b.tend(p)
            assert sent == [5]
            if told:                                                           # 3 at 0.47, 2 against a buyer of NO at 0.54
                assert not b.pos and b.realized == pytest.approx(3 * .47 + 2 * .46 - 1.5 - .04 * .466 * .534 * 5, abs=1e-3)
            elif left == 0:                                                    # the shares are gone: sold at least at our floor
                assert not b.pos and b.realized == pytest.approx(.48 * 5 - 1.5 - .04 * .48 * .52 * 5, abs=1e-3)
            else:                                                              # they are still here: nothing was sold, another try later
                assert b.pos["0xc1|0"]["n"] == 5 and p["no"] == 1 and p["next"] > ck.t
            assert not br.takes
    run(go())


class Bucket(Client):
    """The exchange with its limit of cancels: 120 at once, 80 a second. Time passes only in the broker's own sleeps."""
    tokens, refused, low = 120.0, 0, 120.0

    async def cancel_orders(self, order_ids):
        if len(order_ids) > self.tokens:
            self.refused += 1
            e = RuntimeError("HTTP 429: too many requests")
            e.status, e.retry_after = 429, 1.0
            raise e
        self.tokens -= len(order_ids)
        self.low = min(self.low, self.tokens)
        return await super().cancel_orders(order_ids)

    async def nap(self, s):
        self.tokens = min(120.0, self.tokens + 80 * s)


def test_a_stop_and_a_start_take_every_order_off_the_exchange(tmp_path):
    """1 000 bids are more cancels than the exchange takes at once: both the stop and the look for leftovers go at its pace."""
    async def go():
        b, ck, j = make(tmp_path, live=True, n=300, client=Bucket(), max_bids=600)
        br, cl = b.broker, b.broker.client
        br._sleep = cl.nap
        await steps(b, 110)
        assert len(cl.open) == 600
        cl.open["lock"] = {"asset_id": "BTC"}                                  # an order of another bot of this wallet
        left = dict(cl.open)
        real, asyncio.sleep = asyncio.sleep, lambda s, *a: real(0)
        cl.tokens, cl.low, br._stopping = 120.0, 120.0, True
        try:
            assert await br.quiesce() == 0
        finally:
            asyncio.sleep = real
        assert set(cl.open) == {"lock"} and cl.refused == 0 and cl.low >= 70                       # the bots that go on can still pull three times twenty bids at once
        cl.open, cl.tokens, br._stopping = left, 10.0, False                                        # the run before died: its orders still rest, and the bucket is nearly empty
        assert await br.clear_leftovers(list(b.tok)) == 600
        assert set(cl.open) == {"lock"} and 0 < cl.refused <= 3
    run(go())


def test_after_a_mass_removal_the_bids_come_back_at_once(tmp_path):
    """The program "Заявки заранее" is down for more than ten seconds, its heartbeat ends and the exchange takes ALL orders of the key off. Not a thousand questions first, the bids first."""
    async def go():
        b, ck, j = make(tmp_path, live=True, n=30)
        br, cl = b.broker, b.broker.client

        async def nap(s):
            pass
        br._sleep = nap
        await steps(b, 20)
        assert len(cl.open) == 60
        ck.t += 20
        old = dict(cl.open)
        filled = next(k for k, v in old.items() if v["asset_id"] == "y7")
        cl.open.clear()
        cl.status.update({k: "CANCELED" for k in old})
        cl.matched[filled], cl.shares["y7"] = 5, 5.0                           # and one of them had been filled a moment before, without a word on the stream
        assert await br.reconcile() == 0
        assert j.of("trap_mass_gone") == [{"mode": "live", "n": 60, "left": 0}] and not br.orders and len(br.late) == 60 and not br._retry
        b.dirty |= set(b.sides)
        b.step()
        ck.t += 3
        await steps(b, 20)
        assert len(cl.open) == 60
        n = len(cl.calls)
        for _ in range(70):                                                    # what late_loop does with them: one look into the wallet a token
            await br.look_late()
        assert not b.pos and set(br.unsure) == {"y7"}                          # shares nobody told of are believed at the second look only
        ck.t += 6
        await br.look_late()
        assert set(b.pos) == {"0xc7|0"} and b.pos["0xc7|0"]["n"] == 5 and not br.late and not br.unsure and len(cl.calls) == n
        b.dirty |= set(b.sides)
        await steps(b)
        assert len(cl.open) == 58 and not {"y7", "n7"} & {v["asset_id"] for v in cl.open.values()}
    run(go())


def test_a_market_that_refuses_is_asked_less_and_less(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=1, hi=.49)                      # only the NO side (0.48) is in the range
        cl, t0, tries = b.broker.client, ck.t, []

        async def no(signed):
            tries.append(ck.t)
            e = RuntimeError("HTTP 400: the market is not accepting orders")
            e.status = 400
            raise e
        ok, cl.post_order = cl.post_order, no
        mono = [0.0]
        b.broker.mono = lambda: mono[0]
        for _ in range(2200):
            ck.t += 1
            mono[0] += 1
            await steps(b, 1)
        gaps = [round(y - x) for x, y in zip(tries, tries[1:])]
        assert len(tries) <= 9 and gaps[-1] >= 600 and gaps == sorted(gaps), gaps
        cl.post_order = ok
        for _ in range(700):
            ck.t += 1
            mono[0] += 1
            await steps(b, 1)
        assert len(cl.open) == 1 and b.sides[("0xc1", 1)].no == 0
    run(go())


def test_a_list_with_a_page_missing_is_not_a_mass_removal(tmp_path):
    """The exchange lists its orders page by page. Half of them missing from the list while they rest: nothing is placed twice."""
    async def go():
        b, ck, j = make(tmp_path, live=True, n=60)
        br, cl = b.broker, b.broker.client

        async def nap(s):
            pass
        br._sleep = nap
        await steps(b, 30)
        assert len(cl.open) == 120
        ck.t += 20
        cl.gone = set(list(cl.open)[60:])                                      # they rest, the list does not show them
        for _ in range(3):
            assert await br.reconcile() == 0
        assert len(br.orders) == 120 and j.of("trap_short_list") and not j.of("trap_mass_gone") and not br._retry
        real = cl.get_order

        async def down(order_id):
            raise TimeoutError("no answer")
        cl.get_order = down
        with pytest.raises(TimeoutError):                                      # the upkeep loop writes it down and looks again later
            await br.reconcile()
        assert len(br.orders) == 120

        async def forgotten(order_id):
            e = RuntimeError("HTTP 404: order not found")
            e.status = 404
            raise e
        cl.get_order = forgotten
        for k in cl.gone:
            cl.open.pop(k)
        await br.reconcile()
        assert len(br.orders) == 60 and j.of("trap_mass_gone")
        cl.get_order = real
    run(go())


def test_ten_shares_bought_in_parts_are_offered_and_counted_whole(tmp_path):
    """The live lot of 10: one sweep fills 6, the rest of the bid 4 more a moment later. The ask for 6 is replaced by one for 10; the money limit stays $40."""
    async def go():
        b, ck, j = make(tmp_path, live=True, n=60, shares=10)
        await steps(b, 30)
        br, cl = b.broker, b.broker.client
        assert len(cl.open) == 120 and {o["size"] for o in cl.open.values()} == {"10.00"}
        oid = next(k for k, o in br.orders.items() if o.key == "m1" and o.side == "U")
        b.feed.set("0xc1", .30, .52)                                           # the sweep took every bid above ours
        cl.shares["y1"] = 6
        br.handle_trade(trade("t1", "MATCHED", (oid, 6, .30, WALLET, "y1")))
        p = b.pos["0xc1|0"]
        assert p["n"] == 6 and p["target"] == .50
        await b.tend(p)
        assert [(o["side"], o["size"], o["price"]) for o in cl.open.values() if o["asset_id"] == "y1" and o["side"] == "SELL"] == [("SELL", "6.00", "0.50")]
        cl.shares["y1"] = 10
        br.handle_trade(trade("t2", "MATCHED", (oid, 4, .30, WALLET, "y1")))
        assert p["n"] == 10 and p["paid"] == pytest.approx(3.0) and b.bets == 1
        for _ in range(4):
            ck.t += 61
            await b.tend(p)
        asks = [(o["side"], o["size"], o["price"]) for o in cl.open.values() if o["asset_id"] == "y1" and o["side"] == "SELL"]
        assert asks == [("SELL", "10.00", "0.50")] and br.stats["cancels"] >= 1
        ask, n = p["ask"], br.stats["cancels"]
        for _ in range(3):                                                     # and then it stays
            ck.t += 61
            await b.tend(p)
        assert p["ask"] == ask and br.stats["cancels"] == n
        br.handle_trade(trade("t3", "MATCHED", (ask, 10, .50, WALLET, "y1")))
        assert not b.pos and b.realized == pytest.approx(2.0) and j.of("settle")[-1]["shares"] == 10
        for i in range(2, 40):                                                 # one sweep after another: at $40 every bid goes
            if not bids(b).get((f"m{i}", "U")):
                break
            oid = next(k for k, o in br.orders.items() if o.key == f"m{i}" and o.side == "U")
            cl.open.pop(oid)
            br.handle_trade(trade(f"u{i}", "MATCHED", (oid, 10, .30, WALLET, f"y{i}")))
            await steps(b, 1)
        assert 34 <= b.open_cost() <= 40.01 and not bids(b) and b.why == "positions_full"
    run(go())


def test_the_orders_have_a_file_of_their_own(tmp_path):
    """Thousands of bids a day: they go to orders-*.csv, the journal keeps what the reports read, and files older than three days are deleted."""
    from pmbot.bot.journal import Journal

    async def go():
        run, old = tmp_path / "j" / "20261225-150000", tmp_path / "j" / "20261220-150000"
        old.mkdir(parents=True)
        (old / "orders-2026122015.csv").write_text("P\n")
        (old / "events.jsonl").write_text("{}\n")
        cfg, ck, j = tb.load_config(LIVE, live_flag=True), Clock(), Journal(str(run))
        cfg.state_file, cfg.kill_file = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP")
        br = tb.TrapBroker(cfg.live, max_bids=1000, need_usd=40.0, journal=j, client=Client(), geoblock_get=OK_GEO, env=ENV, clock=ck)
        br.stream_ok, br.hb_ok_at, br.balance_usd, br.wallet, br.taker = True, float("inf"), 300.0, WALLET.lower(), Taker(br.client)
        assert cfg.traps.orders_file and tb.load_config(PAPER).traps.orders_file is False
        b = tb.Traps(cfg, j, broker=br, clock=ck, get=None)
        a = await br.place_bid("y1", "m1", "U", .30, 10)
        c = await br.place_bid("y2", "m2", "D", .25, 10)
        assert a and c and b.broker.oplog
        assert await br.cancel([a]) == set()
        br.client.refuse_cancel.add(c)
        br.client.matched[c] = 0
        ck.t += 3600
        assert await br.cancel([c]) == {c}
        f = sorted(run.glob("orders-*.csv"))
        h = [time.strftime("%Y%m%d%H", time.gmtime(ck.t - k)) for k in (3600, 0)]
        assert [x.name for x in f] == [f"orders-{x}.csv" for x in h]
        assert [x.split(",")[0::2][:2] for x in f[0].read_text().splitlines()] == [["P", a], ["P", c], ["C", a]] and f[0].read_text().splitlines()[0].endswith(",m1,U,0.3,10," + str(int(ck.t) + 3600))
        text = (run / "events.jsonl").read_text()
        assert "order_placed" not in text and text.count("order_cancelled") == 1 and "matched orders" in text
        assert not (old / "orders-2026122015.csv").exists() and (old / "events.jsonl").exists()
        br.oplog.close()
        j.close()
    asyncio.run(go())


def test_the_library_is_not_asked_again_what_we_know():
    """The real library with a fake line: the first bid on a market costs one question, the next ones none, also an hour later; a bid on the other token of it none either."""
    import inspect
    from decimal import Decimal

    from polymarket._internal.actions.orders import cache as pc
    asked, ck = [], [0.0]
    cid = "0x" + "ab" * 32

    class Clob:
        async def get_json(self, path, params=None):
            asked.append(path.split("/")[1])
            raise AssertionError(path)

    async def info(ctx, condition_id):
        asked.append("market")
        return types.SimpleNamespace(asset_ids=("y1", "n1"), condition_id=condition_id, tick_size=Decimal("0.01"), neg_risk=False)

    async def go():
        meta = pc.AsyncOrderMetadataCache(clock=lambda: ck[0])
        real, pc.fetch_market_info = pc.fetch_market_info, info
        try:
            cl = Client()
            cl._ctx = types.SimpleNamespace(order_metadata=meta, clob=Clob())
            cfg = tb.load_config(LIVE, live_flag=True)
            br = tb.TrapBroker(cfg.live, max_bids=300, need_usd=40, journal=J(), client=cl, geoblock_get=OK_GEO, env=ENV)
            assert await br.start() and br.meta is meta
            for tok in ("y1", "n1"):
                br.note_market(tok, cid)
            for t in (0, 700, 3600, 5 * 3600):
                ck[0] = t
                for tok in ("y1", "n1"):
                    assert (await meta.resolve_market(cl._ctx, token_id=tok)).tick_size == Decimal("0.01")
            assert asked == ["market"]
            ck[0] = 7 * 3600
            await meta.resolve_market(cl._ctx, token_id="y1")
            assert asked == ["market"] * 2
            br._stopping = True
            for x in br._tasks:
                x.cancel()
        finally:
            pc.fetch_market_info = real
    assert "order_metadata" in inspect.getsource(__import__("polymarket._internal.actions.orders.limit", fromlist=["x"]))
    run(go())


def test_watched_families_are_outside_the_exam(tmp_path):
    """Crypto and season markets on paper: they get bids and purchases under their own name, no place in the list of the exam and no share in what it expects."""
    async def go():
        b, ck, j = make(tmp_path, n=3)
        assert tb.load_config(PAPER).traps.extra and not tb.load_config(LIVE, live_flag=True).traps.extra
        b.M["0xc2"]["fam"], b.M["0xc3"]["fam"] = "crypto", "season"
        b.rank()
        assert len(b.order) == 6 and {k for k in b.place} == {("0xc1", 0), ("0xc1", 1)} and b.expect == pytest.approx(b.score[("0xc1", 0)] + b.score[("0xc1", 1)])
        await steps(b)
        b.broker.on_trade("y2", .10, 50, "SELL") if hasattr(b.broker, "on_trade") else None
        oid = next(k for k, o in b.broker.orders.items() if o.key == "m2" and o.side == "U")
        b.on_fill({"order_id": oid, "token": "y2", "key": "m2", "side": "U", "price": .30, "size": 5.0}) if "0xc2|0" not in b.pos else None
        assert b.pos["0xc2|0"]["fam"] == "crypto" and b.pos["0xc2|0"]["rank"] is None and j.of("fill")[-1]["fam"] == "crypto"
    run(go())


# ------------------------------------------------------------------------------------------------ the ladder
RUNGS = [[.20, 2.5], [.30, 5.0], [.40, 10.0], [.50, 10.0], [.60, 10.0]]


def ladder(tmp_path, live=False, n=1, at=(.62, .64), rungs=RUNGS, **kw):
    b, ck, j = make(tmp_path, live=live, n=n, rungs=rungs, **kw)
    b.cfg.live.max_shares, b.cfg.live.max_resting_usd = 500, 1e6
    b.rungs = [tuple(r) for r in rungs]
    b.broker.MAX_PER_TOKEN = len(rungs)
    b.sides.clear()
    for c in b.M:
        b.feed.set(c, *at)
    b.rank()
    ck.t += 5
    return b, ck, j


def rung_bids(b, side="U"):
    return sorted(((round(o.price, 2), o.size) for k, o in b.broker.orders.items() if k not in b.broker.sells and o.side == side), reverse=True)


def test_a_ladder_is_deeper_and_bigger_bids(tmp_path):
    async def go():
        b, ck, j = ladder(tmp_path)
        await steps(b, 6)
        assert rung_bids(b) == [(.42, 5), (.32, 15), (.22, 45), (.12, 83), (.02, 500)]         # 2.5, 5, 10, 10 dollars; at two cents the cap of 500 shares
        assert rung_bids(b, "D") == [(.16, 15), (.06, 83)]                                    # the best NO bid is 0.36: no room for the deeper ones
        assert b.order == [("0xc1", 0), ("0xc1", 0, 1), ("0xc1", 0, 2), ("0xc1", 0, 3), ("0xc1", 0, 4), ("0xc1", 1), ("0xc1", 1, 1)] and b.expect == pytest.approx(sum(b.score.values()))
        b.feed.set("0xc1", .59, .64)                                                          # three cents down: the first two bids stand too close (17 and 27 cents), the deeper ones may stay
        await steps(b)
        assert rung_bids(b) == [(.32, 15), (.22, 45), (.12, 83), (.02, 500)]
        ck.t += 3.1
        await steps(b, 4)
        assert rung_bids(b)[:2] == [(.39, 6), (.32, 15)]
        b.feed.set("0xc1", .58, .64)
        await steps(b)
        ck.t += 3.1
        await steps(b, 4)
        assert rung_bids(b) == [(.39, 6), (.28, 17), (.22, 45), (.12, 83), (.02, 500)]         # 19 cents is close enough for the first, 26 too close for the second
    run(go())


def test_a_sweep_through_the_ladder_is_one_position(tmp_path):
    async def go():
        b, ck, j = ladder(tmp_path, live=True, n=2)
        await steps(b, 12)
        cl, by = b.broker.client, {round(o.price, 2): k for k, o in b.broker.orders.items() if o.key == "m1" and o.side == "U"}
        assert len(by) == 5
        b.broker.handle_trade(trade("t1", "MATCHED", (by[.22], 45, .22, WALLET, "y1"), (by[.42], 5, .42, WALLET, "y1"), (by[.32], 15, .32, WALLET, "y1")))
        p = b.pos["0xc1|0"]
        assert b.bets == 1 and p["n"] == 65 and p["paid"] == pytest.approx(5 * .42 + 15 * .32 + 45 * .22) and p["target"] == .62 and p["deep"] == .40
        assert [(f["depth"], f["first"]) for f in j.of("fill")] == [(.40, True), (.20, False), (.30, False)]
        for k in (by[.42], by[.32], by[.22]):
            cl.open.pop(k)
        await steps(b, 4)
        assert not [o for o in b.broker.orders.values() if o.key == "m1"] and len(rung_bids(b)) == 5                    # the rest of the market is pulled, the other market stays
        ck.t += 2
        await b.tend(p)
        assert len(j.of("probe")) == 1 and "65 шт" in j.of("probe")[0]["text"] and "16.80$" in j.of("probe")[0]["text"]
        a = cl.open[p["ask"]]
        assert a["side"] == "SELL" and a["size"] == "65.00" and a["price"] == "0.63"                                    # a cent over the best bid, which is back at 0.62
        b.broker.handle_trade(trade("t2", "MATCHED", (p["ask"], 65, .63, WALLET, "y1")))
        s = j.of("settle")[0]
        assert s["pnl"] == pytest.approx(65 * .63 - 16.8) and s["deep"] == .40 and not b.pos
    run(go())


def test_a_fill_before_the_answer_finds_its_rung(tmp_path):
    async def go():
        b, ck, j = ladder(tmp_path, live=True)
        cl = b.broker.client
        real = cl.post_order

        async def post(signed):                                 # the stream is faster than the answer to the order
            r = await real(signed)
            if signed["price"] == "0.12" and not b.pos:
                b.broker.handle_trade(trade("t1", "MATCHED", (r.order_id, 83, .12, WALLET, "y1")))
                cl.open.pop(r.order_id)
            return r
        cl.post_order = post
        await steps(b, 12)
        p = b.pos["0xc1|0"]
        assert p["deep"] == .50 and p["target"] == .62 and p["n"] == 83
    run(go())


def test_the_ladder_keeps_to_its_places_and_its_money(tmp_path):
    async def go():
        b, ck, j = ladder(tmp_path, live=True, n=30, max_bids=40, max_sides=9, max_event=8)
        assert len(b.order) == 40 and len({k[:2] for k in b.order}) == 8                      # the best nine sides would be 45 bids: 40 places
        b.c.max_bids = 20
        b.rank()
        assert len(b.order) == 20
        b.c.max_sides, b.c.max_bids, b.broker.MAX_ORDERS = 1000, 1000, 1000
        b.rank()
        await steps(b, 60)
        assert len(b.broker.orders) == 30 * 7
        n = 0
        while b.why != "positions_full":
            n += 1
            by = {round(o.price, 2): k for k, o in b.broker.orders.items() if o.key == f"m{n}" and o.side == "U"}
            b.broker.handle_trade(trade(f"t{n}", "MATCHED", *[(by[q], s, q, WALLET, f"y{n}") for q, s in ((.42, 5), (.32, 15), (.22, 45))]))
            for q in (.42, .32, .22):
                b.broker.client.open.pop(by[q])
            await steps(b, 3)
        assert n == 3 and b.open_cost() == pytest.approx(3 * 16.8, abs=.01) and not bids(b)             # the limit of $40 is passed by at most one ladder
    run(go())


def test_the_limits_of_a_real_ladder(tmp_path):
    g = tb.load_config(os.path.join(ROOT, "config", "traps_games_live.toml"), live_flag=True)                       # reports/179: before games two cheap bids instead of the ladder
    assert not g.traps.rungs and g.traps.cheap == [[.15, 10.0], [.05, 10.0]] and g.traps.gap == .25 and g.live.max_shares == 500
    assert (g.traps.max_positions_usd, g.traps.test_stop, g.traps.test_limit, g.live.reserve_usd) == (40, 15, 40, 120)
    for name, usd in (("traps_live.toml", 30.0),):
        f = os.path.join(ROOT, "config", name)
        c = tb.load_config(f, live_flag=True)
        text = "\n".join(x for x in open(f).read().splitlines() if not x.startswith(("cheap = ", "gap = ")))
        line = next(x for x in text.splitlines() if x.startswith("rungs = "))
        assert sum(u for _, u in c.traps.cheap) == usd and not c.traps.rungs and c.traps.depth == .20 and c.traps.shares == 5 and c.live.max_shares == 500      # reports/187
        assert (c.traps.max_positions_usd, c.traps.test_stop, c.traps.test_limit, c.live.reserve_usd) == (40, 15, 40, 120)
        (tmp_path / "x.toml").write_text(text.replace(line, f"rungs = {RUNGS}"))                                  # the ladder of 25 December is still a rule the loader knows
        assert sum(u for _, u in tb.load_config(str(tmp_path / "x.toml"), live_flag=True).traps.rungs) == 37.5
        for bad in ("rungs = [[0.20, 2.5], [0.30, 5.0], [0.40, 50.0]]", "rungs = [[0.20, 2.5], [0.40, 5.0], [0.30, 5.0]]", "rungs = [[0.25, 2.5], [0.30, 5.0]]", "rungs = [[0.20, 2.5], [0.80, 5.0]]", "rungs = [[0.20, 0.5]]"):
            (tmp_path / "x.toml").write_text(text.replace(line, bad))
            with pytest.raises(ValueError):
                tb.load_config(str(tmp_path / "x.toml"), live_flag=True)


CHEAP = dict(cheap=[[.15, 10.0], [.05, 10.0]], gap=.25)


def cheap(tmp_path, live=False, n=1, at=(.62, .64), **kw):
    b, ck, j = make(tmp_path, live=live, n=n, **{**CHEAP, **kw})
    b.cfg.live.max_shares, b.cfg.live.max_resting_usd = 500, 1e6
    b.broker.MAX_PER_TOKEN = len(b.rungs)
    b.sides.clear()
    for c in b.M:
        b.feed.set(c, *at)
    b.rank()
    ck.t += 60
    return b, ck, j


def test_cheap_bids_stand_at_their_own_price(tmp_path):
    """reports/179: two bids at 15 and 5 cents that never move; each rests only while the best bid of its side is 25 cents above it."""
    async def go():
        b, ck, j = cheap(tmp_path)
        assert b.hang == 0 and b.order == [("0xc1", 0), ("0xc1", 0, 1), ("0xc1", 1, 1)]      # the best NO bid is 0.36: no place at 0.15
        await steps(b, 4)
        assert rung_bids(b) == [(.15, 66), (.05, 200)] and rung_bids(b, "D") == [(.05, 200)]
        for q in (.50, .45, .70, .41, .39):                                                   # the price walks: they stay
            b.feed.set("0xc1", q, q + .02)
            await steps(b)
            ck.t += 200
            b.dirty |= set(b.sides)
            await steps(b)
        assert rung_bids(b) == [(.15, 66), (.05, 200)] and b.broker.stats["cancels"] == 0
        b.feed.set("0xc1", .37, .39)                                                          # 22 cents above the first one: too near
        await steps(b)
        assert rung_bids(b) == [(.05, 200)]
        ck.t += 60
        b.rank()
        await steps(b, 4)
        assert rung_bids(b) == [(.05, 200)] and rung_bids(b, "D") == [(.15, 66), (.05, 200)]  # NO stands at 0.61 now
        b.feed.set("0xc1", .92, .94)
        await steps(b)
        ck.t += 60
        b.feed.set("0xc1", .93, .95)                                                          # out of 10 - 90 cents
        await steps(b)
        assert not bids(b)
    run(go())


def test_half_of_the_dollars_on_no(tmp_path):
    """reports/187: one piece of news ends a "No" at once: its bids are smaller, those on "Yes" are not."""
    async def go():
        b, ck, j = cheap(tmp_path, no_x=.5)
        await steps(b, 4)
        assert rung_bids(b) == [(.15, 66), (.05, 200)] and rung_bids(b, "D") == [(.05, 100)]
        assert (b.lot(("0xc1", 0), .15), b.lot(("0xc1", 1), .15), b.lot(("0xc1", 1, 1), .05)) == (66, 33, 100)
    run(go())


def test_what_a_cheap_bid_bought_is_offered_at_the_old_price(tmp_path):
    async def go():
        b, ck, j = cheap(tmp_path, live=True, n=2)
        await steps(b, 12)
        cl, by = b.broker.client, {round(o.price, 2): k for k, o in b.broker.orders.items() if o.key == "m1" and o.side == "U"}
        assert sorted(by) == [.05, .15]
        b.feed.set("0xc1", .03, .64)                                                          # the book is empty, the news of the purchase comes a moment later
        ck.t += .4
        b.broker.handle_trade(trade("t1", "MATCHED", (by[.05], 80, .05, WALLET, "y1"), (by[.15], 66, .15, WALLET, "y1")))
        p = b.pos["0xc1|0"]
        assert p["n"] == 146 and p["paid"] == pytest.approx(80 * .05 + 66 * .15) and p["target"] == .62 and p["deep"] == pytest.approx(.57)
        for k in by.values():
            cl.open.pop(k, None)
        b.feed.set("0xc1", .60, .64)
        await steps(b, 4)
        assert not [o for o in b.broker.orders.values() if o.key == "m1"] and len(rung_bids(b)) == 2                    # one purchase a market
        ck.t += 2
        await b.tend(p)
        assert cl.open[p["ask"]]["price"] == "0.62" and cl.open[p["ask"]]["size"] == "146.00"
    run(go())


def test_the_old_price_is_known_when_the_news_is_late(tmp_path):
    """The stream was away and the purchase is found a minute later: the ask must not stand at the price after the sweep."""
    async def go():
        b, ck, j = cheap(tmp_path, live=True)
        await steps(b, 12)
        by = {round(o.price, 2): k for k, o in b.broker.orders.items() if o.side == "U"}
        b.step = lambda: 0                                                                    # busy with something else
        b.feed.set("0xc1", .04, .64)
        ck.t += 60
        b.feed.set("0xc1", .06, .64)
        ck.t += 60
        assert b.before("0xc1", 0) == .06
        b.broker.handle_trade(trade("t1", "MATCHED", (by[.05], 200, .05, WALLET, "y1")))
        assert b.pos["0xc1|0"]["target"] == .62
    run(go())


def test_cheap_bids_beside_a_ladder(tmp_path):
    async def go():
        b, ck, j = cheap(tmp_path, rungs=[[.20, 2.5], [.30, 5.0]], live=True)
        assert b.hang == 2 and len(b.order) == 4 + 3
        await steps(b, 12)
        assert rung_bids(b) == [(.42, 5), (.32, 15), (.15, 66), (.05, 200)] and rung_bids(b, "D") == [(.16, 15), (.06, 83), (.05, 200)]
        by = {round(o.price, 2): k for k, o in b.broker.orders.items() if o.side == "U"}
        b.broker.handle_trade(trade("t1", "MATCHED", (by[.42], 5, .42, WALLET, "y1"), (by[.32], 15, .32, WALLET, "y1"), (by[.15], 66, .15, WALLET, "y1")))
        p = b.pos["0xc1|0"]
        assert p["target"] == .62 and [round(f["depth"], 2) for f in j.of("fill")] == [.20, .30, .47]
    run(go())


def test_the_broker_knows_how_many_bids_a_side_may_have(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(tb, "PaperTraps", lambda cfg, **kw: seen.append(kw["per_token"]) or types.SimpleNamespace())
    cfg = tb.load_config(PAPER)
    for r, c in (([], []), ([[.20, 2.5], [.30, 5.0]], []), ([], CHEAP["cheap"]), ([[.20, 2.5], [.30, 5.0]], CHEAP["cheap"])):
        cfg.traps.rungs, cfg.traps.cheap, cfg.journal_dir, cfg.state_file = r, c, str(tmp_path / "j"), str(tmp_path / "risk.json")
        tb.Traps(cfg, J(), get=None)
    assert seen == [1, 2, 2, 4]


def test_the_limits_of_cheap_bids(tmp_path):
    f = os.path.join(ROOT, "config", "traps_live.toml")
    text = "\n".join(x for x in open(f).read().splitlines() if not x.startswith(("cheap = ", "gap = ")))
    line = next(x for x in text.splitlines() if x.startswith("rungs = "))

    def load(new):
        (tmp_path / "x.toml").write_text(text.replace(line, new).replace("max_resting_usd = 45000.0", "max_resting_usd = 60000.0"))
        return tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    c = load("rungs = []\ncheap = [[0.15, 10.0], [0.05, 10.0]]\ngap = 0.25")
    assert c.traps.cheap == [[.15, 10.0], [.05, 10.0]] and not c.traps.rungs
    load("rungs = [[0.20, 2.5], [0.30, 5.0]]\ncheap = [[0.15, 10.0], [0.05, 10.0]]\ngap = 0.25")
    assert c.traps.no_x == .5                                                                 # reports/187
    for bad in ("0.0", "1.5"):
        with pytest.raises(ValueError):
            (tmp_path / "z.toml").write_text(open(f).read().replace("no_x = 0.5 ", f"no_x = {bad} "))
            tb.load_config(str(tmp_path / "z.toml"), live_flag=True)
    for bad in ("rungs = []\ncheap = [[0.15, 20.0], [0.05, 20.0]]\ngap = 0.25", "rungs = [[0.20, 2.5], [0.30, 20.0]]\ncheap = [[0.15, 10.0], [0.05, 10.0]]\ngap = 0.25", "rungs = []\ncheap = [[0.05, 10.0], [0.15, 10.0]]\ngap = 0.25",
                "rungs = []\ncheap = [[0.30, 10.0]]\ngap = 0.25", "rungs = []\ncheap = [[0.15, 10.0]]\ngap = 0.10", "rungs = []\ncheap = [[0.15, 0.5]]\ngap = 0.25"):
        with pytest.raises(ValueError):
            load(bad)
    with pytest.raises(ValueError):                                                           # a bid during a game has `rungs` of its own
        (tmp_path / "y.toml").write_text(open(os.path.join(ROOT, "config", "traps_ingame.toml")).read().replace("gap = 0.20", "gap = 0.20\ncheap = [[0.05, 5.0]]"))
        tb.load_config(str(tmp_path / "y.toml"))


def test_one_refusal_for_money_is_the_matter_of_one_market(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=60)
        cl = b.broker.client
        real = cl.post_order

        async def post(signed):
            if signed["asset_id"] in ("y7", "n7"):                             # a market where the exchange counts differently
                return types.SimpleNamespace(ok=False, code="rejected", message="not enough balance / allowance")
            return await real(signed)
        cl.post_order = post
        await steps(b, 60)
        assert len(cl.open) == 118 and not j.of("trap_cap") and b.broker.limit() is None
        for _ in range(8):
            ck.t += 700
            b.dirty |= set(b.sides)
            await steps(b, 6)
        assert len(cl.open) == 118 and b.broker.limit() is None                # asked again and again over hours: still that market only
    run(go())


def test_too_many_cancels_at_once_are_tried_again_in_silence(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=70)
        await steps(b, 60)
        cl, br = b.broker.client, b.broker
        assert len(cl.open) == 140
        real, n, naps = cl.cancel_orders, [0], []

        class RateLimitError(Exception):
            status = None

        async def cancel(order_ids):
            n[0] += 1
            if n[0] in (1, 2, 4):                                              # the other bot of the wallet has just used the limit up
                raise RateLimitError("Request to https://clob.polymarket.com/orders was rate limited")
            return await real(order_ids=order_ids)

        async def nap(s):
            naps.append(s)
        cl.cancel_orders, br._sleep = cancel, nap
        b.stopped = "test"
        b._stop = True
        await br.quiesce()
        assert not cl.open and len(j.of("trap_rate")) == 3 and not j.of("api_error") and not j.of("mm_live_error") and naps.count(2.0) == 3
    run(go())


def test_a_cancel_lost_with_the_connection_is_sent_again_at_once(tmp_path):
    """The exchange closes a connection after 10 000 requests: a pulled bid must not wait a second for its next try (during a game it has less than one)."""
    async def go(carried_out, tries):
        b, ck, j = make(tmp_path / f"{carried_out}{tries}", live=True, n=3)
        await steps(b, 10)
        cl, br = b.broker.client, b.broker
        oids, real, n, naps = list(cl.open), cl.cancel_orders, [0], []
        assert len(oids) == 6

        class TransportError(Exception):
            pass

        async def cancel(order_ids):
            n[0] += 1
            if n[0] <= tries:
                if carried_out:                                                # done, only the answer was lost: the next try is told that the order is gone
                    await real(order_ids=order_ids)
                raise TransportError("<ConnectionTerminated error_code:0, last_stream_id:19999, additional_data:None>")
            return await real(order_ids=order_ids)

        async def nap(s):
            naps.append(s)
        cl.cancel_orders, br._sleep = cancel, nap
        if tries > 5:
            with pytest.raises(TransportError):
                await br.cancel(oids[:2])
            assert n[0] == 6 and len(br.orders) == 6                           # no line at all: the bot asks again later, the orders are still believed resting
            return
        late = await br.cancel(oids[:2])
        assert n[0] == tries + 1 and naps == [0.05] * tries and set(cl.open) == set(br.orders) == set(oids[2:])
        assert late == (set(oids[:2]) if carried_out else set()) and not j.of("fill") and len(j.of("api_error")) == tries
    for x in ((False, 1), (True, 1), (False, 3), (False, 9)):
        run(go(*x))


def test_the_orders_of_the_last_two_hours_are_looked_through_every_ten_minutes(tmp_path):
    """26 Dec 2026: 15 orders a second make a hundred thousand in two hours; to go through them every five seconds was a twentieth of all work of the bots during games."""
    async def go():
        b, ck, j = make(tmp_path, live=True, n=2)
        await steps(b, 20)
        br = b.broker
        br.gc()
        o = next(iter(br.orders))
        br.known["old"] = br.known[o]
        old = br.known["old"] = type(br.known[o])(**{**vars(br.known[o])}) if hasattr(br.known[o], "__dict__") else br.known[o]
        old.t = ck() - 8000
        ck.t += 300
        br.gc()
        assert "old" in br.known
        ck.t += 301
        br.gc()
        assert "old" not in br.known and o in br.known
    run(go())
