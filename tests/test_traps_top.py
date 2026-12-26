"""What was bought during a game is offered at the best price of the other sellers (`offer`), and the third ladder at 60 to 30 cents (role = "top"): reports/196."""
import json
import os
import re

import pytest

import test_traps as t
import test_traps_ingame as g
from pmbot import notify, ops
from pmbot import traps as T
from pmbot.bot import traps as tb
from test_traps import NOW, Clock, Feed, J, gm, run, steps

LIVE = os.path.join(t.ROOT, "config", "traps_top_live.toml")
TOP, MID, INGAME, GAMES, PAIRS = (f"data/state/{x}/risk.json" for x in ("traps_top_live", "traps_mid_live", "traps_ingame_live", "traps_games_live", "pairs_live"))


def book(asks=(), bids=()):
    return {"asks": [{"price": str(q), "size": str(n)} for q, n in asks], "bids": [{"price": str(q), "size": str(n)} for q, n in bids]}


def bots(tmp_path, names=("mid", "top"), n=1, at=(.80, .82), fam="tennis"):
    """Bots of one wallet on the same games in play -> (them, clock, exchange, the public book by token)."""
    ck, cl, out, books, own = Clock(), t.Client(), [], {}, {}
    for x in names:
        own[f"data/state/traps_{x}_live/risk.json"] = str(tmp_path / x / "risk.json")
    for x in names:
        cfg = tb.load_config(os.path.join(t.ROOT, "config", f"traps_{x}_live.toml"), live_flag=True)
        cfg.state_file, cfg.kill_file, cfg.journal_dir = own[cfg.state_file], str(tmp_path / "STOP"), str(tmp_path / "j")
        cfg.traps.neighbours, cfg.traps.yields_to = [own[f] for f in cfg.traps.neighbours if f in own], str(tmp_path / "ingame" / "wants.json")
        j = J()
        b = tb.Traps(cfg, j, broker=g.real_broker(cfg, cl, ck, j), clock=ck, get=lambda url, q: books[q["token_id"]], feed=object())
        b.feed, b.watch = Feed(b), None
        for k in range(1, n + 1):
            m = T.market_of(gm(k, endDate="2026-12-25T18:00:00Z"), {"slug": f"e{k}", "volume": 900}, [])
            b.M[f"0xc{k}"] = {**m, "start": NOW - 600, "end": NOW + 86400, "typ": "moneyline", "fam": fam, "ev": f"g{k}"}
        b.tok = {x: (c, s) for c, m in b.M.items() for s, x in enumerate(m["tok"])}
        for c in b.M:
            b.feed.set(c, *at)
        b.rank()
        out.append(b)
    return out, ck, cl, books


def hit(bs, cl, q, tok="y1"):
    """Somebody sells into our bid at `q`: every bot of the wallet hears of the trade."""
    oid, o = next((k, o) for b in bs for k, o in b.broker.orders.items() if o.token == tok and abs(o.price - q) < 1e-6 and k not in b.broker.sells)
    cl.open.pop(oid)
    cl.shares[tok] = cl.shares.get(tok, 0.0) + o.remaining
    n = o.remaining
    for b in bs:
        b.broker.handle_trade(t.trade(f"b{q}", "MATCHED", (oid, n, q, t.WALLET, tok)))
    return n


def bought(bs, cl, n=None):
    """Somebody buys what we offer (n shares of it)."""
    oid, o = next((k, o) for b in bs for k, o in b.broker.orders.items() if k in b.broker.sells)
    n, q = n or o.remaining, o.price
    if n >= o.remaining - 1e-9:
        cl.open.pop(oid)
    cl.shares[o.token] -= n
    for b in bs:
        b.broker.handle_trade(t.trade(f"s{q}{n}", "MATCHED", (oid, n, q, t.WALLET, o.token)))


def offers(b):
    return [(round(o.price, 2), round(o.remaining, 2)) for k, o in b.broker.orders.items() if k in b.broker.sells]


async def tend(b, ck, s=2.1, n=1):
    for _ in range(n):
        ck.t += s
        for p in list(b.pos.values()):
            await b.tend(p)


