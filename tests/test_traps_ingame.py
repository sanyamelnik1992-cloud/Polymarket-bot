"""Far bids during a game (what = "ingame", reports/177): fixed prices, a bid rests only while the best bid of its side is 20 cents above it, what was bought is held to the end."""
import asyncio
import json
import os
import re
import time

import pytest

import test_traps as t
from pmbot import notify, ops
from pmbot import traps as T
from pmbot.bot import traps as tb
from test_traps import NOW, Clock, Feed, J, bids, game, gm, run, steps

INGAME = os.path.join(t.ROOT, "config", "traps_ingame.toml")


def make(tmp_path, n=1, at=(.50, .52), broker=None, started=600.0, delay=0, **kw):
    cfg = tb.load_config(INGAME)
    for k, v in kw.items():
        setattr(cfg.traps, k, v)
    cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j")
    ck, j = Clock(), J()
    b = tb.Traps(cfg, j, broker=broker or tb.PaperTraps(cfg.live, journal=j, delay_s=delay, clock=ck), clock=ck, get=None)
    b.feed = Feed(b)
    for i in range(1, n + 1):
        m = T.market_of(gm(i, endDate="2026-12-25T18:00:00Z"), {"slug": f"e{i}", "volume": 900}, [])
        b.M[f"0xc{i}"] = {**m, "start": NOW - started, "end": NOW - started + 86400, "typ": "child_moneyline", "fam": "esports", "ev": "g1"}
    b.tok = {x: (c, s) for c, m in b.M.items() for s, x in enumerate(m["tok"])}
    for c in b.M:
        b.feed.set(c, *at)
    b.rank()
    return b, ck, j


async def settle(b, ck, s=1.1, n=4):
    for _ in range(n):
        ck.t += s
        b.dirty |= set(b.sides)
        await steps(b, 6)


def prices(b, side="U"):
    return sorted((round(o.price, 2) for o in b.broker.orders.values() if o.side == side), reverse=True)


def test_only_games_that_are_being_played():
    pages = [{"events": [game("cs2-a-b", ("games", "esports"), start="2026-12-25T11:00:00Z", ms=[gm(1, start="2026-12-25 11:00:00+00"), gm(2, start="2026-12-25 11:00:00+00", closed=True),
                                                                                                   gm(3, start="2026-12-25 11:00:00+00", volumeNum=150000)]),
                         game("cs2-c-d", ("games", "esports"), start="2026-12-25T11:00:00Z", ended=True, ms=[gm(4, start="2026-12-25 11:00:00+00")]),      # over, but its market is still open: the winner can be swept too
                         game("mlb-c-d", ("games", "mlb"), start="2026-12-25T11:00:00Z", ms=[gm(9, start="2026-12-25 11:00:00+00")]),      # the one sport that lost
                         game("ufc-c-d", ("games", "ufc"), start="2026-12-25T11:00:00Z", ms=[gm(8, start="2026-12-25 11:00:00+00")]),
                         game("cs2-e-f", ("esports",), start="2026-12-25T11:00:00Z", ms=[gm(5, start="2026-12-25 11:00:00+00")]),
                         game("cs2-g-h", ("games", "esports"), start="2026-12-25T11:00:00Z", ms=[gm(6, start="2026-12-24 02:00:00+00"), gm(7, start="2026-12-25 18:00:00+00")])], "next_cursor": None}]
    asked = []

    def get(url, q):
        asked.append(q)
        return pages[0]
    U = T.fetch_ingame(get, NOW, pause=0)
    assert [m["slug"] for m in U] == ["m1", "m4"] and U[0]["start"] == T.parse_ts("2026-12-25T11:00:00Z") and U[0]["fam"] == "esports" and U[0]["end"] == U[0]["start"] + 86400
    assert asked[0]["tag_slug"] == "esports" and asked[0]["closed"] == "false"


def test_a_bid_rests_only_while_the_price_is_far_above_it(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)                                  # YES 0.50, NO 0.48
        await steps(b)
        assert not bids(b)                                         # three seconds of a standing book first
        await settle(b, ck)
        assert prices(b) == [.30, .20, .12, .06, .03] and prices(b, "D") == [.20, .12, .06, .03]          # 0.48 - 0.30 is under 20 cents
        assert {round(o.price, 2): o.size for o in b.broker.orders.values() if o.side == "U"} == {.30: 5, .20: 10, .12: 41, .06: 166, .03: 666}
        b.feed.set("0xc1", .49, .52)
        await steps(b)
        assert prices(b) == [.30, .20, .12, .06, .03] and not b.broker.stats["cancels"]                   # 19 cents: may stay
        b.feed.set("0xc1", .33, .36)
        await steps(b)
        ck.t += 3.5
        b.feed.set("0xc1", .49, .52)                               # three and a half seconds later the quotes are back: nothing was pulled for that
        await settle(b, ck)
        assert prices(b) == [.30, .20, .12, .06, .03] and not b.broker.stats["cancels"]
        b.feed.set("0xc1", .33, .36)                               # the price walks down: pulled after four seconds
        await steps(b)
        assert len(prices(b)) == 5
        ck.t += 4.0
        await steps(b)
        assert prices(b) == [.12, .06, .03]
        b.feed.set("0xc1", .10, .13)
        await settle(b, ck, n=5)
        assert prices(b) == []
        b.on_trade("0xc1", 0, "SELL", .01, 500, 0)                 # the end of the losing side reaches nobody
        assert not b.pos
        await settle(b, ck)
        assert prices(b, "D") == [.30, .20, .12, .06, .03]         # NO stands at 0.87 now
    run(go())


def test_a_run_through_the_book_is_bought_once_and_held_to_the_end(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)
        await settle(b, ck)
        for q, n in ((.50, 100), (.25, 40), (.10, 30), (.05, 20)):              # one order, level after level
            b.on_trade("0xc1", 0, "SELL", q, n, 0)
        p = b.pos["0xc1|0"]
        assert p["n"] == 5 + 10 + 40 and p["paid"] == pytest.approx(5 * .30 + 10 * .20 + 40 * .12) and p["target"] == 1.0 and p["old"] == .50      # of 30 at 0.10 the 20 c bid took 10, the 12 c bid the rest
        await settle(b, ck)
        assert prices(b) == [.06, .03]                             # every rung that bought something is done, the ones nobody reached still wait
        b.feed.set("0xc1", .48, .50)
        await settle(b, ck, n=6)
        assert prices(b) == [.06, .03] and not b.broker.sells      # no second purchase, no sale
        for _ in range(3):
            await b.tend(p)
        assert not b.broker.sells and p["n"] == 55 and b.bets == 1
        b._get = lambda url, q: [{"closed": True, "umaResolutionStatus": "resolved", "outcomePrices": json.dumps(["1", "0"])}]
        b.nap = lambda s: setattr(b, "_stop", True) or t.asyncio.sleep(0)
        await b.result_loop()
        assert not b.pos and b.realized == pytest.approx(55 - p["paid"]) and j.of("settle")[0]["how"] == "result"
        b._stop = False
        b2 = tb.Traps(b.cfg, J(), broker=tb.PaperTraps(b.cfg.live, clock=ck), clock=ck, get=None)
        assert len([k for k in b2.done if k.startswith("0xc1|0|")]) == 3                                  # remembered over a restart
    run(go())


def test_a_bid_on_its_way_out_can_still_be_hit(tmp_path):
    """The paper broker lets a pulled bid live for the time a real cancel takes: a slow bot would show purchases on the way down."""
    async def go():
        b, ck, j = make(tmp_path)
        await settle(b, ck)
        b.feed.set("0xc1", .20, .23)
        b.step()
        ck.t += 4.0
        b.step()                                                   # the pull is on its way
        b.on_trade("0xc1", 0, "SELL", .15, 50, 0)
        assert b.pos["0xc1|0"]["n"] == 5 + 10 and [f["pull_ms"] for f in j.of("fill")] == [0, 0]
        await steps(b)
        assert prices(b) == []
    run(go())


