"""The bids of "Ловушки: во время игры" in the other kinds of markets during their last week (what = "ingame" with `kinds`, reports/183), and how the bots of one wallet live in one market."""
import json
import os
import re
import time

import pytest

import test_restbids as r
import test_traps as t
import test_traps_ingame as ti
from pmbot import notify, ops
from pmbot import traps as T
from pmbot.bot import traps as tb
from test_traps import NOW, WALLET, Clock, Feed, J, run, steps, trade

LIVE = os.path.join(t.ROOT, "config", "traps_wide_live.toml")
DAY = 86400


def make(tmp_path, n=1, at=(.50, .52), **kw):
    """The live bot with n crypto markets that end in a day, its broker talks to an imitated exchange."""
    ck, cl, j = Clock(), t.Client(), J()
    cfg = tb.load_config(LIVE, live_flag=True)
    for k, v in kw.items():
        setattr(cfg.traps, k, v)
    cfg.traps.yields_to = str(tmp_path / "ingame" / "wants.json")
    cfg.traps.neighbours = [str(tmp_path / "quiet.json"), str(tmp_path / "rest.json")]
    cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j")
    b = tb.Traps(cfg, j, broker=ti.real_broker(cfg, cl, ck, j), clock=ck, get=None)
    b.feed = Feed(b)
    for i in range(1, n + 1):
        m = T.market_of(t.gamma_market(i), {"slug": f"e{i}"}, ())
        b.M[m["cid"]] = {**m, "start": 0.0, "end": NOW + 2 * DAY, "typ": "crypto", "fam": "crypto"}
    b.tok = {x: (c, s) for c, m in b.M.items() for s, x in enumerate(m["tok"])}
    for c in b.M:
        b.feed.set(c, *at)
    b.rank()
    return b, ck, cl, j


async def settle(b, ck, s=1.1, n=4):
    for _ in range(n):
        ck.t += s
        b.dirty |= set(b.sides)
        await steps(b, 10)


def at(cl, tok=None):
    return sorted(float(v["price"]) for v in cl.open.values() if tok in (None, v["asset_id"]))


def test_the_kind_of_a_market():
    k = T.kind_of
    assert [k(x) for x in (["bitcoin", "crypto", "crypto-prices"], ["pop-culture", "movies"], ["elon-tweets", "politics"], ["mention-markets", "politics", "sports"], ["up-or-down", "stocks", "finance"],
                           ["sports", "soccer"], ["politics", "world"], ["finance", "stocks"], ["ai", "tech"], ["weather"], ["ufc", "sports"], ["horoscope"], [])] \
        == ["crypto", "culture", "tweets", "mentions", "updown", "sport", "politics", "finance", "tech", "weather", "fights", "other", "other"]
    assert not any(k(x) for x in (["sports", "games", "nba"], ["crypto", "up-or-down", "5M"], ["up-or-down", "hourly", "crypto"], ["weather", "daily-temperature"], ["crypto", "4h"]))
    assert T.KINDS_EARLY < T.KINDS_LIVE < {x for x, _ in T.KINDS} and not T.KINDS_LIVE & {"tech", "weather", "fights", "other"}