def test_the_price_of_an_offer(tmp_path):
    (m, b), ck, cl, books = bots(tmp_path)
    p = {"cid": "0xc1", "s": 0, "old": .80, "price": .5}
    at = lambda bk, o=None: b.offer_at(p, bk, o)
    assert at(book([(.74, 20), (.80, 50)], [(.40, 10)])) == .73                       # a cent under the best of the others
    assert at(book([(.45, 2), (.50, 2), (.74, 20)], [(.40, 10)])) == .73              # four cheap shares are nobody: the fifth makes a price
    assert at(book([(.45, 2), (.50, 3), (.74, 20)], [(.40, 10)])) == .49
    assert at(book([(.41, 20)], [(.40, 10)])) == .41                                  # no room between bid and ask: beside them
    assert at(book([(.10, 500)], [(.05, 10)])) == .24                                 # never under 30 % of 80 cents
    assert at(book([], [(.40, 10)])) == .80 and at(book()) == .80                     # nobody else sells: the price before
    assert at(book([], [(.90, 10)])) == .91 and at(book([(.999, 50)], [(.985, 10)])) == .99
    assert at(book([(.985, 50)], [(.40, 1)])) == .98                                  # markets with a tick of a tenth of a cent
    assert at(book([], [(.99, 10)])) is None and at(book([(.999, 50)], [(.995, 10)])) is None       # somebody pays all an offer could ask
    o = tb.LiveOrder("y1", "m1", "U", .73, 25, 0, 0)
    assert at(book([(.73, 25), (.74, 20)], [(.40, 10)]), o) == .73                    # our own order is not somebody else
    assert at(book([(.73, 31), (.74, 20)], [(.40, 10)]), o) == .72                    # six more stand beside us


def test_bought_offered_followed_sold(tmp_path):
    async def go():
        bs, ck, cl, books = bots(tmp_path, names=("mid",))
        b, books["y1"] = bs[0], book([(.82, 40)], [(.05, 10)])
        await g.both(b, b, ck)
        assert hit(bs, cl, .20) == 25
        p = b.pos["0xc1|0"]
        await tend(b, ck, .9)
        assert not offers(b)                                                          # a fresh purchase settles for three seconds
        await tend(b, ck, 2.2)
        assert offers(b) == [(.81, 25)] and "чуть дешевле других" in b.journal.of("probe")[0]["text"]
        o = next(v for v in cl.open.values() if v["side"] == "SELL")
        assert o["post_only"] and o["price"] == "0.81" and o["size"] == "25.00" and o["expiration"] == int(ck.t + tb.OFFER_TTL_S)
        books["y1"] = book([(.60, 40), (.81, 25)], [(.05, 10)])
        await tend(b, ck, 1.0)
        assert offers(b) == [(.81, 25)]                                               # the book is read every two seconds
        await tend(b, ck, 1.1)
        assert offers(b) == [(.59, 25)] and sum(v["side"] == "SELL" for v in cl.open.values()) == 1                 # down at once
        books["y1"] = book([(.59, 25), (.75, 30)], [(.05, 10)])
        await tend(b, ck, 2.1, 3)
        assert offers(b) == [(.59, 25)]                                               # up only when the others stay there
        await tend(b, ck, 2.1)
        assert offers(b) == [(.74, 25)]
        bought(bs, cl, 10)
        assert p["n"] == 15 and offers(b) == [(.74, 15)]
        await tend(b, ck, 2.1)
        assert offers(b) == [(.74, 15)]                                               # what is left goes on standing; the book is late and still shows ours at 59: nobody else's
        await tend(b, ck, 9)
        assert offers(b) == [(.58, 15)]                                               # ten seconds later it is somebody else's
        books["y1"] = book([(.75, 30)], [(.05, 10)])
        await tend(b, ck, 2.1, 4)
        assert offers(b) == [(.74, 15)]
        bought(bs, cl)
        assert not b.pos and b.realized == pytest.approx(25 * (.74 - .20)) and b.journal.of("settle")[0]["how"] == "ask"
        assert not b.broker.taker.sales
    run(go())


def test_what_is_worth_99_cents_goes_to_the_bids(tmp_path):
    """26 Dec 2026, 10:45:52 UTC, Counter-Strike: a sweep from 99 to 25 cents, five shares each at 40 and 30 cents, the price back at 99 at once: "invalid post-only order: order crosses book", 24 times."""
    async def go():
        bs, ck, cl, books = bots(tmp_path, names=("mid",))
        b, books["y1"] = bs[0], book([], [(.99, 40)])
        await g.both(b, b, ck)
        assert hit(bs, cl, .20) == 25
        b.feed.set("0xc1", .99, 1.0)
        await tend(b, ck, 4)
        assert not offers(b) and not b.journal.of("trap_ask_refused")
        assert b.broker.taker.sales == [("y1", .97, 25)] and not b.pos                             # to the best bids, at most two cents under the first one
    run(go())