def test_the_price_before_the_sweep_is_remembered(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)
        assert b.before("0xc1", 0) == .50 and b.before("0xc1", 1) == .48 and b.before("0xnone", 0) == 0.0
        ck.t += 60
        b.feed.set("0xc1", .55, .57)
        ck.t += 1
        b.feed.set("0xc1", .07, .57)                               # the sweep: the book is empty now, the news of our purchase comes a moment later
        assert b.before("0xc1", 0) == .55 and b.before("0xc1", 1) == .48
        ck.t += 4.5
        assert b.before("0xc1", 0) == .55
        ck.t += 1
        assert b.before("0xc1", 0) == .07
        for k in range(200):                                       # quotes that flicker for hours do not pile up
            ck.t += 1
            b.feed.set("0xc1", .30 + .01 * (k % 2), .57)
        assert len(b.was[("0xc1", 0)]) <= 8 and b.before("0xc1", 0) == .31
    run(go())


def test_what_came_back_is_sold_at_once_the_rest_is_held(tmp_path):
    """reports/178: the quotes stand again where they were before the sweep -> the shares go to the bids; after a goal they do not come back -> held to the end."""
    async def go():
        b, ck, j = make(tmp_path, n=2, back=.9)
        await settle(b, ck)
        for c in ("0xc1", "0xc2"):
            b.on_trade(c, 0, "SELL", .10, 200, 0)
            b.feed.set(c, .08, .60)
        p, q = b.pos["0xc1|0"], b.pos["0xc2|0"]
        assert p["n"] == q["n"] == 5 + 10 + 41 and p["old"] == .50
        await b.tend(p)
        assert p["n"] == 56                                        # 0.08 is not the old price
        b.feed.set("0xc1", .44, .60)
        await b.tend(p)
        assert p["n"] == 56                                        # 88 % of it
        b.feed.set("0xc1", .47, .60)
        await b.tend(p)
        assert "0xc1|0" not in b.pos and b.realized == pytest.approx(56 * .47 - p["paid"] - p["fee"] * .47 * .53 * 56) and j.of("trap_sale")[0]["how"] == "back"
        await settle(b, ck)
        assert prices(b) == [.06, .06, .03, .03]                   # sold, but the three prices have had their purchase
        for _ in range(3):
            ck.t += 600
            await b.tend(q)
        assert q["n"] == 56 and len(b.pos) == 1
    run(go())


def test_a_refused_sale_waits_and_never_goes_under_the_limit(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, back=.9)
        await settle(b, ck)
        b.on_trade("0xc1", 0, "SELL", .10, 200, 0)
        p, asked = b.pos["0xc1|0"], []

        async def fak(token, key, side, floor, shares):
            asked.append((ck.t, floor, shares))
            return None if len(asked) < 3 else {"price": .455, "size": 20.0}
        b.broker.fak_sell = fak
        b.feed.set("0xc1", .46, .60)
        t0 = ck.t
        for _ in range(60):
            ck.t += 1
            await b.tend(p)
        assert [round(a - t0) for a, _, _ in asked[:3]] == [1, 6, 16] and {f for _, f, _ in asked} == {.45} and [n for _, _, n in asked[:4]] == [56, 56, 56, 36]      # fresh shares cannot be sold for some seconds
        assert not b.pos and p["bought"] == 56 and p["got"] > 0 and b.realized > 0                       # 20 + 20 + 16
        b.feed.set("0xc1", .60, .62)
    run(go())


def test_nothing_before_the_start_and_not_too_much_in_one_game(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=3, started=-100.0, max_event_positions=2)
        await settle(b, ck, s=5)
        assert not bids(b)
        ck.t = NOW + 101
        await settle(b, ck)
        assert len(b.broker.orders) == 27
        for c in ("0xc1", "0xc2"):
            b.on_trade(c, 0, "SELL", .25, 40, 0)
        await settle(b, ck)
        left = {(o.key, o.side) for o in b.broker.orders.values()}
        assert left == {("m1", "U"), ("m2", "U")}                  # two positions in this game: only the deeper bids of the same sides stay
    run(go())


def test_the_list_is_read_again_every_minute(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)
        page = {"events": [game("cs2-a-b", ("games", "esports"), start="2026-12-25T11:30:00Z", ms=[gm(1, start="2026-12-25 11:30:00+00"), gm(2, start="2026-12-25 11:30:00+00")])], "next_cursor": None}
        b._get = lambda url, q: page
        task = t.asyncio.create_task(b.universe_loop())
        for _ in range(200):
            await t.asyncio.sleep(.005)
            if j.of("trap_rank"):
                break
        b._stop = True
        await task
        assert set(b.M) == {"0xc1", "0xc2"} and len(b.order) == 20 and not j.of("feed_error") and j.of("trap_rank")[0]["in_sides"] == 4
        page["events"] = []
        b._stop = False
        task = t.asyncio.create_task(b.universe_loop())
        for _ in range(200):
            await t.asyncio.sleep(.005)
            if len(j.of("trap_rank")) == 2:
                break
        b._stop = True
        await task
        b._stop = False
        await steps(b)
        assert not b.order and not b.sides
    run(go())


def test_the_settings(tmp_path):
    c = tb.load_config(INGAME)
    assert c.mode == "paper" and c.traps.what == "ingame" and c.traps.gap == .20 and [q for q, _ in c.traps.rungs] == [.30, .20, .12, .06, .03] and c.traps.max_volume == 100000
    text = open(INGAME).read()
    for a, b in (("gap = 0.20", "gap = 0.05"), ("[0.20, 2.0]", "[0.40, 2.0]"), ("[0.30, 1.5]", "[0.70, 1.5]"), ("pull_s = 4.0", "pull_s = 40.0"), ("gap = 0.20", "gap = 0.20\nback = 0.3"), ('mode = "paper"', 'mode = "live"')):
        assert a in text, a
        (tmp_path / "x.toml").write_text(text.replace(a, b))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag='"live"' in b)


# ------------------------------------------------------------------------------------------------ real money
LIVE = os.path.join(t.ROOT, "config", "traps_ingame_live.toml")


def real_broker(cfg, client, ck, j):
    c = cfg.traps
    br = tb.TrapBroker(cfg.live, max_bids=c.max_bids, need_usd=c.max_positions_usd, per_token=len(c.rungs) + len(c.cheap), journal=j, client=client, geoblock_get=t.OK_GEO, env=t.ENV, clock=ck)
    br.stream_ok, br.hb_ok_at, br.balance_usd, br.wallet, br.taker = True, float("inf"), 300.0, t.WALLET.lower(), t.Taker(client)
    return br


def two_bots(tmp_path, n=2):
    """"Ловушки: спорт" and "Ловушки: во время игры" of one wallet, on the same markets; the start is in two hours."""
    ck, cl, out = Clock(), t.Client(), []
    for i, name in enumerate(("traps_games_live.toml", "traps_ingame_live.toml")):
        cfg = tb.load_config(os.path.join(t.ROOT, "config", name), live_flag=True)
        cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / f"s{i}" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / f"j{i}")
        if i == 0:
            cfg.traps.yields_to = str(tmp_path / "s1" / "wants.json")
        j = J()
        b = tb.Traps(cfg, j, broker=real_broker(cfg, cl, ck, j), clock=ck, get=None)
        b.feed = Feed(b)
        for k in range(1, n + 1):
            m = T.market_of(gm(k, endDate="2026-12-25T18:00:00Z"), {"slug": f"e{k}", "volume": 900}, [])
            b.M[f"0xc{k}"] = {**m, "start": NOW + 7200, "end": NOW + (6600 if i == 0 else 7200 + 86400), "typ": "moneyline", "fam": "esports", "ev": f"g{k}"}
        b.tok = {x: (c, s) for c, m in b.M.items() for s, x in enumerate(m["tok"])}
        for c in b.M:
            b.feed.set(c, .50, .52)
        b.rank()
        out.append(b)
    return out[0], out[1], ck, cl


async def both(g, i, ck, s=1.1, n=4):
    for _ in range(n):
        ck.t += s
        for b in (g, i):
            b.dirty |= set(b.sides)
            await steps(b, 8)


