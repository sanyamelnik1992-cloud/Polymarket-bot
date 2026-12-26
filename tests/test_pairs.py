""" "Пары" (pmbot/bot/pairs.py, reports/194): a bid on each outcome a little under the best one, one lot a market, the way out at the best ask, everything off within the exchange's second."""
import asyncio
import collections
import json
import os
import re

import pytest

import test_traps as t
from pmbot import notify, ops
from pmbot.bot import pairs as pb
from pmbot.bot import traps as tb
from test_maker_live import ENV, OK_GEO, WALLET, J, trade

PAPER, LIVE = (os.path.join(t.ROOT, "config", f) for f in ("pairs.toml", "pairs_live.toml"))
NOW, run = t.NOW, t.run


class Feed(pb.LevelFeed):
    """The real one without a line: books are put in by hand."""

    def __init__(self, bot):
        super().__init__(bot.look, bot.on_trade)
        self.silent = self.late = 0.0

    def want(self, ids):
        self.ids = dict(ids)
        self.tok = {x: (i, s) for i, tk in ids.items() for s, x in enumerate(tk)}

    def age(self):
        return self.silent

    def lag(self):
        return self.late

    def set(self, cid, bids, asks):
        self.book[cid] = ({pb.mill(p): float(n) for p, n in bids}, {pb.mill(p): float(n) for p, n in asks})
        self.on_book(cid)


def market(i, **kw):
    m = tb.T.market_of(t.gamma_market(i), {"slug": f"e{i}", "volume": 50000}, ())
    return {**m, "start": NOW - 1800, "end": NOW + 86400, "typ": "totals", "fam": "soccer", "ev": f"g{i}", "hold": 1.0, "vol": 5000.0, **kw}


def make(tmp_path, live=False, n=1, client=None, clock=None, **kw):
    """A bot with n markets, the books 0.50 (100) / 0.52 (100) and a level behind each, quiet for a while."""
    cfg = pb.load_config(LIVE if live else PAPER, live_flag=live)
    for k, v in {"gap_s": 0.0, "neighbours": [], **kw}.items():
        setattr(cfg.pairs, k, v)
    cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j")
    ck, j = clock or t.Clock(), J()
    if live:
        br = pb.PairBroker(cfg.live, max_bids=500, need_usd=10, per_token=2, journal=j, client=client or t.Client(), geoblock_get=OK_GEO, env=ENV, clock=ck)
        br.stream_ok, br.hb_ok_at, br.balance_usd, br.wallet = True, float("inf"), 300.0, WALLET.lower()
        br.taker = t.Taker(br.client)
    else:
        br = pb.PaperPairs(cfg.live, journal=j, delay_s=0, clock=ck)
    b = pb.Pairs(cfg, j, broker=br, clock=ck, get=None)
    b.feed = Feed(b)
    b.sellable = True
    b.M = {f"0xc{i}": market(i) for i in range(1, n + 1)}
    b.tok = {x: (c, s) for c, m in b.M.items() for s, x in enumerate(m["tok"])}
    b.choose(ck.t)
    for c in b.M:
        b.feed.set(c, [(.50, 100), (.49, 200), (.48, 300)], [(.52, 100), (.53, 200), (.54, 300)])
    ck.t += 10
    return b, ck, j


async def steps(b, n=4):
    for _ in range(n):
        b.dirty |= set(b.sl)
        b.step()
        while b._bg:
            await asyncio.sleep(0)


def orders(b):
    """{(what, side): price} of what rests."""
    return {("sale" if k in b.broker.sells else "bid", o.side): round(o.price, 2) for k, o in b.broker.orders.items()}


def oid(b, what, side):
    return next(k for k, o in b.broker.orders.items() if (k in b.broker.sells) == (what == "sale") and o.side == side)


def hit(b, what, side, n=None, i=1):
    """The exchange: somebody took our order."""
    k = oid(b, what, side)
    o = b.broker.orders[k]
    n = n or o.remaining
    if n >= o.remaining - 1e-9:
        b.broker.client.open.pop(k)
    b.broker.handle_trade(trade(f"t{b.broker.stats['fills']}-{k}", "MATCHED", (k, n, o.price, WALLET, o.token)))