def test_more_is_bought_while_the_first_part_is_offered(tmp_path):
    async def go():
        bs, ck, cl, books = bots(tmp_path, names=("mid",))
        b, books["y1"] = bs[0], book([(.82, 40)], [(.05, 10)])
        await g.both(b, b, ck)
        hit(bs, cl, .20)
        await tend(b, ck, 3.1)
        assert offers(b) == [(.81, 25)]
        hit(bs, cl, .12)
        await tend(b, ck, 1.0)
        assert offers(b) == [(.81, 25)]                                               # settling again
        await tend(b, ck, 2.1)
        assert offers(b) == [(.81, 66)] and b.pos["0xc1|0"]["n"] == 66
        ck.t += tb.OFFER_TTL_S / 2
        await tend(b, ck, 1.0)
        assert offers(b) == [(.81, 66)] and next(v for v in cl.open.values() if v["side"] == "SELL")["expiration"] > ck.t + tb.OFFER_TTL_S - 2      # renewed long before it runs out
    run(go())


def test_refused_gone_and_no_answer(tmp_path):
    async def go():
        bs, ck, cl, books = bots(tmp_path, names=("mid",))
        b, books["y1"] = bs[0], book([(.82, 40)], [(.05, 10)])
        await g.both(b, b, ck)
        hit(bs, cl, .20)
        real, p = cl.post_order, b.pos["0xc1|0"]

        async def no(signed):
            return t.types.SimpleNamespace(ok=False, code="rejected", message="not enough balance / allowance")
        cl.post_order = no
        await tend(b, ck, 3.1)
        assert not offers(b) and p["no"] == 1 and p["next"] > ck.t
        cl.post_order = real
        b.broker.pause.clear()
        await tend(b, ck, 3.1)
        assert offers(b) == [(.81, 25)] and p["no"] == 0
        # no answer from the public book: what rests stays
        good, b._get = b._get, lambda url, q: (_ for _ in ()).throw(RuntimeError("504"))
        await tend(b, ck, 3.1)
        assert offers(b) == [(.81, 25)] and p["miss"] == 1 and b.stats["book_error"] == 1 and p["look"] > ck.t + 4
        b._get = good
        # it is bought in the moment in which we want to move it: nothing is offered twice
        books["y1"] = book([(.60, 40)], [(.05, 10)])
        oid = p["ask"]
        cl.open.pop(oid)
        cl.shares["y1"] = 0.0
        await tend(b, ck, 6)
        assert not offers(b)
        b.broker.handle_trade(t.trade("late", "MATCHED", (oid, 25, .81, t.WALLET, "y1")))
        assert not b.pos and b.realized == pytest.approx(25 * .61)
        await tend(b, ck, 5)
        assert not offers(b)
    run(go())


def test_less_than_five_shares_wait_for_the_old_price(tmp_path):
    async def go():
        bs, ck, cl, books = bots(tmp_path, names=("mid",))
        b, books["y1"] = bs[0], book([(.82, 40)], [(.05, 10)])
        await g.both(b, b, ck)
        oid = next(k for k, o in b.broker.orders.items() if abs(o.price - .20) < 1e-6)
        b.broker.handle_trade(t.trade("few", "MATCHED", (oid, 3, .20, t.WALLET, "y1")))
        b.feed.set("0xc1", .40, .82)
        await tend(b, ck, 3.1, 2)
        assert not offers(b) and not b.broker.taker.sales
        b.feed.set("0xc1", .76, .82)
        await tend(b, ck, 3.1)
        assert b.broker.taker.sales == [("y1", .74, 3)] and not b.pos
    run(go())