def test_two_bots_of_one_wallet_follow_each_other_in_a_market(tmp_path):
    async def go():
        g, i, ck, cl = two_bots(tmp_path)
        await both(g, i, ck, 5)
        assert len(g.broker.orders) == 8 and not i.broker.orders and set(g.broker.orders) == set(cl.open)          # 15 and 5 cents on four sides
        before = set(cl.open)
        ck.t = NOW + 6601                                          # ten minutes before the start
        await both(g, i, ck)
        assert not g.broker.orders and not cl.open and before
        ck.t = NOW + 7201                                          # the game begins
        await both(g, i, ck, n=5)
        mine = set(i.broker.orders)
        assert len(mine) == 12 and mine == set(cl.open) and not g.broker.orders      # 6, 3 and 2 cents on both sides of two markets
        for _ in range(4):                                         # the bot of the hours before looks at its orders again and again: these are none of its own
            ck.t += 90
            await g.broker.reconcile()
            await i.broker.reconcile()
        assert set(cl.open) == mine and not g.journal.of("trap_stray") and not i.journal.of("trap_stray")
        o = next(o for o in mine if i.broker.orders[o].token == "y1" and i.broker.orders[o].price == .06)
        cl.open.pop(o)
        for b in (g, i):                                           # both hear of every trade of the wallet
            b.broker.handle_trade(t.trade("t1", "MATCHED", (o, 8, .06, t.WALLET, "y1")))
        assert not g.pos and len(i.pos) == 1 and not g.broker.taker.sales
        assert await g.broker.quiesce() == 0 and set(cl.open) == mine - {o}         # its stop leaves them alone too
        await i.broker.quiesce()
        assert not cl.open
    run(go())


def test_before_the_start_a_lost_order_is_still_ours(tmp_path):
    async def go():
        g, i, ck, cl = two_bots(tmp_path, n=1)
        await both(g, i, ck, 5)
        g.broker.known.clear()                                     # the answer to an order never came, its fill does
        oid = next(k for k, o in g.broker.orders.items() if o.token == "y1" and o.price == .15)
        g.broker.orders.pop(oid)
        for b in (g, i):
            b.broker.tokens.setdefault("y1", ("m1", "U", tb.FAR_END))
            b.broker.handle_trade(t.trade("t1", "MATCHED", (oid, 66, .15, t.WALLET, "y1")))
        assert len(g.pos) == 1 and g.pos["0xc1|0"]["target"] == .50 and not i.pos                       # the in-game bot has nothing there before the start
        for _ in range(3):
            ck.t += 90
            await g.broker.reconcile()
        assert oid not in cl.open and g.journal.of("trap_stray")
        ck.t = NOW + 7300                                          # during the game: only a purchase at one of our prices can be ours
        i.broker.handle_trade(t.trade("t2", "MATCHED", ("x1", 5, .33, t.WALLET, "y1")))
        assert not i.pos
        i.broker.handle_trade(t.trade("t3", "MATCHED", ("x2", 8, .06, t.WALLET, "y1")))
        assert i.pos["0xc1|0"]["n"] == 8
    run(go())


def test_after_a_crash_the_games_bot_leaves_the_running_games_alone(tmp_path):
    async def go():
        g, i, ck, cl = two_bots(tmp_path)
        await both(g, i, ck, 5)
        g.save()
        ck.t = NOW + 60
        again = tb.Traps(g.cfg, J(), broker=real_broker(g.cfg, cl, ck, J()), clock=ck, get=None)
        assert set(again.left) == {"y1", "n1", "y2", "n2"}         # started again before the games: its old bids go
        assert await again.broker.clear_leftovers(again.left) == 8 and not cl.open
        ck.t = NOW + 7300
        assert not tb.Traps(g.cfg, J(), broker=real_broker(g.cfg, cl, ck, J()), clock=ck, get=None).left      # during them: none of its bids can be left there
    run(go())


def test_the_live_limits(tmp_path):
    c = tb.load_config(LIVE, live_flag=True)
    p = tb.load_config(INGAME)
    assert (c.traps.what, c.traps.shares, c.traps.max_positions_usd, c.traps.test_stop, c.traps.test_limit, c.live.reserve_usd) == ("ingame", 5, 60, 30, 60, 60)
    assert c.traps.rungs == [[.06, 10.0], [.03, 8.0], [.02, 6.0]] and c.traps.lo == .40 and c.traps.poll_s + c.traps.pull_s <= 1.7 and c.traps.watch and c.traps.back == .9         # reports/193: only under a side from 40 cents on
    assert sum(u for _, u in c.traps.rungs) == tb.CAPS["ingame"]["ladder_usd"] == 24 and (p.traps.lo, max(q for q, _ in p.traps.rungs)) == (.10, .30)              # the paper twin keeps the old ladder
    assert (c.traps.gap, c.traps.back_h) == (p.traps.gap, p.traps.back_h) and set(c.traps.tags) <= set(p.traps.tags)
    assert (c.traps.max_volume, p.traps.max_volume) == (1e6, 1e5) and c.traps.skip_types == ["tennis_completed_match"]         # reports/179: the big markets passed their own test
    assert c.state_file != p.state_file and c.journal_dir == "data/journal-traps-ingame-live"
    src = open(os.path.join(t.ROOT, "pmbot", "bot", "traps.py")).read()                                             # the bot's own pace never reaches the runaway guard, at which new bids wait
    assert tb.HOT * c.live.max_orders_hour > 3600 / float(re.search(r"PLACE_GAP_S = ([0-9.]+)", src).group(1)) / tb.Traps.PACE["ingame"]
    text = open(LIVE).read()
    for a, b in (("max_bids = 10000", "max_bids = 10001"), ("\nshares = 5\n", "\nshares = 6\n"), ("max_positions_usd = 60.0", "max_positions_usd = 61.0"), ("test_stop = 30.0", "test_stop = 31.0"), ("test_limit = 60.0", "test_limit = 61.0"),
                 ("max_event = 400 ", "max_event = 401 "), ("max_event_positions = 6", "max_event_positions = 7"), ("reserve_usd = 60.0", "reserve_usd = 50.0"), ("[0.06, 10.0], [", "[0.06, 14.0], ["), ("gap = 0.20", "gap = 0.15"),
                 ("max_resting_usd = 100000.0", "max_resting_usd = 5000.0"), ("\npoll_s = 1.0", "\npoll_s = 0.1"), ("\npoll_s = 1.0", "\npoll_s = 5.0")):
        assert text.count(a) == 1, a
        (tmp_path / "x.toml").write_text(text.replace(a, b))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    with pytest.raises(ValueError):
        tb.load_config(LIVE)
    a, b = (tb.Traps(x, J(), broker=tb.PaperTraps(x.live, journal=J(), clock=Clock()), clock=Clock(), get=None) for x in (c, p))
    assert isinstance(a.feed, tb.PollFeed) and a.feed.every == 1.0 and isinstance(b.feed, tb.BookFeed)            # paper needs the public trades: it follows the stream
    text = open(INGAME).read()
    assert text.count("gap = 0.20") == 1
    (tmp_path / "x.toml").write_text(text.replace("gap = 0.20", "gap = 0.20\npoll_s = 1.5"))
    with pytest.raises(ValueError):
        tb.load_config(str(tmp_path / "x.toml"))


def test_when_places_are_short_the_busiest_markets_keep_all_their_bids(tmp_path):
    b, ck, j = make(tmp_path, n=10)
    for i, m in enumerate(sorted(b.M.values(), key=lambda m: m["cid"])):
        m["vol"] = 5000.0 + 100 * (i % 5) + i                                                                                              # the busiest are 0xc5 and its like, not the first of the list
    busy = [m["cid"] for m in sorted(b.M.values(), key=lambda m: -m["vol"])]
    b.c.max_bids = 100
    b.rank()
    assert len(b.order) == 100 and b.order[:5] == [(busy[0], 0), (busy[0], 0, 1), (busy[0], 0, 2), (busy[0], 0, 3), (busy[0], 0, 4)]  # a place for everybody
    for places in (90, 40, 25):
        b.c.max_bids = places
        b.rank()
        assert b.wants == len(b.order) == places
        assert [k[0] for k in b.order] == [c for c in busy for _ in range(10)][:places]                                             # market by market, both sides with all their rungs, also the dearest one
        assert sum(len(k) == 2 for k in b.order) == places // 5
    b.c.max_bids = 40
    b.feed.set(busy[0], .15, .17)                                                                                                   # a side at 0.15 has no room for a bid: it is watched, but takes no place
    b.rank()
    assert len(b.order) == 40 + 5 and b.wants == 40 and (busy[0], 0) in b.order and (busy[4], 0, 4) in b.order