# ------------------------------------------------------------------------------------------------ the rule
def test_a_bid_on_each_outcome_a_cent_under_the_best_one(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)
        await steps(b)
        assert orders(b) == {("bid", "U"): .49, ("bid", "D"): .47}            # best bids 0.50 and 1 - 0.52 = 0.48; the middles 0.51 and 0.49 are 2 cents away
        assert all(o.size == 10 for o in b.broker.orders.values())
        b.feed.set("0xc1", [(.51, 100)], [(.52, 100)])                        # one cent apart: 1.5 cents under the middle counts
        await steps(b)
        assert orders(b) == {("bid", "U"): .49, ("bid", "D"): .47}            # 2 cents under the best one: inside the band, stays
        ck.t += 60
        b.feed.set("0xc1", [(.55, 100)], [(.56, 100)])                        # the price has gone up: the NO bid (best 0.44) is pulled at once, the YES bid is raised when it has lasted
        await steps(b)
        assert orders(b) == {("bid", "U"): .49}
        ck.t += b.c.calm_s + .1
        await steps(b)
        assert orders(b)[("bid", "U")] == .54 and ("bid", "D") not in orders(b)
        ck.t += b.c.settle_s
        await steps(b)
        assert orders(b) == {("bid", "U"): .54, ("bid", "D"): .43}
    run(go())


def test_no_bid_where_the_rule_wants_none(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)

        async def seen(bids, asks, **kw):
            b.M["0xc1"].update(kw)
            b.feed.set("0xc1", bids, asks)
            ck.t += 30
            await steps(b)
            return orders(b)
        assert await seen([(.45, 9)], [(.60, 9)]) == {}                        # too far apart
        assert await seen([], [(.60, 9)]) == {}                                # one side is empty
        assert await seen([(.14, 9)], [(.16, 9)]) == {("bid", "D"): .83}       # 13 cents: under `lo`, the bids of the other bot are down there
        assert await seen([(.50, 9)], [(.52, 9)], start=ck.t + 20) == {}       # the game has not begun a minute ago
        assert await seen([(.50, 9)], [(.52, 9)], start=ck.t - 3 * 3600) == {}
        assert len(await seen([(.50, 9)], [(.52, 9)], start=ck.t - 1800)) == 2
        for bad in ({"fam": "nba"}, {"hold": 0.0}, {"vol": 5.0}, {"min": 15.0}):
            b.M["0xc1"] = market(1, **bad)
            b.choose(ck.t)
            await steps(b)
            assert orders(b) == {} and not b.order
    run(go())


def test_the_best_ones_of_each_game_are_chosen(tmp_path):
    b, ck, j = make(tmp_path, n=9, max_markets=5, max_event=2)
    b._chosen = frozenset()
    for i in range(1, 10):
        b.M[f"0xc{i}"].update(ev="g1" if i <= 4 else "g2" if i <= 7 else f"g{i}", vol=1000.0 * i)
    b.choose(ck.t)
    assert b.order == ["0xc9", "0xc8", "0xc7", "0xc6", "0xc4"] and set(b.sl) == set(b.order) == set(b.feed.ids)
    for i, vol in ((1, 100.0), (2, 100.0), (3, 1400.0), (4, 900.0)):
        b.M[f"0xc{i}"]["vol"] = vol
    b.choose(ck.t)
    assert "0xc4" in b.order and "0xc3" not in b.order                                       # not enough to push out one that is in
    b.M["0xc3"]["vol"] = 1600.0
    b.choose(ck.t)
    assert "0xc3" in b.order and "0xc4" not in b.order
    b.M["0xc1"].update(typ="first_half_totals", vol=600.0)
    b.c.weights = {"first_half_totals": 3.0}                                                 # a kind of market that earns more a share
    b.choose(ck.t)
    assert "0xc1" in b.order and "0xc3" not in b.order