def test_the_list_holds_the_markets_of_the_last_week_that_are_traded():
    iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW + s))  # noqa: E731
    m = lambda i, end=DAY, day=50, **kw: t.gamma_market(i, endDate=iso(end), volume24hr=day, **kw)  # noqa: E731
    ev = lambda slug, tags, ms: {"slug": slug, "tags": [{"slug": x} for x in tags], "endDate": iso(DAY), "markets": ms, "volume": 9e5}  # noqa: E731
    pages = [{"events": [ev("btc", ["crypto", "bitcoin"], [m(1), m(2, day=0), m(3, volumeNum=19), m(4, volumeNum=1000000), m(5, end=6.95 * DAY), m(6, end=-DAY - 60), m(7, end=-3600), m(8, closed=True), m(9, day=None)]),
                         ev("fed", ["finance", "fed-rates"], [m(10)]), ev("game", ["sports", "games"], [m(11)])], "next_cursor": "x"},
             {"events": [ev("film", ["movies"], [m(12, end=6.8 * DAY)]), ev("x5", ["crypto", "up-or-down", "5M"], [m(13)])], "next_cursor": None}]
    asked = []

    def get(url, q):
        asked.append(q)
        return pages[len(asked) - 1]
    U = T.fetch_wide(get, NOW, ["crypto", "culture"], pause=0)
    assert [(x["slug"], x["ev"], x["typ"], x["start"], x["end"]) for x in U] == [("m1", "btc", "crypto", 0.0, NOW + 2 * DAY), ("m7", "btc", "crypto", 0.0, NOW + DAY), ("m12", "film", "culture", 0.0, NOW + 7.8 * DAY)]
    assert asked[0]["end_date_min"] == iso(-DAY) and asked[0]["end_date_max"] == iso(6.9 * DAY) and asked[1]["after_cursor"] == "x" and T.WIDE_DAYS < 7
    assert [x["slug"] for x in T.fetch_wide(lambda u, q: pages[1], NOW, ["culture"], pause=0)] == ["m12"]


def test_finance_and_politics_only_until_twelve_hours_before_the_listed_end(tmp_path):
    iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW + s))  # noqa: E731
    m = lambda i, h, usd=300: t.gamma_market(i, endDate=iso(h * 3600), volume24hr=50, volumeNum=usd)  # noqa: E731
    ev = lambda slug, tag, ms: {"slug": slug, "tags": [{"slug": tag}], "endDate": iso(DAY), "markets": ms, "volume": 9e5}  # noqa: E731
    page = {"events": [ev("fed", "finance", [m(1, 13), m(2, 11.9), m(3, 13, 299), m(4, 100)]), ev("vote", "politics", [m(5, 12.5), m(6, -1)]), ev("film", "movies", [m(7, 11.9), m(8, 13, 20)])], "next_cursor": None}
    U = T.fetch_wide(lambda u, q: page, NOW, ["finance", "politics", "culture"], pause=0)
    assert [(x["slug"], x["end"] - NOW) for x in U] == [("m1", 3600), ("m4", 88 * 3600), ("m5", 1800), ("m7", 11.9 * 3600 + DAY), ("m8", 13 * 3600 + DAY)]

    async def go():
        b, ck, cl, j = make(tmp_path, n=2)
        b.M["0xc1"]["end"], b.M["0xc2"]["end"] = NOW + 6000, NOW + 140                               # the stop of the first in 100 minutes, of the second in two
        await settle(b, ck)
        assert at(cl, "y1") == [.03, .06, .12] and not at(cl, "y2")                                   # the exchange takes no order that would expire within three minutes
        assert all(v["expiration"] == NOW + 6000 + 60 for v in cl.open.values())                      # and takes the bids of the first off by itself (a minute before their date)
        n = b.stats["placed"]
        ck.t = NOW + 4500
        await settle(b, ck)
        assert at(cl, "y1") == [.03, .06, .12] and b.stats["placed"] == n                                  # no renewal: they live as long as they may
        ck.t = NOW + 6001
        await settle(b, ck)
        assert not at(cl, "y1") and not at(cl, "n1") and b.stats["placed"] == n
    run(go())


def test_no_bids_on_coins_in_the_last_hour(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path, n=4)
        for i, (kind, left) in enumerate((("crypto", 3700), ("updown", 3000), ("culture", 3000), ("crypto", -60)), 1):
            b.M[f"0xc{i}"].update(typ=kind, listed=NOW + left)
        await settle(b, ck)
        assert [len(at(cl, f"y{i}")) for i in (1, 2, 3, 4)] == [3, 0, 3, 3]                          # after the listed end the price is known: whoever sells cheap then makes a present
        ck.t = NOW + 110
        await settle(b, ck)
        assert [len(at(cl, f"y{i}")) for i in (1, 2, 3, 4)] == [0, 0, 3, 3]
        ck.t = NOW + 3701
        await settle(b, ck)
        assert [len(at(cl, f"y{i}")) for i in (1, 2, 3, 4)] == [3, 3, 3, 3]
    run(go())