def test_the_ladders_make_room_for_the_bids_during_games(tmp_path):
    """One wallet, one number of bids: a bid during a game is worth more than one that waits."""
    async def go():
        b, ck, j = make(tmp_path, n=3)
        b.cfg.mode = "live"                                        # only a real bot tells the others
        b.rank()
        d = json.load(open(tmp_path / "s" / "wants.json"))
        assert d == {"t": ck.t, "wants": 30}
        g, ck2, j2 = t.make(tmp_path, live=True, n=300, max_event=4)
        g.c.together, g.c.portion, g.c.yields_to = 1000, .5, str(tmp_path / "s" / "wants.json")
        ck2.t = ck.t = ck.t + 60
        b.rank()
        assert g.places(ck2.t) == 400                              # (1 000 - 1.1 x 30 - 100) / 2 = 433, in hundreds
        await steps(g, 200)
        assert len(g.broker.orders) == 400
        json.dump({"t": ck2.t, "wants": 600}, open(tmp_path / "s" / "wants.json", "w"))
        await steps(g, 5)
        assert len(g.broker.orders) == 400                         # it looks every ten seconds
        ck2.t += 11
        await steps(g, 30)
        assert len(g.broker.orders) == 100 and {k for k, x in g.sides.items() if x.oid} == set(g.order[:100])       # the best ones stay
        ck2.t += 1000                                              # that bot is off: its file is old
        g.feed.age_s = 0
        await steps(g, 200)
        assert g.places(ck2.t) == 500 and len(g.broker.orders) == 500
        (tmp_path / "s" / "wants.json").write_text("{")
        ck2.t += 11
        assert g.places(ck2.t) == 500
    run(go())


def test_when_the_exchange_takes_no_more_the_ladders_go_down(tmp_path):
    """Nobody knows its limit (9 909 were taken). The bids during games are worth most: the refused bot waits a moment, the ladders give up places for six hours."""
    async def go():
        g, i, ck, cl = two_bots(tmp_path, n=60)
        g.c.together, g.c.portion = 300, .9                            # 270, in hundreds: 200
        (tmp_path / "s1" / "wants.json").unlink()                      # no game is played yet
        real, n0, shots = cl.post_order, [0], []

        async def post(signed):
            shots.append(ck.t)
            if len(cl.open) >= 110:
                n0[0] += 1
                return t.types.SimpleNamespace(ok=False, code="rejected", message="open order limit reached")
            return await real(signed)
        cl.post_order = post
        for _ in range(3):
            ck.t += 1.1
            g.dirty |= set(g.sides)
            await steps(g, 60)
        full = json.load(open(tmp_path / "s1" / "full.json"))
        assert len(cl.open) == 110 and full == {"t": pytest.approx(ck.t), "total": 110} and n0[0] <= 41 and g.journal.of("trap_full")[0]["total"] == 110 and not g.journal.of("trap_cap")
        n = n0[0]
        for m in i.M.values():                                         # the games begin: now the other bot wants places too
            m["start"], m["end"] = ck.t - 60, ck.t + 86000
        i.c.max_bids = 40
        i.rank()
        assert json.load(open(tmp_path / "s1" / "wants.json"))["wants"] == 40
        for _ in range(12):                                            # its clock of the refusal is the broker's own
            ck.t += 1.1
            i.dirty |= set(i.sides)
            await steps(i, 8)
        assert n0[0] > n and not i.broker.orders and i.broker.full() and i.broker.limit() is None                       # refused: it waits, nothing is cut
        ck.t += 11
        assert g.places(ck.t) == 100                                   # (110 - 200 - 144) x 0.9: the least it keeps
        g.dirty |= set(g.sides)
        await steps(g, 60)
        assert len(cl.open) == 100
        n, i.broker.full_until = n0[0], 0.0                            # a minute and a half later
        for _ in range(6):
            ck.t += 1.1
            i.dirty |= set(i.sides)
            await steps(i, 20)
        assert len(i.broker.orders) == 10 and n0[0] > n                # what there is room for
        assert g.told("full.json", "total", ck.t, tb.CAP_S) == 110 and g.told("full.json", "total", ck.t + 21700, tb.CAP_S) is None
        g._looked = -1e9
        assert g.places(ck.t + 21700) == 200 and g.told("nothing.json", "total", ck.t, 10) is None                      # six hours later all of them are tried again
    run(go())


def test_three_bots_together_stay_under_the_pace_of_the_exchange(tmp_path):
    """The exchange takes 40 orders a second from a wallet; after an update three bots of this kind fill their lists at the same moment, and "Ступени" need room."""
    assert tb.Traps.PLACE_GAP_S == 0.0                             # switched off for the other tests
    src = open(os.path.join(t.ROOT, "pmbot", "bot", "traps.py")).read()
    gap = float(re.search(r"PLACE_GAP_S = ([0-9.]+)", src).group(1))
    assert gap == 0.085 and sum(1 / gap / tb.Traps.PACE[x] for x in ("ingame", "quiet", "games", "mid", "top")) < 40

    async def go():
        b, ck, j = t.make(tmp_path, live=True, n=12)
        b.PLACE_GAP_S = 0.02
        a = t.asyncio.get_running_loop().time()
        await steps(b, 60)
        while len(b.broker.orders) < 12:
            await t.asyncio.sleep(.01)
            b.step()
        assert t.asyncio.get_running_loop().time() - a >= 11 * 0.04

        _, i, ck, cl = two_bots(tmp_path, n=4)                     # the bot during games: three orders on their way at once, still one after the other at its pace
        real, at, busy = cl.post_order, [], [0, 0]

        async def slow(signed):
            at.append(t.asyncio.get_running_loop().time())
            busy[0] += 1
            busy[1] = max(busy)
            await t.asyncio.sleep(.05)
            busy[0] -= 1
            return await real(signed)
        cl.post_order, i.PLACE_GAP_S = slow, 0.04
        for m in i.M.values():
            m["start"], m["end"] = ck.t - 60, ck.t + 86000
        for _ in range(8):
            ck.t += 1.1
            i.dirty |= set(i.sides)
            i.step()
            while i._bg:
                await t.asyncio.sleep(.01)
        assert len(i.broker.orders) == 24 and at[-1] - at[0] >= 23 * 0.02 * 0.9                                             # 0.02 s apart (over all of them: a busy machine is late with single ones)
        assert 2 <= busy[1] <= 3                                                                                             # not one after the answer of the other
    run(go())


def test_a_bot_goes_faster_while_the_others_leave_the_exchange_idle(tmp_path):
    """26 Dec 2026: the two ladders that wait for days have 6.6 of the 40 orders a second and send one or two; at 15:00 UTC the ladders during games want 80. The exchange says how many may go at once."""
    async def go():
        _, i, ck, cl = two_bots(tmp_path, n=4)
        b, _, _ = t.make(tmp_path / "quiet", live=True, n=12)
        now, real = [100.0], tb.time.monotonic
        tb.time.monotonic = lambda: now[0]
        try:
            for x in (i, b):
                x.PLACE_GAP_S, x.slow = .085, 1.0
                assert x.gap_s() == .085                                                                                         # the exchange has said nothing yet
            say = lambda n: [(setattr(x.broker, "left", n), setattr(x.broker, "left_t", now[0])) for x in (i, b)]                 # noqa: E731
            for n, during, waiting in ((60, .3, .3), (45, .3, .3), (44, .3, 1), (25, .3, 1), (24, 1, 1), (10, 1, 1), (9, 3, 3), (-5, 3, 3)):
                say(float(n))
                assert (round(i.gap_s() / .085, 6), round(b.gap_s() / .085, 6)) == (during, waiting), n
            say(60.0)
            now[0] += 1.1                                                                                                        # an old word: other bots may have used it up
            assert i.gap_s() == b.gap_s() == .085
        finally:
            tb.time.monotonic = real

        seen, post, i.PLACE_GAP_S = [], cl.post_order, 0.0                                                                       # only what is said to a new order counts, not the 120 of the cancels

        async def tells(signed):
            i.broker.on_room(t.types.SimpleNamespace(remaining=31, tier="x"))
            i.broker.on_room(t.types.SimpleNamespace(remaining=None, tier="x"))
            seen.append(tb.ORDERS.get())
            return await post(signed)
        cl.post_order = tells
        i.broker.left = i.broker.left_low = None
        i.broker.on_room(t.types.SimpleNamespace(remaining=120))
        assert i.broker.left is None and not tb.ORDERS.get()
        for m in i.M.values():
            m["start"], m["end"] = ck.t - 60, ck.t + 86000
        for _ in range(8):
            ck.t += 1.1
            i.dirty |= set(i.sides)
            i.step()
            while i._bg:
                await t.asyncio.sleep(.01)
        assert len(cl.open) == 24 and seen == [True] * 24 and i.broker.left == i.broker.left_low == 31 and not tb.ORDERS.get()
        i.log_status()
        assert i.journal.of("status")[-1]["orders_left"] == 31 and i.broker.left_low is None and i.broker.left == 31
    run(go())


