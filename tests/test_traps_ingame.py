"""Far bids during a game (what = "ingame", reports/177): fixed prices, a bid rests only while the best bid of its side is 20 cents above it, what was bought is held to the end."""
import json
import os
import re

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
        assert {round(o.price, 2): o.size for o in b.broker.orders.values() if o.side == "U"} == {.30: 6, .20: 15, .12: 41, .06: 83, .03: 100}
        b.feed.set("0xc1", .49, .52)
        await steps(b)
        assert prices(b) == [.30, .20, .12, .06, .03] and not b.broker.stats["cancels"]                   # 19 cents: may stay
        b.feed.set("0xc1", .33, .36)
        await steps(b)
        ck.t += .5
        b.feed.set("0xc1", .49, .52)                               # half a second later the quotes are back: nothing was pulled for that
        await settle(b, ck)
        assert prices(b) == [.30, .20, .12, .06, .03] and not b.broker.stats["cancels"]
        b.feed.set("0xc1", .33, .36)                               # the price walks down: pulled after a second
        await steps(b)
        assert len(prices(b)) == 5
        ck.t += 1.0
        await steps(b)
        assert prices(b) == [.12, .06, .03]
        b.feed.set("0xc1", .10, .13)
        await settle(b, ck, n=2)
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
        assert p["n"] == 6 + 15 + 35 and p["paid"] == pytest.approx(6 * .30 + 15 * .20 + 35 * .12) and p["target"] == 1.0      # of 30 at 0.10 the 20 c bid took 15, the 12 c bid the rest
        await settle(b, ck)
        assert prices(b) == [.06, .03]                             # every rung that bought something is done, the ones nobody reached still wait
        b.feed.set("0xc1", .48, .50)
        await settle(b, ck, n=6)
        assert prices(b) == [.06, .03] and not b.broker.sells      # no second purchase, no sale
        for _ in range(3):
            await b.tend(p)
        assert not b.broker.sells and p["n"] == 56 and b.bets == 1
        b._get = lambda url, q: [{"closed": True, "umaResolutionStatus": "resolved", "outcomePrices": json.dumps(["1", "0"])}]
        b.nap = lambda s: setattr(b, "_stop", True) or t.asyncio.sleep(0)
        await b.result_loop()
        assert not b.pos and b.realized == pytest.approx(56 - p["paid"]) and j.of("settle")[0]["how"] == "result"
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
        ck.t += 1.0
        b.step()                                                   # the pull is on its way
        b.on_trade("0xc1", 0, "SELL", .15, 50, 0)
        assert b.pos["0xc1|0"]["n"] == 6 + 15 and [f["pull_ms"] for f in j.of("fill")] == [0, 0]
        await steps(b)
        assert prices(b) == []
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
    for a, b in (("gap = 0.20", "gap = 0.05"), ("[0.20, 3.0]", "[0.40, 3.0]"), ("[0.30, 2.0]", "[0.70, 2.0]"), ('mode = "paper"', 'mode = "live"')):
        assert a in text
        (tmp_path / "x.toml").write_text(text.replace(a, b))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag='"live"' in b)


# ------------------------------------------------------------------------------------------------ real money
LIVE = os.path.join(t.ROOT, "config", "traps_ingame_live.toml")


def real_broker(cfg, client, ck, j):
    c = cfg.traps
    br = tb.TrapBroker(cfg.live, max_bids=c.max_bids, need_usd=c.max_positions_usd, per_token=len(c.rungs), journal=j, client=client, geoblock_get=t.OK_GEO, env=t.ENV, clock=ck)
    br.stream_ok, br.hb_ok_at, br.balance_usd, br.wallet, br.taker = True, float("inf"), 300.0, t.WALLET.lower(), t.Taker(client)
    return br