def test_three_cheap_bids_on_each_side_while_the_price_is_far_above(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path, n=2)
        b.feed.set("0xc2", .90, .91)                                                                # its other side is worth 9 cents: nothing there
        assert b.PACE["wide"] == 4.0 and tb.name_of(b.c) == "wide" and b.wants == 12
        await settle(b, ck)
        assert at(cl, "y1") == at(cl, "n1") == at(cl, "y2") == [.03, .06, .12] and not at(cl, "n2")
        assert {float(v["size"]) for v in cl.open.values()} == {33.0, 166.0, 333.0} and all(v["expiration"] <= ck.t + 7200 for v in cl.open.values())
        b.feed.set("0xc1", .23, .25)                                                                # Yes falls: 23 cents carry no bid at 12 and at 6
        await settle(b, ck)
        assert at(cl, "y1") == [.03] and at(cl, "n1") == [.03, .06, .12]
        assert json.load(open(tmp_path / "ingame" / "wants-wide.json"))["wants"] == 12 and not (tmp_path / "ingame" / "wants.json").exists()
    run(go())


def test_orders_and_shares_of_the_other_bots_are_left_alone(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        await settle(b, ck)
        br, mine = b.broker, dict(cl.open)
        new = {"asset_id": "y1", "side": "BUY", "size": "5.00", "expiration": ck.t + 100}
        cl.open.update({"rest": {**new, "price": "0.93"}, "lost": {**new, "price": "0.06"}, "far": {**new, "price": "0.93", "asset_id": "zz"}})      # "Заявки заранее" in the same market; one of ours that
        for _ in range(3):                                                                                                                  # nobody remembers; somebody's elsewhere
            ck.t += 20
            await br.reconcile()
        assert set(cl.open) == set(mine) | {"rest", "far"} and [x["order_ids"] for x in j.of("trap_stray")] == [["lost"]]
        cl.open["lost2"] = {**new, "price": "0.03"}
        br.orders.clear()
        assert await br.clear_leftovers(["y1", "n1"]) == len(mine) + 1 and set(cl.open) == {"rest", "far"}                                   # after a start: only bids at our prices
        br.handle_trade(trade("t1", "MATCHED", ("rest", 5, .93, WALLET, "y1")))
        assert not b.pos and b.bets == 0                                                                                                     # its purchase is not ours
        br.handle_trade(trade("t2", "MATCHED", ("who", 7, .06, WALLET, "y1")))
        assert b.pos["0xc1|0"]["n"] == 7                                                                                                     # this one can only be ours
    run(go())


def test_shares_of_the_neighbours_are_not_a_purchase(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        await settle(b, ck)
        br = b.broker
        json.dump({"positions": {"btc@1|U|0": {"cid": "0xc1", "side": "U", "n": 5.0}}}, open(tmp_path / "rest.json", "w"))
        assert b.shares_of_others("y1") == 5 and b.shares_of_others("n1") == 0 and b.shares_of_others("unknown") == 0
        cl.shares["y1"] = 5.0

        async def lost(order_id):
            raise RuntimeError("not found")
        cl.get_order = lost
        oid = next(k for k, o in br.orders.items() if o.token == "y1")
        o = br.orders.pop(oid)
        assert await br.account(oid) == 0
        br._retry.clear()
        assert await br.account(oid) == 0 and not b.pos                                             # five shares in the wallet, all of them of "Заявки заранее"
        cl.shares["y1"] = 25.0
        assert await br.account(oid) == 20 and b.pos["0xc1|0"]["n"] == 20 and b.pos["0xc1|0"]["price"] == o.price
    run(go())


def test_no_bids_where_another_bot_still_has_shares(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        json.dump({"positions": {"0xc2|1": {"cid": "0xc2", "s": 1, "n": 40.0}, "0xc3|0": {"cid": "0xc3", "s": 0, "n": 0.0}}}, open(tmp_path / "quiet.json", "w"))
        ev = {"slug": "e", "tags": [{"slug": "crypto"}], "volume": 1e5, "markets": [t.gamma_market(i, endDate="2026-12-26T12:00:00Z", volume24hr=10) for i in (1, 2, 3)]}
        b._get, b.nap = lambda url, q: {"events": [ev], "next_cursor": None}, lambda s: setattr(b, "_stop", True) or t.asyncio.sleep(0)
        b.done = {"0xc1|0|0.12": NOW - 8 * DAY, "0xc1|0|0.06": NOW - 9.1 * DAY}
        await b.universe_loop()
        assert set(b.M) == {"0xc1", "0xc3"} and set(b.done) == {"0xc1|0|0.12"} and j.of("trap_rank")[-1]["markets"] == 2
    run(go())


def test_the_bot_of_the_quiet_markets_lets_go_of_a_market_in_its_last_week(tmp_path):
    async def go():
        b, ck, j = t.make(tmp_path, live=True, n=1)
        await steps(b)
        cl, br = b.broker.client, b.broker
        cl.open["wide"] = {"asset_id": "y1", "side": "BUY", "price": "0.12", "size": "83.00", "expiration": ck.t + 7200}
        assert b.is_mine("y1") and "wide" in await br._ours()
        del b.M["0xc1"]                                                                             # six days and twenty hours to the end
        b.rank()
        await steps(b, 6)
        for _ in range(3):
            ck.t += 20
            await br.reconcile()
        assert set(cl.open) == {"wide"} and not j.of("trap_stray")
        br.handle_trade(trade("t1", "MATCHED", ("wide", 83, .12, WALLET, "y1")))
        assert not b.pos
    run(go())


def test_the_bids_of_the_daily_markets_and_the_cheap_ones_do_not_touch_each_other(tmp_path):
    async def go():
        b, ck, j = r.make(tmp_path, mode="live", broker=r.live)
        cl = b.broker.client
        cl.open.update({"cheap": {"asset_id": "tok-a", "price": "0.12", "side": "BUY", "size": "83"}, "own": {"asset_id": "tok-a", "price": "0.93", "side": "BUY", "size": "5"}})
        real = cl.list_open_orders

        def listed(**kw):
            p = real(**kw)
            for o in p.items:
                o.price = cl.open[o.id]["price"]
            return p
        cl.list_open_orders = listed
        assert await b.broker.clear_leftovers({"tok-a"}) == 1 and set(cl.open) == {"cheap"}
        assert b.broker.adopts("tok-a", .85) and b.broker.adopts("tok-a", .97) and not b.broker.adopts("tok-a", .12) and not b.broker.adopts("tok-a", .60)
    run(go())


def test_the_ladders_make_room_for_the_bots_beside_them_only_when_the_exchange_is_full(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        d = tmp_path / "ingame"
        q, *_ = t.make(tmp_path, live=True, n=1, together=20000, portion=.4, yields_to=str(d / "wants.json"))
        q.clock = ck
        json.dump({"t": ck.t, "wants": 3000}, open(d / "wants.json", "w"))
        json.dump({"t": ck.t, "wants": 4000}, open(d / "wants-wide.json", "w"))
        json.dump({"t": ck.t, "wants": 400}, open(d / "wants-updown.json", "w"))
        assert q.places(ck.t) == 6600                                                               # .4 x (20 000 - 3 400)
        b.broker.on_full(21000)
        q._looked = -1e9
        assert q.places(ck.t) == 5200                                                               # .4 x (21 000 - 200 - 4 400 - 3 400)
        ck.t += 1000
        q._looked = -1e9
        assert q.places(ck.t) == 8000                                                               # nobody has said anything for a quarter of an hour: they are off
    run(go())


def test_the_live_limits(tmp_path):
    c = tb.load_config(LIVE, live_flag=True)
    assert (c.traps.what, c.traps.shares, c.traps.max_positions_usd, c.traps.test_stop, c.traps.test_limit, c.live.reserve_usd) == ("ingame", 5, 60, 30, 60, 120)
    assert set(c.traps.kinds) == T.KINDS_LIVE and not c.traps.assets and c.traps.gap == .20 and c.traps.back == .9 and c.traps.rungs == [[.12, 4.0], [.06, 10.0], [.03, 10.0]]
    others = [tb.load_config(os.path.join(t.ROOT, "config", f), live_flag=True) for f in ("traps_live.toml", "traps_games_live.toml", "traps_ingame_live.toml", "traps_updown_live.toml")]
    assert not {c.state_file, c.journal_dir} & {x for o in others for x in (o.state_file, o.journal_dir)} and c.traps.yields_to == os.path.dirname(others[2].state_file) + "/wants.json"
    assert c.traps.neighbours == [others[0].state_file, ops.bot_paths("pmbot-restbids-live")[1]] and others[0].traps.end_days > T.WIDE_DAYS                              # no market belongs to both
    src = open(os.path.join(t.ROOT, "pmbot", "bot", "traps.py")).read()
    gap = float(re.search(r"PLACE_GAP_S = ([0-9.]+)", src).group(1))
    assert tb.HOT * c.live.max_orders_hour > 3600 / gap / tb.Traps.PACE["wide"] and sum(1 / gap / x for k, x in tb.Traps.PACE.items() if k != "mid") < 40      # "mid" runs instead of this one and "updown" (reports/195)
    text = open(LIVE).read()
    for a, b in (("max_bids = 5000", "max_bids = 5001"), ("\nshares = 5\n", "\nshares = 6\n"), ("max_positions_usd = 60.0", "max_positions_usd = 61.0"), ("test_stop = 30.0", "test_stop = 31.0"),
                 ("test_limit = 60.0", "test_limit = 61.0"), ("max_event = 60 ", "max_event = 61 "), ("max_event_positions = 3", "max_event_positions = 4"), ("reserve_usd = 120.0", "reserve_usd = 50.0"),
                 ("[0.12, 4.0]", "[0.12, 11.0]"), ("gap = 0.20", "gap = 0.15"), ("max_resting_usd = 46000.0", "max_resting_usd = 5000.0"), ("poll_s = 0.0 ", "poll_s = 0.25 "), ('"politics"]', '"politics", "tech"]'),
                 ('"politics"]', '"politics", "crypto"]'), ('"politics"]', '"politics", "games"]'), ('neighbours = ["data/state/traps_live/risk.json", "data/state/restbids_live/risk.json"]', "neighbours = []"),
                 ('yields_to = "data/state/traps_ingame_live/wants.json"', 'yields_to = ""'), ('what = "ingame"\n', 'what = "games"\n'), ("[traps]\n", '[traps]\nassets = ["hype"]\n')):
        assert text.count(a) == 1, a
        (tmp_path / "x.toml").write_text(text.replace(a, b))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    with pytest.raises(ValueError):
        tb.load_config(LIVE)


def test_the_unit_is_known_everywhere():
    u = "pmbot-traps-wide-live"
    svc = open(os.path.join(t.ROOT, "deploy", u + ".service")).read()
    inst = open(os.path.join(t.ROOT, "deploy", "install_units.sh")).read()
    once, auto = (re.search(rf'(?m)^{k}="([^"]*)"', inst).group(1).split() for k in ("START_ONCE", "AUTOSTART"))
    assert f"ConditionPathExists=!__REPO__/data/state/off-{u}\n" in svc and u in ops.BOT_UNITS and u in once and u in auto and "KillSignal=SIGINT" in svc and "EnvironmentFile" in svc
    assert "--config config/traps_wide_live.toml --live\n" in svc
    for f in ("install_units.sh", "autoupdate.sh"):
        assert f" {u} " in open(os.path.join(t.ROOT, "deploy", f)).read()
    assert ops.bot_paths(u) == ("data/journal-traps-wide-live", "data/state/traps_wide_live/risk.json", "live")
    lim = notify.limits(u)
    assert "лесенка из 3 заявок по 4–10$" in lim and "5000 заявок" in lim and "не больше 60$ (один обвал может добавить до 24$)" in lim and "−30$" in lim