def test_the_units_are_known_everywhere():
    svc = lambda u: open(os.path.join(t.ROOT, "deploy", u + ".service")).read()  # noqa: E731
    inst = open(os.path.join(t.ROOT, "deploy", "install_units.sh")).read()
    once, auto = (re.search(rf'(?m)^{k}="([^"]*)"', inst).group(1).split() for k in ("START_ONCE", "AUTOSTART"))
    u, p = "pmbot-traps-ingame-live", "pmbot-traps-ingame"
    for x in (u, p):
        assert f"ConditionPathExists=!__REPO__/data/state/off-{x}\n" in svc(x) and x in ops.BOT_UNITS and x in once and x in auto and "KillSignal=SIGINT" in svc(x)
        for f in ("install_units.sh", "autoupdate.sh"):
            assert f" {x} " in open(os.path.join(t.ROOT, "deploy", f)).read()
    assert "--config config/traps_ingame_live.toml --live" in svc(u) and "EnvironmentFile" in svc(u) and "--live" not in svc(p) and "EnvironmentFile" not in svc(p)
    assert ops.bot_paths(u) == ("data/journal-traps-ingame-live", "data/state/traps_ingame_live/risk.json", "live") and ops.bot_paths(p)[2] == "paper"
    lim = notify.limits(u)
    assert "лесенка из 3 заявок по 6–10$" in lim and "10000 заявок" in lim and "не больше 60$ (один обвал может добавить до 24$)" in lim and "−30$" in lim


def test_near_the_hourly_guard_the_bot_waits_and_is_not_stopped(tmp_path, monkeypatch):
    assert tb.HOT == 0.95
    monkeypatch.setattr(tb, "HOT", .5)

    async def go():
        _, b, ck, cl = two_bots(tmp_path, n=1)
        j, b.broker.lc.max_orders_hour, b.broker.mono = b.journal, 40, ck
        for m in b.M.values():
            m["start"], m["end"] = ck.t - 60, ck.t + 86000
        await settle(b, ck)
        assert len(b.broker.placed_t) == len(b.broker.orders) == 6 and not b._hot
        assert b.at_work() == {"0xc1"}                             # its price is asked every round
        for _ in range(6):                                         # the price jumps to and fro: pulled, placed again
            b.feed.set("0xc1", .01, .99)
            await settle(b, ck, n=3)
            b.feed.set("0xc1", .50, .52)
            await settle(b, ck, n=5)
        n = len(b.broker.placed_t)
        assert 20 <= n < 27 and b._hot and not b.broker.fatal and [e["on"] for e in j.of("trap_hot")] == [True] and not b.broker.orders and not b.at_work()
        ck.t += 3601                                               # an hour later they no longer count
        await settle(b, ck, n=5)
        assert not b._hot and len(b.broker.orders) == 6 and not b.broker.fatal and [e["on"] for e in j.of("trap_hot")] == [True, False]
    run(go())


def test_after_the_money_is_out_the_bids_come_back_with_room_for_a_whole_purchase(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=3)
        await settle(b, ck)
        assert b.again == pytest.approx(min(sum(u for _, u in b.rungs), .25 * b.c.max_positions_usd)) and b.again > 2.25
        have = b.c.max_positions_usd
        b.open_cost = lambda: have
        await settle(b, ck, n=2)
        assert b.why == "positions_full" and not bids(b)
        have = b.c.max_positions_usd - b.again + .5                # a little came back: not yet
        await settle(b, ck, n=2)
        assert b.why == "positions_full" and not bids(b)
        have = b.c.max_positions_usd - b.again - .5
        await settle(b, ck, n=8)
        assert not b.why and bids(b)
        have = b.c.max_positions_usd - 3                           # and they stay until the money is really out
        await settle(b, ck, n=2)
        assert not b.why and bids(b)
    run(go())


def test_a_kind_of_market_can_be_left_out_during_games_too(tmp_path):
    """"Will the match be completed": the price falls only on real news (reports/179)."""
    async def go():
        b, ck, j = make(tmp_path, n=3, skip_types=["tennis_completed_match"])
        b.M["0xc2"]["typ"] = "tennis_completed_match"
        b.rank()
        await settle(b, ck)
        assert {k[0] for k in b.order} == {"0xc1", "0xc3"} == {b.tok[o.token][0] for o in b.broker.orders.values()}
        b.M["0xc3"]["typ"] = "tennis_completed_match"
        b.rank()
        await settle(b, ck)
        assert {b.tok[o.token][0] for o in b.broker.orders.values()} == {"0xc1"}
    run(go())


def test_a_market_stays_in_the_list_until_a_million_was_traded():
    page = {"events": [game("nfl-a-b", ("games", "nfl"), start="2026-12-25T11:00:00Z", ms=[gm(i, start="2026-12-25 11:00:00+00", volumeNum=v) for i, v in enumerate((90_000, 400_000, 1_200_000), 1)])], "next_cursor": None}
    c = tb.load_config(LIVE, live_flag=True).traps
    assert [m["slug"] for m in T.fetch_ingame(lambda url, q: page, NOW, c.back_h, c.max_volume, c.tags, pause=0)] == ["m1", "m2"]



def test_a_quarter_of_the_dollars_where_the_exchange_does_not_hold_the_taker(tmp_path):
    """The NBA is the only sport without the second in which a taker's order waits (reports/185): our bid cannot leave in time there."""
    async def go():
        b, ck, j = make(tmp_path, n=3, rungs=[[.12, 4.0], [.06, 10.0], [.03, 10.0]], unheld=.25)
        b.M["0xc1"]["hold"], b.M["0xc2"]["hold"] = 0.0, 1.0                                          # the third one does not say it: the bots of the other markets do not know the word
        b.cfg.live.max_shares = 400
        await settle(b, ck)
        by = {c: sorted((round(o.price, 2), o.size) for o in b.broker.orders.values() if b.tok[o.token] == (c, 0)) for c in b.M}
        assert by["0xc2"] == by["0xc3"] == [(.03, 333), (.06, 166), (.12, 33)]
        assert by["0xc1"] == [(.03, 83), (.06, 41), (.12, 8)]
        b.c.unheld = 1.0
        assert b.lot(("0xc1", 0, 2), .03) == 333
        b.c.unheld = 0.0                                           # no bids at all there, also while the market stays in the list for the shares bought in it
        b.rank()
        await settle(b, ck)
        assert {b.tok[o.token][0] for o in b.broker.orders.values()} == {"0xc2", "0xc3"} and "0xc1" in b.M and not b.held(b.M["0xc1"])
    run(go())


def test_the_list_knows_how_long_the_exchange_holds_a_taker(tmp_path):
    ms = [gm(1, start="2026-12-25 11:00:00+00", secondsDelay=1), gm(2, start="2026-12-25 11:00:00+00", secondsDelay=0), gm(3, start="2026-12-25 11:00:00+00"), gm(4, start="2026-12-25 11:00:00+00", secondsDelay="x")]
    page = {"events": [game("nba-a-b", ("games", "nba"), start="2026-12-25T11:00:00Z", ms=ms)], "next_cursor": None}
    assert [m["hold"] for m in T.fetch_ingame(lambda url, q: page, NOW, 14.0, 1e6, ["games"], pause=0)] == [1.0, 0.0, 0.0, 0.0]
    live = tb.load_config(LIVE, live_flag=True).traps
    assert live.unheld == 1 and live.watch                         # the NBA too, since reports/201
    text = open(LIVE).read()
    for bad in ("0.05", "1.5", "-1"):
        p = tmp_path / "x.toml"
        p.write_text(re.sub(r"(?m)^unheld = [0-9.]+", f"unheld = {bad}", text))
        with pytest.raises(ValueError, match="unheld"):
            tb.load_config(str(p), live_flag=True)