def test_bought_on_one_side_the_other_bid_goes_and_the_shares_are_offered_at_the_best_ask(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True)
        await steps(b)
        assert orders(b) == {("bid", "U"): .49, ("bid", "D"): .47}
        hit(b, "bid", "U")
        await steps(b)
        assert orders(b) == {} and b.pos["0xc1|0"]["n"] == 10 and b.open_cost() == pytest.approx(4.9)          # the purchase needs some seconds on chain
        ck.t += b.c.sale_s + .1
        await steps(b)
        assert orders(b) == {("sale", "U"): .52}
        sent = [c[1] for c in b.broker.client.calls if c[0] == "place"][-1]
        assert sent["side"] == "SELL" and sent["asset_id"] == "y1" and sent["size"] == "10.00" and sent["post_only"]
        hit(b, "sale", "U")
        s = j.of("settle")[0]
        assert not b.pos and s["pnl"] == pytest.approx(.30) and s["how"] == "sale" and b.realized == pytest.approx(.30) and (b.bets, b.lost) == (1, 0)
        ck.t += b.c.settle_s
        await steps(b)
        assert orders(b) == {("bid", "U"): .49, ("bid", "D"): .47}             # and again
        assert json.load(open(b.cfg.state_file))["positions"] == {}
    run(go())


def test_the_sale_follows_the_others(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True)
        await steps(b)
        hit(b, "bid", "D")                                                    # NO at 0.47; its best ask is 1 - 0.50
        ck.t += b.c.sale_s + .1
        await steps(b)
        assert orders(b) == {("sale", "D"): .50}
        ck.t += 1
        b.feed.set("0xc1", [(.51, 50), (.50, 110)], [(.52, 100)])              # somebody asks 0.49 for NO, our ten shares stand in the level at 0.50
        await steps(b)
        assert orders(b) == {("sale", "D"): .50}                               # maybe only for a moment
        ck.t += b.c.follow_s + .1
        await steps(b)
        assert orders(b) == {("sale", "D"): .49}
        ck.t += 1
        b.feed.set("0xc1", [(.51, 10), (.48, 100)], [(.52, 100)])              # all the others have left, what stands at 0.49 is ours alone: the price of NO is going up
        await steps(b)
        assert orders(b) == {("sale", "D"): .52}
    run(go())


def test_our_own_orders_are_not_the_market(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True)
        await steps(b)
        b.feed.set("0xc1", [(.49, 10), (.45, 50)], [(.52, 100), (.53, 10)])    # everybody at 0.50 and at 0.49 has gone, only our own bid is left there
        assert b.top["0xc1"] == (.45, .52)
        await steps(b)
        assert ("bid", "U") not in orders(b)
        paper, _, _ = make(tmp_path / "p")
        await steps(paper)
        paper.feed.set("0xc1", [(.49, 10), (.45, 50)], [(.52, 100)])
        assert paper.top["0xc1"][0] == .49                                    # on paper our orders are not in the book
    run(go())


def test_a_fall_pulls_the_bid_within_the_same_message(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True)
        await steps(b)
        k = oid(b, "bid", "U")
        b.feed.set("0xc1", [(.49, 10), (.48, 300)], [(.52, 100)])
        assert b.sl["0xc1"][0].busy                                            # no waiting for the next pass
        while b._bg:
            await asyncio.sleep(0)
        assert ("cancel", (k,)) in b.broker.client.calls and ("bid", "U") not in orders(b)
        await steps(b)
        assert ("bid", "U") not in orders(b)                                   # the side has to stand still first
        ck.t += b.c.settle_s + .1
        await steps(b)
        assert orders(b)[("bid", "U")] == .47
    run(go())


def test_half_a_purchase_waits_for_the_rest_then_goes_to_the_bids(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True)
        await steps(b)
        hit(b, "bid", "U", 3)
        await steps(b)
        assert orders(b) == {("bid", "U"): .49}                                # three shares cannot be offered: the exchange takes five and more
        ck.t += b.c.part_s + 1
        await steps(b)
        assert orders(b) == {}
        b.broker.client.shares["y1"] = 3.0
        await b.tend(b.pos["0xc1|0"])
        assert [(x[0], x[2]) for x in b.broker.taker.sales] == [("y1", 3)] and not b.pos
        b2, ck, j = make(tmp_path / "2", live=True)
        await steps(b2)
        hit(b2, "bid", "U", 6)                                                 # six can: the bid goes, they are offered
        ck.t += b2.c.sale_s + .1
        await steps(b2)
        assert orders(b2) == {("sale", "U"): .52} and b2.broker.orders[oid(b2, "sale", "U")].size == 6
    run(go())