def test_two_bots_of_one_wallet_do_not_undercut_each_other(tmp_path):
    async def go():
        bs, ck, cl, books = bots(tmp_path)
        m, b = bs
        await g.both(m, b, ck)
        assert sorted((round(o.price, 2) for o in b.broker.orders.values() if o.token == "y1"), reverse=True) == [.60, .50, .40, .30] and all(o.size == 5 for o in b.broker.orders.values())
        for q in (.60, .50, .40, .30, .20):
            hit(bs, cl, q)
        assert m.pos["0xc1|0"]["n"] == 25 and b.pos["0xc1|0"]["n"] == 20 and b.pos["0xc1|0"]["paid"] == pytest.approx(9.0)

        def public():
            mine = [(round(o.price, 2), o.remaining) for x in bs for k, o in x.broker.orders.items() if k in x.broker.sells]
            books["y1"] = book([(.70, 40), *mine], [(.05, 10)])
        public()
        seen = []
        for _ in range(12):
            for x in (m, b):
                await tend(x, ck, 1.1)
                public()
            seen.append((offers(m), offers(b)))
        assert all(x == ([(.69, 25)], [(.69, 20)]) for x in seen[2:]), seen           # side by side a cent under the others, not down and down
        assert m.asks_of_others("0xc1", 0) == [(.69, 20.0)] and b.asks_of_others("0xc1", 0) == [(.69, 25.0)]
        assert m.shares_of_others("y1") == 20 and b.shares_of_others("y1") == 25
        for _ in range(4):
            ck.t += 90
            for x in bs:
                await x.broker.reconcile()
        assert not m.journal.of("trap_stray") and not b.journal.of("trap_stray")      # neither takes the other's offer for a forgotten order of its own
        bought([m], cl)
        assert not m.pos and b.pos["0xc1|0"]["n"] == 20
    run(go())


def test_an_offer_at_a_price_of_the_other_bot_is_nobodys_business(tmp_path):
    """60 cents is a bid of "top"; "mid" offers its shares there. Neither a stray order nor a sale of "top"."""
    async def go():
        bs, ck, cl, books = bots(tmp_path)
        m, b = bs
        books["y1"] = book([(.61, 40)], [(.05, 10)])
        await g.both(m, b, ck)
        for q in (.60, .20):
            hit(bs, cl, q)
        b.pos["0xc1|0"]["next"] = 9e9                                                 # "top" stays out of the way for this test
        await tend(m, ck, 3.1)
        assert offers(m) == [(.60, 25)] and not offers(b)
        for _ in range(4):
            ck.t += 70
            for x in bs:
                await x.broker.reconcile()
        assert offers(m) == [(.60, 25)] and sum(v["side"] == "SELL" for v in cl.open.values()) == 1 and not b.journal.of("trap_stray") and not m.journal.of("trap_stray")
        oid = m.pos["0xc1|0"]["ask"]
        n = m.pos["0xc1|0"]["n"]
        cl.open.pop(oid)
        cl.shares["y1"] -= n
        for x in (b, m):
            x.broker.handle_trade(sale("s1", oid, n, .60))
        assert not m.pos and m.realized == pytest.approx(25 * .40) and b.pos["0xc1|0"]["n"] == 5 and not b.broker.stats["adopted"]
        assert [round(o.price, 2) for k, o in b.broker.orders.items()] and not b.journal.of("trap_sale")
        # an offer of "Ловушки: спорт", left over from before the game, at a price of ours
        cl.open["pre"] = {"asset_id": "y1", "price": ".40", "side": "SELL", "size": "9"}
        for _ in range(3):
            ck.t += 70
            for x in bs:
                await x.broker.reconcile()
        assert "pre" in cl.open and await b.broker.quiesce() == 0 and "pre" in cl.open
        cl.open["old"] = {"asset_id": "y1", "price": ".40", "side": "BUY", "size": "5"}            # a forgotten bid at a price of ours does go
        b.broker._stopping = False
        for _ in range(2):
            ck.t += 70
            await b.broker.reconcile()
        assert "old" not in cl.open and "pre" in cl.open
    run(go())


def sale(tid, oid, n, q, tok="y1", side="SELL"):
    x = t.trade(tid, "MATCHED", (oid, n, q, t.WALLET, tok))
    x.maker_orders[0].side = side
    return x


def test_sold_before_the_answer_is_here(tmp_path):
    """The account stream tells of an order whose id we do not know yet: ours by its token and price, and only ours."""
    async def go():
        bs, ck, cl, books = bots(tmp_path)
        m, b = bs
        books["y1"] = book([(.61, 40)], [(.05, 10)])
        await g.both(m, b, ck)
        for q in (.60, .20):
            hit(bs, cl, q)
        b.pos["0xc1|0"]["next"] = 9e9
        real = cl.post_order

        async def post(signed):
            r = await real(signed)
            if signed["side"] == "SELL":
                cl.open.pop(r.order_id)
                cl.shares["y1"] -= 25
                for x in (b, m):
                    x.broker.handle_trade(sale("fast", r.order_id, 25, .60))
            return r
        cl.post_order = post
        await tend(m, ck, 3.1)
        assert not m.pos and m.realized == pytest.approx(25 * .40) and m.journal.of("settle")[0]["how"] == "ask" and not offers(m)
        assert b.pos["0xc1|0"]["n"] == 5 and not b.broker.stats["adopted"] and not m.broker.asking
    run(go())