def test_more_dollars_where_the_price_is_high(tmp_path):
    """A run through the book from 70 cents comes back far oftener than one from 35 (reports/186): the bids of such a side are bigger; when the price climbs there, a resting small bid makes room."""
    async def go():
        b, ck, j = make(tmp_path, n=2, rungs=[[.12, 4.0], [.06, 10.0], [.03, 10.0]], high=.5, high_x=2.0, at=(.45, .56))
        b.cfg.live.max_shares = 700
        b.feed.set("0xc2", .70, .72)                                                                # Down at 28 cents has room for the two cheap ones only
        size = lambda c, s: sorted((round(o.price, 2), o.size) for o in b.broker.orders.values() if b.tok[o.token] == (c, s))
        await settle(b, ck, n=6)
        assert size("0xc1", 0) == [(.03, 333), (.06, 166), (.12, 33)] == size("0xc1", 1)
        assert size("0xc2", 0) == [(.03, 666), (.06, 333), (.12, 66)] and size("0xc2", 1) == [(.03, 333), (.06, 166)]
        b.feed.set("0xc1", .51, .53)                                                                # just over the line: what rests stays
        await settle(b, ck, n=6)
        assert size("0xc1", 0) == [(.03, 333), (.06, 166), (.12, 33)]
        b.feed.set("0xc1", .53, .55)
        await settle(b, ck, n=8)
        assert size("0xc1", 0) == [(.03, 666), (.06, 333), (.12, 66)]
        b.feed.set("0xc1", .40, .42)                                                                # down again: they keep their size
        await settle(b, ck, n=6)
        assert size("0xc1", 0) == [(.03, 666), (.06, 333), (.12, 66)] and not j.of("trap_error")
    run(go())


def test_no_bid_under_a_cheap_side(tmp_path):
    """reports/193: what falls from 25 cents seldom comes back, so a side cheaper than `lo` has no bid at all; two cents of slack before one that rests is taken off."""
    async def go():
        b, ck, j = make(tmp_path, rungs=[[.06, 10.0], [.03, 8.0], [.02, 6.0]], lo=.40, pull_s=.6, at=(.39, .41))      # YES 0.39: 33 cents above the dearest bid, but too cheap; NO 0.59
        await settle(b, ck)
        assert prices(b) == [] and prices(b, "D") == [.06, .03, .02]
        assert {round(o.price, 2): o.size for o in b.broker.orders.values()} == {.06: 166, .03: 266, .02: 300}
        b.feed.set("0xc1", .40, .42)
        await settle(b, ck)
        assert prices(b) == [.06, .03, .02]
        b.feed.set("0xc1", .38, .40)
        await settle(b, ck)
        assert prices(b) == [.06, .03, .02] and not b.broker.stats["cancels"]
        b.feed.set("0xc1", .37, .39)
        await settle(b, ck)
        assert prices(b) == [] and prices(b, "D") == [.06, .03, .02]
        b.on_trade("0xc1", 0, "SELL", .01, 900, 0)
        assert not b.pos
        b.feed.set("0xc1", .70, .72)                               # now the other one is cheap
        await settle(b, ck, n=6)
        assert prices(b) == [.06, .03, .02] and prices(b, "D") == [] and not j.of("trap_error")
        b.rank()
        assert b.wants == 3 and {k[1] for k in b.order[:3]} == {0}  # places are counted for the side that can have bids only
    run(go())


def test_a_bid_stays_through_a_flicker_of_twelve_cents(tmp_path):
    """reports/198: the line is 40 cents. A bid goes in at 40 or more and stays down to 28; below that it goes at once, and comes back only at 40."""
    async def go():
        b, ck, j = make(tmp_path, at=(.41, .43), rungs=[[.06, 2.0], [.03, 2.0], [.02, 2.0]], lo=.40, slack=.12)
        await settle(b, ck, n=6)
        n = len(prices(b))
        assert n == 3 and b.lines() == [.28] and b.wants == 6      # three on each side: the other one is at 57 cents
        for v in (.36, .30, .285):
            b.feed.set("0xc1", v, v + .02)
            assert b.fallen("0xc1", 0, v, ck.t) == []
            b.rank()                                               # it keeps its place in the list too
            await settle(b, ck, n=4)
            assert len(prices(b)) == n and b.wants == 6, v
        gone = b.fallen("0xc1", 0, .27, ck.t)
        assert len(gone) == n
        for k in gone:
            b.sides[k].busy = False
        b.feed.set("0xc1", .27, .29)
        await settle(b, ck, n=6)
        assert prices(b) == []
        b.feed.set("0xc1", .36, .38)
        b.rank()
        await settle(b, ck, n=6)
        assert prices(b) == [] and b.wants == 3                    # 36 cents holds a bid, but does not bring a new one; only the other side needs places
        b.feed.set("0xc1", .40, .42)
        b.rank()
        await settle(b, ck, n=6)
        assert len(prices(b)) == n and b.wants == 6
    run(go())
    s = open(os.path.join(t.ROOT, "config", "traps_mid_live.toml")).read().replace("[traps]\n", "[traps]\nslack = 0.12\n", 1)
    (tmp_path / "x.toml").write_text(s)
    with pytest.raises(ValueError):
        tb.load_config(str(tmp_path / "x.toml"), live_flag=True)   # the middle ladder failed August with it


def test_the_watcher_knows_the_line_of_the_cheapest_side_allowed(tmp_path):
    c = tb.load_config(LIVE, live_flag=True)
    b = tb.Traps(c, J(), broker=tb.PaperTraps(c.live, journal=J(), clock=Clock()), clock=Clock(), get=None)
    assert b.watch.cmd[-3:] == ["pmbot.bot.watch", "p0.05", "0.28"] and [b.line(d) for d, _ in b.rungs] == [.40] * 3
    c.traps.lo, c.traps.slack = .10, .02
    b = tb.Traps(c, J(), broker=tb.PaperTraps(c.live, journal=J(), clock=Clock()), clock=Clock(), get=None)
    assert b.watch.cmd[-3:] == ["0.2", "0.21", "0.24"]                                          # without the limit: 20 cents above each bid, less the slack


def test_the_settings_of_the_bigger_bids(tmp_path):
    text = open(LIVE).read()
    def load(add, **kw):
        p, u = tmp_path / "x.toml", text
        for k, v in kw.items():
            u = re.sub(rf"(?m)^{k} = [0-9.]+", f"{k} = {v}", u)
        p.write_text(u.replace("\ngap = 0.20\n", f"\ngap = 0.20\n{add}\n"))
        return tb.load_config(str(p), live_flag=True).traps
    base = load("")
    for bad in ("high = 0.5", "high_x = 2.0", "high = 0.3\nhigh_x = 2.0", "high = 0.5\nhigh_x = 5.0", "high = 0.99\nhigh_x = 1.5"):
        with pytest.raises(ValueError, match="high"):
            load(bad)
    most = tb.CAPS["ingame"]["ladder_usd"] / sum(u for _, u in base.rungs)                          # the dollars of one market side are capped with the bigger bids counted in
    with pytest.raises(ValueError, match="dollars in one market side"):
        load(f"high = 0.5\nhigh_x = {most + .1:.2f}")


def test_after_a_score_the_exchange_lets_only_so_many_cancels_through_and_they_go_as_soon_as_it_does(tmp_path):
    """120 cancels at once, 80 more every second (docs.polymarket.com, "trading rate limits"), a request as a whole or not at all, and "try again" in whole seconds. 26 Dec 2026, 04:08:46 UTC, NFL and NBA: 234
    cancels within two seconds, two requests refused; all their bids stood a second longer, as long as the exchange holds a stranger's order."""
    class RateLimitError(Exception):
        retry_after = 1.0

        def __init__(self, n):
            super().__init__("Request to https://clob.polymarket.com/orders was rate limited")
            self.rate_limit = t.types.SimpleNamespace(remaining=n)

    async def go(urgent):
        b, ck, j = t.make(tmp_path / str(urgent), live=True, n=120)
        await steps(b, 100)
        cl, br = b.broker.client, b.broker
        ids, real, log = list(cl.open), cl.cancel_orders, []
        assert len(ids) == 240 and br.urgent is False and br.yields is True
        br.urgent, t0, z = urgent, time.monotonic(), {"n": 120.0, "t": time.monotonic()}

        async def cancel(order_ids):
            now = time.monotonic()
            z["n"], z["t"] = min(120.0, z["n"] + 80 * (now - z["t"])), now
            if len(order_ids) > z["n"]:
                raise RateLimitError(z["n"])
            z["n"] -= len(order_ids)
            log.append((now - t0, len(order_ids)))
            return await real(order_ids=order_ids)
        cl.cancel_orders = cancel
        await br.cancel(ids)
        assert not cl.open and not br.orders and sum(n for _, n in log) == 240
        return log
    log = run(go(True))
    assert max(n for _, n in log) == 20 and sum(n for s, n in log if s < 0.1) == 120 and log[-1][0] < 2.2                          # the last of 240 can go after 1.5 s; the old way: 3 s
    rest = [s for s, _ in log if s > 0.1]
    assert len(rest) == 6 and all(b - a < 0.6 for a, b in zip(rest, rest[1:]))