def test_the_money_ends_the_bids_and_the_test(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=12, max_event_positions=6)
        await steps(b, 8)
        for i in range(1, 10):
            k = next((k for k, o in b.broker.orders.items() if o.key == f"m{i}" and o.side == "U" and k not in b.broker.sells), None)
            if k is None:
                break
            o = b.broker.orders[k]
            b.broker.client.open.pop(k)
            b.broker.handle_trade(trade(f"t{i}", "MATCHED", (k, 10, o.price, WALLET, o.token)))
            await steps(b, 1)
        assert b.why == "positions_full" and 35 <= b.open_cost() <= 40 and not [k for k in orders(b) if k[0] == "bid"]
        ck.t += b.c.sale_s
        await steps(b, 8)
        assert [k[0] for k in orders(b)] == ["sale"]                           # what was bought is offered all the same
        p = next(iter(b.pos.values()))
        p["paid"] += 20
        b.sold(p, p["n"], .50, 0.0, "sale")
        assert b.stopped and len(j.of("kill")) == 1
        await steps(b, 4)
        assert b.why == "test_stopped" and not [k for k in orders(b) if k[0] == "bid"] and orders(b)
    run(go())


@pytest.mark.parametrize("what", ["kill_file", "feed_silent", "feed_late", "low_balance"])
def test_something_is_wrong(tmp_path, what):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=2)
        await steps(b)
        hit(b, "bid", "U")
        ck.t += b.c.sale_s + .1
        await steps(b)
        assert len(orders(b)) == 3 or ("sale", "U") in orders(b)
        if what == "kill_file":
            open(b.cfg.kill_file, "w").close()
        elif what == "low_balance":
            b.broker.balance_usd = 119.0
        else:
            b.feed.silent, b.feed.late = (99.0, 0.0) if what == "feed_silent" else (0.0, 3.0)
        ck.t += 1
        await steps(b)
        left = orders(b)
        assert b.why == what and not [k for k in left if k[0] == "bid"]
        assert bool(left) == (what in ("kill_file", "low_balance"))            # blind, a sale has no price either
        if what == "low_balance":
            b.broker.balance_usd = 125.0
            await steps(b)
            assert b.why == what                                               # not for the next dollar
            b.broker.balance_usd = 131.0
            await steps(b)
            assert b.why == ""
    run(go())


def test_the_result_closes_what_was_not_sold_and_the_neighbour_hears_of_it(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True)
        await steps(b)
        hit(b, "bid", "U")
        ck.t += 700
        b._get = lambda url, q: [{"closed": True, "outcomePrices": '["1", "0"]', "umaResolutionStatus": "resolved"}]
        task = asyncio.create_task(b.result_loop())
        for _ in range(200):
            await asyncio.sleep(.01)
            if not b.pos:
                break
        b._stop = True
        await task
        assert not b.pos and b.realized == pytest.approx(10 - 4.9) and j.of("settle")[0]["how"] == "result"
        assert b.over["0xc1|0"][0] == 10 and b.shares_held("y1") == 10         # they lie in the wallet until the exchange pays
        g = tb.load_config(os.path.join(t.ROOT, "config", "traps_ingame_live.toml"), live_flag=True)
        g.traps.neighbours, g.state_file = [b.cfg.state_file], str(tmp_path / "g.json")
        x = tb.Traps(g, J(), broker=tb.TrapBroker(g.live, journal=J(), client=t.Client(), geoblock_get=OK_GEO, env=ENV, clock=ck), clock=ck, get=None, feed=object())
        x.tok = {"y1": ("0xc1", 0), "n1": ("0xc1", 1)}
        assert x.shares_of_others("y1") == 10 and x.shares_of_others("n1") == 0
    run(go())