def two_bots(tmp_path, n=2):
    """"Ловушки: спорт" and "Ловушки: во время игры" of one wallet, on the same markets; the start is in two hours."""
    ck, cl, out = Clock(), t.Client(), []
    for i, name in enumerate(("traps_games_live.toml", "traps_ingame_live.toml")):
        cfg = tb.load_config(os.path.join(t.ROOT, "config", name), live_flag=True)
        cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / f"s{i}" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / f"j{i}")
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
        assert len(g.broker.orders) == 12 and not i.broker.orders and set(g.broker.orders) == set(cl.open)         # 20, 30 and 40 cents under 0.50 / 0.48; 50 has no place there
        before = set(cl.open)
        ck.t = NOW + 6601                                          # ten minutes before the start
        await both(g, i, ck)
        assert not g.broker.orders and not cl.open and before
        ck.t = NOW + 7201                                          # the game begins
        await both(g, i, ck, n=5)
        mine = set(i.broker.orders)
        assert len(mine) == 12 and mine == set(cl.open) and not g.broker.orders      # 12, 6 and 3 cents on both sides of two markets
        for _ in range(4):                                         # the bot of the hours before looks at its orders again and again: these are none of its own
            ck.t += 90
            await g.broker.reconcile()
            await i.broker.reconcile()
        assert set(cl.open) == mine and not g.journal.of("trap_stray") and not i.journal.of("trap_stray")
        o = next(o for o in mine if i.broker.orders[o].token == "y1" and i.broker.orders[o].price == .12)
        cl.open.pop(o)
        for b in (g, i):                                           # both hear of every trade of the wallet
            b.broker.handle_trade(t.trade("t1", "MATCHED", (o, 8, .12, t.WALLET, "y1")))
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
        oid = next(k for k, o in g.broker.orders.items() if o.token == "y1")
        g.broker.orders.pop(oid)
        for b in (g, i):
            b.broker.tokens.setdefault("y1", ("m1", "U", tb.FAR_END))
            b.broker.handle_trade(t.trade("t1", "MATCHED", (oid, 5, .30, t.WALLET, "y1")))
        assert len(g.pos) == 1 and not i.pos                       # the in-game bot has nothing there before the start
        for _ in range(3):
            ck.t += 90
            await g.broker.reconcile()
        assert oid not in cl.open and g.journal.of("trap_stray")
        ck.t = NOW + 7300                                          # during the game: only a purchase at one of our prices can be ours
        i.broker.handle_trade(t.trade("t2", "MATCHED", ("x1", 5, .33, t.WALLET, "y1")))
        assert not i.pos
        i.broker.handle_trade(t.trade("t3", "MATCHED", ("x2", 8, .12, t.WALLET, "y1")))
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
        assert await again.broker.clear_leftovers(again.left) == 12 and not cl.open
        ck.t = NOW + 7300
        assert not tb.Traps(g.cfg, J(), broker=real_broker(g.cfg, cl, ck, J()), clock=ck, get=None).left      # during them: none of its bids can be left there
    run(go())


def test_the_live_limits(tmp_path):
    c = tb.load_config(LIVE, live_flag=True)
    p = tb.load_config(INGAME)
    assert (c.traps.what, c.traps.shares, c.traps.max_positions_usd, c.traps.test_stop, c.traps.test_limit, c.live.reserve_usd) == ("ingame", 5, 40, 15, 40, 120)
    assert c.traps.rungs == [[.12, 1.0], [.06, 1.0], [.03, 1.0]] and {q for q, _ in c.traps.rungs} < {q for q, _ in p.traps.rungs}         # reports/178: without the bids at 30 and 20 cents; the paper twin keeps them
    assert (c.traps.gap, c.traps.back_h, c.traps.max_volume) == (p.traps.gap, p.traps.back_h, p.traps.max_volume) and set(c.traps.tags) <= set(p.traps.tags)
    assert c.state_file != p.state_file and c.journal_dir == "data/journal-traps-ingame-live"
    text = open(LIVE).read()
    for a, b in (("max_bids = 3000", "max_bids = 3001"), ("\nshares = 5\n", "\nshares = 6\n"), ("max_positions_usd = 40.0", "max_positions_usd = 41.0"), ("test_stop = 15.0", "test_stop = 16.0"), ("test_limit = 40.0", "test_limit = 41.0"),
                 ("max_event = 400 ", "max_event = 401 "), ("max_event_positions = 6", "max_event_positions = 7"), ("reserve_usd = 120.0", "reserve_usd = 50.0"), ("[0.12, 1.0]", "[0.12, 4.5]"), ("gap = 0.20", "gap = 0.15")):
        assert text.count(a) == 1, a
        (tmp_path / "x.toml").write_text(text.replace(a, b))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    with pytest.raises(ValueError):
        tb.load_config(LIVE)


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
    assert "лесенка из 3 заявок по 1$" in lim and "3000 заявок" in lim and "не больше 40$ (один обвал может добавить до 3$)" in lim and "−15$" in lim