def test_the_pulls_of_the_waiting_bids_leave_room_for_those_during_games(tmp_path):
    """One signer has one allowance of cancels: "Ловушки" and "Ловушки: спорт" pull 50 at once, then 50 every 2.8 seconds (18 a second each); when they stop twice as many, and even then more than
    half of the 120 the exchange takes at once is free for a bot that goes on (reports/200)."""
    async def go(stopping):
        b, ck, j = t.make(tmp_path / str(stopping), live=True, n=120)
        await steps(b, 100)
        br, naps = b.broker, []

        async def nap(s):
            naps.append(s)
        br._sleep, br._stopping = nap, stopping
        await br.cancel(list(br.orders))
        assert not br.orders
        return naps
    assert run(go(False)) == [2.8] * 4 and run(go(True)) == [1.4] * 4


def test_the_status_tells_how_late_the_loop_was_and_how_long_a_pull_took(tmp_path):
    b, ck, j = make(tmp_path, n=1)
    assert b.spread(b.pulls) is None
    b.pulls.extend([0.1] * 98 + [0.5, 1.2])
    b.log_status()
    e = j.of("status")[-1]
    assert e["pull_ms"] == [100.0, 100.0, 1200.0, 1200.0] and e["loop_ms"] is None and not b.pulls


def test_the_end_of_a_game_does_not_hold_up_the_pulls_of_the_others(tmp_path):
    """26 Dec 2026, 04:43:46 - 04:44:38 UTC: a football game was over, the exchange took all bids of its markets off by itself. The bot cancelled each of them, asked two questions for every one that was gone, inside the
    cancel, and the pulls of the other game waited for a second. Now the wallet is asked later, once for a token, the newest first; the places stay busy until then."""
    async def go():
        b, ck, j = t.make(tmp_path, live=True, n=60)
        await steps(b, 60)
        br, cl, asked = b.broker, b.broker.client, []
        br.urgent, real = True, br.taker.balance_of
        assert len(cl.open) == 120

        async def balance(token):
            asked.append(token)
            return await real(token)
        br.taker.balance_of = balance
        over = {f"0xc{i}" for i in range(1, 51)}
        gone = [k for k, v in cl.open.items() if "0xc" + v["asset_id"][1:] in over]
        for k in gone:
            del cl.open[k]                                                     # the exchange took them off
        cancel = cl.cancel_orders

        async def not_found(order_ids):
            r = await cancel(order_ids=order_ids)
            r.not_canceled = {k: "order can't be found - already canceled or matched" for k in order_ids if k not in r.canceled}
            return r
        cl.cancel_orders, cl.calls[:] = not_found, []
        for c in b.M:
            b.feed.set(c, .02, .98)                                            # every price falls: all 120 bids must go
        b.step()
        while b._bg:
            await asyncio.sleep(0)
        assert not cl.open and not br.orders and not asked and not [x for x in cl.calls if x[0] == "get_order"]
        assert max(len(x[1]) for x in cl.calls if x[0] == "cancel") == 20 and len(br.late) == len(gone) == 100 and len(b.pulls) == 20
        busy = {k for k, x in b.sides.items() if x.busy}
        assert {k[0] for k in busy} == over and len(busy) == 100
        assert await br.look_late() == () and not asked                        # the account stream has a moment to tell a purchase itself
        ck.t += 2
        newest = next(reversed(br.unsure))
        oids = await br.look_late()
        assert asked == [newest] and len(oids) == 1 and len(br.late) == 99
        loop = asyncio.create_task(b.late_loop())
        for oid in oids:
            b._free(oid, b._waits.pop(oid))
        for _ in range(3):
            await asyncio.sleep(0.13)
        assert 3 <= len(asked) <= 5                                            # eight a second, not all at once
        b._stop = True
        await loop
        assert sum(x.busy for x in b.sides.values()) == len(br.late) == 100 - len(asked)
    run(go())


def test_a_purchase_the_stream_did_not_tell_is_found_in_the_wallet(tmp_path):
    async def go():
        b, ck, j = t.make(tmp_path, live=True, n=1, rungs=[[.20, 6.0], [.30, 6.0], [.40, 6.0]])
        br, cl = b.broker, b.broker.client
        br.MAX_PER_TOKEN = 3
        await steps(b, 6)
        yes = {o.price: k for k, o in br.orders.items() if o.token == "y1"}
        assert len(yes) == 3
        for k in yes.values():
            del cl.open[k]
        n = [br.orders[yes[q]].size for q in sorted(yes, reverse=True)]
        cl.shares["y1"] = n[0] + 20                                            # the whole first rung and a part of the second
        real, z = br.taker.balance_of, [1]

        async def balance(token):
            if z and z.pop():
                raise RuntimeError("Request to https://clob.polymarket.com/balance-allowance was rate limited")
            return await real(token)
        br.taker.balance_of = balance
        cancel = cl.cancel_orders

        async def not_found(order_ids):
            r = await cancel(order_ids=order_ids)
            r.not_canceled = {k: "order can't be found - already canceled or matched" for k in order_ids if k not in r.canceled}
            return r
        cl.cancel_orders = not_found
        await br.cancel(list(yes.values()), count=False)
        assert len(br.late) == 3 and not b.pos
        ck.t += 2
        assert await br.look_late() == () and len(br.late) == 3                # no answer is no answer: asked again two seconds later
        assert await br.look_late() == ()
        ck.t += 4
        assert await br.look_late() == () and not b.pos                       # 53 shares of which nobody told: perhaps a sale that has not left the wallet yet, so once more
        ck.t += 6
        assert await br.look_late() == set(yes.values()) and not br.late and not br.unsure
        assert b.pos["0xc1|0"]["n"] == n[0] + 20 and [(f["price"], f["size"]) for f in j.of("mm_exec")] == [(sorted(yes)[2], n[0]), (sorted(yes)[1], 20)]
    run(go())


def test_the_bids_nearest_to_the_top_are_pulled_first(tmp_path):
    async def go():
        b, ck, j = t.make(tmp_path, live=True, n=30)
        await steps(b, 40)
        b.broker.urgent, sent, real = True, [], b.broker.client.cancel_orders

        async def cancel(order_ids):
            sent.append(list(order_ids))
            return await real(order_ids=order_ids)
        b.broker.client.cancel_orders = cancel
        near = {f"0xc{i}" for i in range(21, 31)}
        for c in b.M:
            b.feed.set(c, *((.05, .95) if c in near else (.28, .72)))          # both sides of ten markets have hardly a bid above ours, the others still have one
        where = {x.oid: k[0] for k, x in b.sides.items()}
        b.step()
        while b._bg:
            await asyncio.sleep(0)
        assert [len(x) for x in sent] == [20, 20, 20] and {where[o] for o in sent[0]} == near and not b.broker.orders
    run(go())