def test_an_offer_without_an_answer_is_found_and_taken_off(tmp_path):
    async def go():
        bs, ck, cl, books = bots(tmp_path)
        m, b = bs
        books["y1"] = book([(.61, 40)], [(.05, 10)])
        await g.both(m, b, ck)
        for q in (.60, .20):
            hit(bs, cl, q)
        await tend(b, ck, 3.1)
        assert offers(b) == [(.60, 5)]
        real, cl.shares["y1"] = cl.post_order, 30

        async def lost(signed):
            await real(signed)
            raise RuntimeError("Request to https://clob.polymarket.com/order timed out")
        cl.post_order = lost
        await tend(m, ck, 3.1)
        cl.post_order = real
        assert sum(v["side"] == "SELL" for v in cl.open.values()) == 2 and m.broker.suspect == {"y1"} and m.broker.asking == {"y1": .60}
        bids = {k for k, v in cl.open.items() if v["side"] == "BUY"}
        await tend(m, ck, 3.1)
        assert not offers(m)                                                          # nothing new on this token before the lost one is found
        await m.broker.resolve_suspect()
        assert b.pos["0xc1|0"]["ask"] in cl.open and sum(v["side"] == "SELL" for v in cl.open.values()) == 1 and bids <= set(cl.open)      # what the other one offers at the same price stays, and every bid
        await m.broker.resolve_suspect()
        assert not m.broker.suspect and not m.broker.asking
        await tend(m, ck, 9)
        assert offers(m) == [(.60, 25)] == [(.60, m.pos["0xc1|0"]["n"])]
    run(go())


def test_a_run_that_died_leaves_an_offer(tmp_path):
    async def go():
        bs, ck, cl, books = bots(tmp_path)
        m, b = bs
        books["y1"] = book([(.61, 40)], [(.05, 10)])
        await g.both(m, b, ck)
        for q in (.60, .20):
            hit(bs, cl, q)
        for x in bs:
            await tend(x, ck, 3.1)
        assert offers(m) == [(.60, 25)] and offers(b) == [(.60, 5)]
        his, mine = m.pos["0xc1|0"]["ask"], b.pos["0xc1|0"]["ask"]
        (_, b2), _, _, _ = bots(tmp_path)                                             # killed: no goodbye, the next run reads the state file
        b2.broker.client = cl
        assert b2.broker.old_asks == {mine}
        await b2.broker.clear_leftovers(b2.left)
        assert mine not in cl.open and his in cl.open and sum(v["side"] == "BUY" and abs(float(v["price"]) - .12) < 1e-6 for v in cl.open.values()) == 1       # its own offer and bids are gone, those of "mid" stay
        assert not [v for v in cl.open.values() if v["side"] == "BUY" and float(v["price"]) in (.60, .50, .40, .30)]
    run(go())


def test_not_in_the_sports_of_the_second_seller(tmp_path):
    for fam, n in (("nhl", 0), ("nfl", 0), ("tennis", 4), ("esports", 4), ("cfb", 4)):
        (b,), ck, cl, books = bots(tmp_path / fam, names=("top",), fam=fam)
        assert b.wants == n, fam
    (m,), ck, cl, books = bots(tmp_path / "m", names=("mid",), fam="soccer")
    assert m.wants == 2