def test_neither_bot_takes_the_orders_of_the_other(tmp_path):
    """All quote the same token: "Ловушки: во время игры" at 6, 3 and 2 cents, "Ловушки: средние" at 20 and 12, "Пары" above them."""
    c = pb.load_config(LIVE, live_flag=True)
    g = tb.load_config(os.path.join(t.ROOT, "config", "traps_ingame_live.toml"), live_flag=True)
    m = tb.load_config(os.path.join(t.ROOT, "config", "traps_mid_live.toml"), live_flag=True)
    assert c.pairs.foreign == [q for x in (m, g) for q, _ in x.traps.rungs] and all(c.state_file in x.traps.neighbours and x.state_file in c.pairs.neighbours for x in (g, m))
    b, ck, j = make(tmp_path, live=True)
    b.broker.tokens = {"y1": ("m1", "U", tb.FAR_END)}
    assert [b.broker.adopts("y1", p) for p in (.06, .03, .02, .49)] == [False, False, False, True]
    b.M["0xc1"]["start"] = ck.t + 60                                           # before the game "Ловушки: спорт" bids there, at any price
    assert not b.broker.adopts("y1", .49)
    b.M["0xc1"]["start"] = NOW - 1800
    x = tb.Traps(g, J(), broker=tb.TrapBroker(g.live, journal=J(), client=t.Client(), geoblock_get=OK_GEO, env=ENV, clock=ck), clock=ck, get=None, feed=object())
    assert [x.broker.at_rung(p) for p in (.06, .03, .02, .49, .52)] == [True, True, True, False, False]
    assert b.ask_at.__self__.clean(.06) is False and b.clean(.13)

    async def go():                                                            # an order without an answer: only ours is swept
        cl = b.broker.client
        cl.open = {"a": {"asset_id": "y1", "price": .06}, "b": {"asset_id": "y1", "price": .49}, "c": {"asset_id": "n1", "price": .30}}
        cl.list_open_orders = lambda asset_id=None, market=None: t.Pager([type("O", (), {"id": k, **v})() for k, v in cl.open.items() if v["asset_id"] == asset_id])
        b.broker.suspect, b.broker.markets = {"y1"}, {"y1": "0xc1"}
        await b.broker.resolve_suspect()
        assert set(cl.open) == {"a", "c"} and b.broker.suspect == {"y1"}
        await b.broker.resolve_suspect()
        assert not b.broker.suspect
    run(go())


# ------------------------------------------------------------------------------------------------ paper: what a real trade would have given us
def test_on_paper_an_order_waits_its_turn(tmp_path):
    async def go():
        b, ck, j = make(tmp_path)
        await steps(b)
        assert orders(b) == {("bid", "U"): .49, ("bid", "D"): .47}
        b.on_trade("0xc1", 0, "SELL", .49, 150, 0)                             # 200 shares stand there before us
        assert not b.pos
        b.on_trade("0xc1", 0, "SELL", .49, 54, 0)
        assert b.pos["0xc1|0"]["n"] == 4
        b.on_trade("0xc1", 1, "BUY", .52, 3, 0)                                # NO bought at 0.52 = YES sold at 0.48: past our price
        assert b.pos["0xc1|0"]["n"] == 7
        await steps(b)
        assert ("bid", "D") not in orders(b)
        ck.t += b.c.sale_s + .1
        await steps(b)
        assert orders(b) == {("sale", "U"): .52}
        b.on_trade("0xc1", 0, "BUY", .52, 100, 0)
        assert b.pos
        b.on_trade("0xc1", 0, "BUY", .53, 100, 0)
        assert not b.pos and b.realized == pytest.approx(7 * .03)
    run(go())


# ------------------------------------------------------------------------------------------------ the books
def test_the_book_is_kept_level_by_level():
    async def go():
        seen, trades = [], []
        f = pb.LevelFeed(seen.append, lambda *a: trades.append(a), mono=lambda: f.t)
        f.t = 100.0
        f.want({"m": ("1", "2")})
        ch = lambda ts, *x: json.dumps({"market": "0x", "timestamp": str(ts), "event_type": "price_change",  # noqa: E731
                                        "price_changes": [{"asset_id": a, "price": p, "size": z, "side": s, "best_bid": "0", "best_ask": "1"} for a, p, z, s in x]})
        f.message(ch(1000, ("1", "0.4", "5", "BUY")))
        assert "m" not in f.book                                               # not before the whole book is known

        def levels(toks):
            f.message(ch(3000, ("1", "0.41", "7", "BUY"), ("2", "0.59", "7", "SELL")))      # the stream speaks while the answer is on its way
            f.message(ch(1500, ("1", "0.40", "1", "BUY")))                      # older than the answer
            return [("1", 2000, {400: 50.0, 390: 9.0}, {430: 8.0})]
        f._levels = levels
        await f.snapshot()
        assert f.book["m"] == ({400: 50.0, 390: 9.0, 410: 7.0}, {430: 8.0}) and seen == ["m"]
        f.message(ch(4000, ("1", "0.41", "0", "BUY"), ("1", "0.44", "3", "SELL")))
        assert f.book["m"] == ({400: 50.0, 390: 9.0}, {430: 8.0, 440: 3.0})
        f.message(json.dumps([{"event_type": "book", "asset_id": "1", "bids": [{"price": "0.3", "size": "2"}], "asks": []}]))
        f.message(json.dumps({"event_type": "last_trade_price", "asset_id": "2", "side": "SELL", "price": "0.4", "size": "7", "timestamp": "5"}))
        f.message("PONG")
        assert f.book["m"] == ({300: 2.0}, {}) and trades == [("m", 1, "SELL", .4, 7.0, 5)]
        f.want({})
        assert not f.book and not f.hist
    run(go())