def test_shares_of_the_other_bot_and_of_a_decided_game_are_no_purchase(tmp_path):
    """"Ловушки: спорт" holds 35 shares when the game begins, "во время игры" has bids on the same side. The game is over, the exchange takes the bids off, the wallet still shows the shares."""
    async def go():
        other = tmp_path / "games.json"
        other.write_text(json.dumps({"positions": {"0xc1|0": {"cid": "0xc1", "s": 0, "n": 35.0}, "0xc9|1": {"cid": "0xc9", "s": 1, "n": 9.0}}}))
        b, ck, j = t.make(tmp_path, live=True, n=2, neighbours=[str(other)])
        await steps(b, 6)
        br, cl = b.broker, b.broker.client
        assert br.others("y1") == 35 and br.others("n1") == 0
        cl.shares["y1"] = 35.0
        cancel = cl.cancel_orders

        async def not_found(order_ids):
            r = await cancel(order_ids=order_ids)
            r.not_canceled = {k: "order can't be found - already canceled or matched" for k in order_ids if k not in r.canceled}
            return r
        cl.cancel_orders = not_found

        async def over(tok):
            oid = next(k for k, o in br.orders.items() if o.token == tok)
            del cl.open[oid]
            await br.cancel([oid], count=False)
            ck.t += 2
            assert await br.look_late() == {oid}
        await over("y1")
        assert not b.pos and not j.of("mm_exec")
        os.utime(other, ns=(1, 1))                                             # sold meanwhile: the file is new
        other.write_text(json.dumps({"positions": {}}))
        assert br.others("y1") == 0
        # and our own purchase, closed by the result, stays in the wallet as well
        b.pos["0xc2|0"] = {"cid": "0xc2", "s": 0, "tok": "y2", "slug": "m2", "n": 41.0, "got": 0.0, "paid": 2.46, "t": ck.t, "price": .06, "bought": 41.0, "score": 0.0, "name": "Yes", "title": "?", "ask": None}
        cl.shares["y2"] = 41.0

        def get(url, q):
            b._stop = True
            return [{**t.gamma_market(2), "closed": True, "umaResolutionStatus": "resolved", "outcomePrices": '["0", "1"]'}]
        b._get = get
        await b.result_loop()
        assert not b.pos and br.decided["y2"] == 41 and b.lost == 1
        b._stop = False
        await over("y2")
        assert not b.pos and not j.of("mm_exec") and b.lost == 1
    run(go())


def test_one_bad_look_does_not_end_the_late_loop(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=1)
        n = [0]

        async def look():
            n[0] += 1
            if n[0] == 1:
                raise KeyError("x")
            b._stop = True
            return ()
        b.broker.look_late = look
        await b.late_loop()
        assert n[0] == 2 and [e["where"] for e in j.of("trap_error")] == ["late_loop"]
    run(go())


def test_both_sports_bots_know_of_each_other():
    c = {n: tb.load_config(os.path.join(t.ROOT, "config", f"traps_{n}_live.toml"), live_flag=True) for n in ("ingame", "games")}
    more = [f"data/state/{x}_live/risk.json" for x in ("traps_mid", "pairs", "traps_top")]     # "Ловушки: средние" (reports/195), "Пары" (194) and "Ловушки: верхние" (196) buy and sell in the same markets
    assert c["ingame"].traps.neighbours == [c["games"].state_file, *more] and c["games"].traps.neighbours == [c["ingame"].state_file, *more]


def test_the_bids_during_games_come_first_for_the_money(tmp_path):
    """The wallet holds 219 dollars, the reserve of the other two "Ловушки" is 120: what they have bought may not stop the bot of the games, which stops at 60."""
    c = {n: tb.load_config(os.path.join(t.ROOT, "config", f), live_flag=True) for n, f in (("ingame", "traps_ingame_live.toml"), ("games", "traps_games_live.toml"), ("quiet", "traps_live.toml"))}
    assert c["ingame"].live.reserve_usd == 60 and c["games"].live.reserve_usd == c["quiet"].live.reserve_usd == 120

    async def go():
        b, ck, j = t.make(tmp_path, live=True, n=3)
        br, low = b.broker, b.cfg.live.reserve_usd
        await steps(b, 8)
        n = len(br.client.open)
        assert n and b.why == ""
        for usd, why in ((low - .5, "low_balance"), (low + .5, "low_balance"), (low + b.again - .5, "low_balance"), (low + b.again + .5, ""), (low + .5, ""), (low - .5, "low_balance")):
            br.balance_usd = usd
            ck.t += 5
            await steps(b, 8)
            assert b.why == why and len(br.client.open) == (0 if why else n), usd
        assert [e["why"] for e in j.of("trap_gate")] == ["low_balance", "", "low_balance"]          # it does not take off and put back its bids at every cent
        br.fatal = "HTTP 401"
        ck.t += 5
        await steps(b, 2)
        assert b.why == "broker_fatal"
    run(go())


def test_a_bot_with_purchases_starts_whatever_the_wallet_holds(tmp_path):
    async def go():
        for held, usd, ok in ((False, 60 + 10, False), (False, 60 + 20, True), (True, 5, True)):
            b, ck, j = t.make(tmp_path, live=True, n=1)
            cfg = tb.load_config(LIVE, live_flag=True)
            br = b.broker = tb.TrapBroker(cfg.live, max_bids=300, need_usd=60, journal=j, client=t.Client(usd), geoblock_get=t.OK_GEO, env=t.ENV)
            br._user_stream = br._upkeep_loop = lambda: asyncio.sleep(0)
            b.again = 15.0
            b.pos = {"0xc1|0": {"cid": "0xc1", "s": 0, "n": 41.0, "price": .06}} if held else {}
            started = []

            async def cut(tokens):
                started.append(1)
                raise KeyboardInterrupt
            br.clear_leftovers = cut
            with pytest.raises(KeyboardInterrupt if ok else tb.LiveGateError):
                await b.run()
            assert len(started) == ok
    run(go())


def test_the_round_over_all_places_goes_in_parts(tmp_path):
    """26 Dec 2026, 13:11 UTC, 1 496 markets: all places at one go every five seconds kept the loop for up to half a second, and every bid that had to go waited for it (reports/203)."""
    async def go():
        b, ck, j = make(tmp_path, n=30)
        n, seen = len(b.sides), []
        assert n >= 300
        while not seen or b._round:
            x = b.part()
            assert len(x) <= n // tb.PARTS + 1
            seen += x
        assert sorted(seen) == sorted(b.sides)                     # each place once in a round, none is forgotten
        b.M["0xnew"] = dict(b.M["0xc1"], cid="0xnew", tok=["new1", "new2"])
        b.feed.set("0xnew", .50, .52)
        b.rank()
        assert {k for _ in range(tb.PARTS + 1) for k in b.part()} >= {k for k in b.sides if k[0] == "0xnew"}      # the next round knows the new ones
    run(go())


def test_a_place_that_nobody_touched_is_looked_at_within_five_seconds(tmp_path):
    """The renewal of an old bid and an order the exchange has removed without a word: found by the round, not by a change of the price."""
    async def go():
        b, ck, j = make(tmp_path, n=3)
        await settle(b, ck)
        oid = next(iter(b.broker.orders))
        k = next(k for k, x in b.sides.items() if x.oid == oid)
        b.broker._drop(oid)
        b.dirty.clear()
        for _ in range(tb.PARTS):
            b.dirty.update(b.part())
            b.step()
        assert b.sides[k].oid != oid and k in b.todo
    run(go())


class Told:
    """The bot's half of the process that follows the stream."""
    def __init__(self):
        self.told, self.n = set(), 0

    def want(self, ids):
        self.told, self.n = set(ids), self.n + 1


def test_the_process_beside_the_bot_hears_the_whole_list_every_five_seconds_and_a_new_bid_at_once(tmp_path, monkeypatch):
    monkeypatch.setattr(tb, "WATCHED", 4)
    async def go():
        b, ck, j = make(tmp_path, n=6)
        b.watch, now = Told(), ck()
        b.tell_watch(now)
        assert b.watch.n == 1 and len(b.watch.told) == 4           # nothing rests yet: the best four of the list
        b.tell_watch(now + 1)
        assert b.watch.n == 1                                      # nothing new
        far = next(c for c in b.M if c not in b.watch.told)
        b.sides[(far, 0)].nx = .06                                 # an order on its way where nobody looks yet
        b.tell_watch(now + 2)
        assert b.watch.n == 2 and far in b.watch.told
        b.tell_watch(now + 6)
        assert b.watch.n == 2
        b.tell_watch(now + 7.1)
        assert b.watch.n == 3                                      # five seconds after the last time
    run(go())


def test_a_bot_that_its_losses_have_stopped_follows_only_its_purchases(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=6)
        b.watch, now = Told(), ck()
        b.pos["x"] = {"cid": "0xc2", "s": 0, "tok": b.M["0xc2"]["tok"][0], "n": 5.0, "price": .06, "ev": "g1", "t": now}
        b.tell_watch(now)
        assert len(b.watch.told) == 6
        b.why = "test_stopped"
        b.tell_watch(now + 61)                                     # a minute after its last bid
        assert b.watch.told == {"0xc2"}
        b.why = None
        b.tell_watch(now + 70)
        assert len(b.watch.told) == 6
    run(go())