def test_soccer_has_a_gap_of_its_own(tmp_path):
    """Reports/197: 30 cents there, 20 elsewhere. Best bid 80 cents: 50, 40 and 30 may rest, 60 needs 90."""
    async def go():
        cfg = tb.load_config(LIVE, live_flag=True)
        for fam, want in (("soccer", [.50, .40, .30]), ("tennis", [.60, .50, .40, .30])):
            c = tb.load_config(LIVE, live_flag=True)
            c.traps.gap_fams, c.traps.until_fams = {"soccer": .30}, {}
            c.state_file, c.kill_file, c.journal_dir, c.traps.neighbours = str(tmp_path / fam / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j"), []
            c.traps.yields_to, ck, cl, j = str(tmp_path / "w" / "wants.json"), Clock(), t.Client(), J()
            b = tb.Traps(c, j, broker=g.real_broker(c, cl, ck, j), clock=ck, get=None, feed=object())
            b.feed, b.watch = Feed(b), None
            m = T.market_of(gm(1, endDate="2026-12-25T18:00:00Z"), {"slug": "e1", "volume": 900}, [])
            b.M["0xc1"] = {**m, "start": NOW - 600, "end": NOW + 86400, "typ": "moneyline", "fam": fam, "ev": "g1"}
            b.tok = {"y1": ("0xc1", 0), "n1": ("0xc1", 1)}
            b.feed.set("0xc1", .80, .82)
            b.rank()
            await g.both(b, b, ck)
            rest = lambda: sorted((round(o.price, 2) for o in b.broker.orders.values()), reverse=True)
            assert rest() == want and b.wants == len(want), fam
            gone = {k[2] if len(k) > 2 else 0 for k in b.fallen("0xc1", 0, .775, ck.t)}              # 77.5 cents: under the line of 50 in soccer (80, two cents nearer), over that of 60 elsewhere (80, the same)
            assert gone == ({1} if fam == "soccer" else {0}), fam
            assert b.lines() == [.48, .58, .68, .78, .88]
        assert cfg.traps.gap_fams == {} and cfg.traps.until_fams == {"soccer": 90.0} and cfg.traps.skip_fams == ["nhl", "nfl"]
    run(go())


def test_soccer_only_until_the_end_game(tmp_path):
    """Reports/207: in the last minutes one goal decides and everybody sells on it. The ladder leaves a game of soccer 90 minutes after the listed start, a market of the first half after 35."""
    async def go():
        for fam, typ, minutes, n in (("soccer", "moneyline", 90, 0), ("soccer", "totals", 90, 0), ("soccer", "first_half_totals", 35, 0), ("soccer", "soccer_halftime_result", 35, 0),
                                     ("soccer", "both_teams_to_score_first_half", 35, 0), ("soccer", "moneyline", 35, 4), ("tennis", "moneyline", 90, 4), ("esports", "first_half_totals", 35, 4)):
            c = tb.load_config(LIVE, live_flag=True)
            d = tmp_path / f"{fam}-{typ}-{minutes}"
            c.state_file, c.kill_file, c.journal_dir, c.traps.neighbours = str(d / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j"), []
            c.traps.yields_to, ck, cl, j = str(tmp_path / "w" / "wants.json"), Clock(), t.Client(), J()
            b = tb.Traps(c, j, broker=g.real_broker(c, cl, ck, j), clock=ck, get=None, feed=object())
            b.feed, b.watch = Feed(b), None
            m = T.market_of(gm(1, endDate="2026-12-25T18:00:00Z"), {"slug": "e1", "volume": 900}, [])
            b.M["0xc1"] = {**m, "start": NOW + 60 - 60 * minutes, "end": NOW + 86400, "typ": typ, "fam": fam, "ev": "g1"}      # the end game begins in a minute
            b.tok = {"y1": ("0xc1", 0), "n1": ("0xc1", 1)}
            b.feed.set("0xc1", .80, .82)
            b.rank()
            await g.both(b, b, ck)
            ck.t = NOW + 58
            await g.both(b, b, ck, .4)
            assert len(b.broker.orders) == len(cl.open) == b.wants == 4, (fam, typ)
            ck.t = NOW + 60
            await g.both(b, b, ck, .4)                                                # the bot looks at every bid once in five seconds
            assert len(b.broker.orders) == len(cl.open) == n, (fam, typ)
            b.rank()                                                                  # and its places go to other games
            await g.both(b, b, ck, 5)
            assert b.wants == len(cl.open) == n and bool(b.order) == bool(n), (fam, typ)
    run(go())


def test_the_live_limits(tmp_path):
    c = tb.load_config(LIVE, live_flag=True)
    assert tb.name_of(c.traps) == "top" and c.traps.rungs == [[.60, 3.0], [.50, 2.5], [.40, 2.0], [.30, 1.5]] and all(abs(5 * q - u) < 1e-9 for q, u in c.traps.rungs) and c.live.max_shares == 5
    assert (c.traps.max_positions_usd, c.traps.test_stop, c.traps.test_limit, c.live.reserve_usd, c.traps.gap, c.traps.offer, c.traps.unheld) == (25, 15, 25, 100, .20, .3, 1)
    cfg = {n: tb.load_config(os.path.join(t.ROOT, "config", f"traps_{n}_live.toml"), live_flag=True) for n in ("ingame", "mid", "games")}
    rungs = [q for x in (c, cfg["ingame"], cfg["mid"]) for q, _ in x.traps.rungs]
    assert len(rungs) == len(set(rungs)) and c.traps.neighbours == [INGAME, MID, GAMES, PAIRS] and all(TOP in x.traps.neighbours for x in cfg.values())      # the price says whose an order is
    assert cfg["mid"].traps.offer == .3 and cfg["ingame"].traps.offer == cfg["games"].traps.offer == 0
    every = [tb.load_config(os.path.join(t.ROOT, "config", f"traps{x}_live.toml"), live_flag=True) for x in ("", "_games", "_ingame", "_mid", "_top")]
    assert sum(x.traps.pace for x in every) < 40 and all(x.traps.pace and tb.HOT * x.live.max_orders_hour > 3600 * x.traps.pace for x in every)               # the exchange takes 40 a second from a wallet
    assert all(x.traps.ramp_per_min >= 60 * x.traps.pace - 1 for x in every) and [round(1 / .085 / b.slow, 6) for b in [tb.Traps(x, J(), broker=object.__new__(tb.PaperTraps), get=None, feed=object()) for x in every]] == [x.traps.pace for x in every]
    text = open(LIVE).read()
    for x, y in (("max_bids = 4000", "max_bids = 4001"), ("until_fams = { soccer = 90.0 }", "until_fams = { soccer = 90.0 }\ngap_fams = { soccer = 0.10 }"), ("until_fams = { soccer = 90.0 }", "until_fams = { soccer = 90.0 }\ngap_fams = { chess = 0.30 }"), ("max_positions_usd = 25.0", "max_positions_usd = 26.0"), ("test_stop = 15.0", "test_stop = 16.0"), ("test_limit = 25.0", "test_limit = 26.0"),
                 ("[0.30, 1.5]", "[0.30, 2.0]"), ("\ngap = 0.20", "\ngap = 0.15"), ('"nhl", ', ""), (', "nfl"]', "]"), ("\noffer = 0.3", "\noffer = 0.0"), ("\noffer = 0.3", "\noffer = 0.95"),
                 ("\nback = 0.9", "\nback = 0.0"), ('"nfl"]', '"nfl", "chess"]'), ("unheld = 1.0", "unheld = 0.25"), ("reserve_usd = 100.0", "reserve_usd = 60.0"), ('yields_to = "data/state/traps_ingame_live/wants.json"', 'yields_to = ""')):
        assert text.count(x) == 1, x
        (tmp_path / "x.toml").write_text(text.replace(x, y))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    assert (c.traps.skip_fams, c.traps.gap_fams, c.traps.until_fams) == (["nhl", "nfl"], {}, {"soccer": 90.0})
    was = "until_fams = { soccer = 90.0 }"
    for y, ok in (("gap_fams = { soccer = 0.30 }", True), ("gap_fams = { soccer = 0.25 }", False), ("gap_fams = { tennis = 0.30 }", False), ("", False)):      # soccer only at 30 cents under the best bid (reports/197)
        (tmp_path / "x.toml").write_text(text.replace(was, y))
        if ok:
            assert tb.load_config(str(tmp_path / "x.toml"), live_flag=True).traps.until_fams == {}
        else:
            with pytest.raises(ValueError):
                tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    for y, ok in ((was, True), ("until_fams = { soccer = 60.0 }", True), ("until_fams = { soccer = 95.0 }", False), ("until_fams = { tennis = 90.0 }", False),
                  ("until_fams = { soccer = 90 }", False), ("until_fams = { soccer = 20.0 }", False), ("until_fams = { soccer = 90.0, chess = 90.0 }", False)):
        (tmp_path / "x.toml").write_text(text.replace(was, y))                                                      # or at 20 cents, gone before the end game (reports/207)
        if ok:
            assert tb.load_config(str(tmp_path / "x.toml"), live_flag=True).traps.gap_fams == {}
        else:
            with pytest.raises(ValueError):
                tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    with pytest.raises(ValueError):
        tb.load_config(LIVE)
    q = open(os.path.join(t.ROOT, "config", "traps_live.toml")).read().replace("[traps]\n", "[traps]\noffer = 0.3\nback = 0.9\n", 1)
    (tmp_path / "x.toml").write_text(q)
    with pytest.raises(ValueError):
        tb.load_config(str(tmp_path / "x.toml"), live_flag=True)                      # only for the bids during games


def test_the_unit_is_known_everywhere_and_a_human_starts_it():
    u = "pmbot-traps-top-live"
    svc = open(os.path.join(t.ROOT, "deploy", u + ".service")).read()
    inst = open(os.path.join(t.ROOT, "deploy", "install_units.sh")).read()
    once, auto = (re.search(rf'(?m)^{k}="([^"]*)"', inst).group(1).split() for k in ("START_ONCE", "AUTOSTART"))
    assert f"ConditionPathExists=!__REPO__/data/state/off-{u}\n" in svc and u in ops.BOT_UNITS and u not in once and u in auto and "KillSignal=SIGINT" in svc and "EnvironmentFile" in svc
    assert "--config config/traps_top_live.toml --live\n" in svc
    for f in ("install_units.sh", "autoupdate.sh"):
        assert f" {u} " in open(os.path.join(t.ROOT, "deploy", f)).read()
    assert ops.bot_paths(u) == ("data/journal-traps-top-live", TOP, "live")
    lim = notify.limits(u)
    assert "4000 заявок" in lim and "не больше 25$" in lim and "−15$" in lim and "Ловушки: верхние" in notify.label(u)


def test_a_restart_offers_what_was_bought_before(tmp_path):
    async def go():
        bs, ck, cl, books = bots(tmp_path, names=("top",))
        b, books["y1"] = bs[0], book([(.82, 40)], [(.05, 10)])
        await g.both(b, b, ck)
        hit(bs, cl, .60)
        await tend(b, ck, 3.1)
        assert offers(b) == [(.81, 5)] and json.load(open(b.cfg.state_file))["positions"]["0xc1|0"]["askp"] == .81
        assert await b.broker.quiesce() == 0 and not cl.open
        (b2,), _, _, _ = bots(tmp_path, names=("top",))
        assert b2.pos["0xc1|0"]["n"] == 5 and b2.pos["0xc1|0"]["ask"] is None and b2.pos["0xc1|0"]["last"] == 0
    run(go())


def test_when_places_are_short_esports_and_the_first_half_go_first(tmp_path):
    """Reports/207: a bid of the upper ladder brings several times as much in the sports with few markets a game and in the markets of soccer's first half. The other ladders: the busiest markets first."""
    (b,), _, _, _ = bots(tmp_path, names=("top",))
    m = b.M.pop("0xc1")
    for i, (fam, typ, vol) in enumerate((("esports", "moneyline", 900.0), ("soccer", "moneyline", 9000.0), ("soccer", "first_half_totals", 400.0), ("tennis", "moneyline", 3000.0), ("soccer", "totals", 99000.0),
                                         ("soccer", "soccer_halftime_result", 500.0), ("cfb", "first_half_totals", 30000.0), ("soccer", "first_half_totals", 90.0))):
        c = f"0xm{i}"
        b.M[c] = {**m, "cid": c, "fam": fam, "typ": typ, "vol": vol, "ev": f"g{i}", "bid": .85, "ask": .87}
    b.c.max_bids = 16                                                             # four markets of seven, each with its four bids
    b.rank_ingame()
    assert list(dict.fromkeys(k[0] for k in b.order)) == ["0xm3", "0xm0", "0xm5", "0xm2"] and b.wants == 16
    b.c.max_bids = 24
    b.rank_ingame()
    assert list(dict.fromkeys(k[0] for k in b.order)) == ["0xm3", "0xm0", "0xm5", "0xm2", "0xm4", "0xm6"]
    b.c.max_bids = 100
    b.rank_ingame()
    assert list(dict.fromkeys(k[0] for k in b.order))[6:] == ["0xm1", "0xm7"]                    # nobody trades there: last, first half or not
    b.c.role, b.c.max_bids = "mid", 16
    b.rank_ingame()
    assert list(dict.fromkeys(k[0] for k in b.order)) == ["0xm4", "0xm6", "0xm1", "0xm3"]                    # the other ladders: the busiest first
    b.c.role, b.c.max_bids, b.c.max_event = "top", 100, 2
    for m in b.M.values():
        m["ev"] = "one game"
    b.rank_ingame()
    assert list(dict.fromkeys(k[0] for k in b.order)) == ["0xm3"]                                 # two sides = one market of a game: the first one