# ------------------------------------------------------------------------------------------------ the limits, the unit
def test_the_limits_of_the_live_config(tmp_path):
    c = pb.load_config(LIVE, live_flag=True)
    assert (c.pairs.shares, c.pairs.max_positions_usd, c.pairs.test_stop, c.live.reserve_usd, c.mode) == (10, 40, 15, 120, "live")
    text = open(LIVE).read()

    def bad(a, b_, why):
        assert text.count(a) == 1, a
        f = tmp_path / "x.toml"
        f.write_text(text.replace(a, b_))
        with pytest.raises(ValueError, match=why):
            pb.load_config(str(f), live_flag=True)
    bad("shares = 10\nmax_markets", "shares = 20\nmax_markets", "shares")
    bad("max_positions_usd = 40.0", "max_positions_usd = 80.0", "max_positions_usd")
    bad("test_stop = 15.0", "test_stop = 30.0", "test_stop")
    bad("reserve_usd = 120.0", "reserve_usd = 60.0", "reserve_usd")
    bad("foreign = [0.20, 0.12, 0.06, 0.03, 0.02]", "foreign = [0.21]", "lo")
    bad("max_markets = 100", 'max_markets = 100\nskip_sports = ["tennis"]', "NBA")
    bad("max_markets = 100", "max_markets = 100\nnonsense = 1", "nonsense")
    bad("max_markets = 100", "max_markets = 200", "max_markets")
    bad("totals = 1.2", "totals = 0", "weights")
    with pytest.raises(ValueError):
        pb.load_config(LIVE)
    with pytest.raises(ValueError):
        pb.load_config(PAPER, live_flag=True)
    assert set(pb.CAPS) <= {f.name for f in pb.fields(pb.PairCfg)}


def test_the_unit_is_known_everywhere():
    u = "pmbot-pairs-live"
    s = open(os.path.join(t.ROOT, "deploy", u + ".service")).read()
    assert "run_pairs.py --config config/pairs_live.toml --live" in s and f"off-{u}" in s and "KillSignal=SIGINT" in s
    assert ops.bot_paths(u) == ("data/journal-pairs-live", "data/state/pairs_live/risk.json", "live") and u in ops.BOT_UNITS
    assert "сделок 7 (+4/−3)" in notify.quiet_summary(u, {"n": 7, "won": 4, "pnl": .5}, {"n": 9, "won": 5, "pnl": .7})
    assert "10 акций" in notify.limits(u) and "15$" in notify.limits(u) and u in notify.QUIET_SETTLES
    inst = open(os.path.join(t.ROOT, "deploy", "install_units.sh")).read()
    assert u in open(os.path.join(t.ROOT, "deploy", "autoupdate.sh")).read() and u in re.search(r'^AUTOSTART="(.*)"', inst, re.M).group(1)


def test_run_starts_and_stops_clean(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True)
        b.broker.start = lambda: asyncio.sleep(0)
        b.broker.clear_leftovers = lambda toks: asyncio.sleep(0)

        async def nothing():
            while not b._stop:
                await asyncio.sleep(.01)
        b.feed.run = b.universe_loop = b.result_loop = nothing
        task = asyncio.create_task(b.run())
        for _ in range(100):
            await asyncio.sleep(.02)
            if len(b.broker.orders) == 2:
                break
        assert len(b.broker.client.open) == 2
        b._stop = True
        await task
        assert not b.broker.client.open and j.of("stopped") and collections.Counter(k for k, _ in j.rows)["trap_error"] == 0 if hasattr(j, "rows") else not b.broker.client.open
    run(go())
