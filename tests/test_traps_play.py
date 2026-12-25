""" "Ловушки: в игре" (pmbot/traps_play.py, pmbot/bot/traps_play.py, reports/177): the bids follow the rule that was tested, the money limits hold, orders are only ever cancelled by id."""
import asyncio
import json
import os
import re

import pytest

from pmbot import traps_play as G
from pmbot.bot import traps as tb
from pmbot.bot import traps_play as gb
from test_maker_live import ENV, OK_GEO, WALLET, J, trade
from test_traps import NOW, Client, Clock, Feed, Taker, steps

ROOT = os.path.join(os.path.dirname(__file__), "..")
PAPER, LIVE = (os.path.join(ROOT, "config", f) for f in ("traps_play.toml", "traps_play_live.toml"))
START = "2026-12-25 11:50:00+00"               # ten minutes before NOW


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------------------------------------ the markets
def gamma_market(i, **kw):
    return {"conditionId": f"0xc{i}", "clobTokenIds": json.dumps([f"y{i}", f"n{i}"]), "outcomes": '["A", "B"]', "slug": f"m{i}", "question": f"Market {i}?", "active": True, "closed": False,
            "acceptingOrders": True, "enableOrderBook": True, "endDate": "2026-12-25T11:50:00Z", "volumeNum": 10, "bestBid": .5, "bestAsk": .52, "orderPriceMinTickSize": 0.01, "orderMinSize": 5,
            "feeSchedule": {"rate": 0.05}, "gameStartTime": START, "sportsMarketType": "totals", **kw}


def event(slug, tags, ms, **kw):
    return {"slug": slug, "tags": [{"slug": t} for t in tags], "endDate": "2026-12-25T11:50:00Z", "startTime": "2026-12-25T11:50:00Z", "markets": ms, "volume": 100, **kw}


def test_only_matches_that_are_on_or_about_to_start():
    pages = [{"events": [event("epl-ars-che-2026-12-25", ["sports", "soccer", "games"], [gamma_market(1), gamma_market(2, closed=True), gamma_market(3, gameStartTime="2026-12-25 08:59:00+00")]),
                         event("epl-ars-che-2026-12-25-exact-score", ["sports", "soccer", "games"], [gamma_market(4, sportsMarketType="soccer_exact_score")]),
                         event("btc-updown-15m-1798200000", ["crypto", "games"], [gamma_market(5)])], "next_cursor": "x"},
             {"events": [event("cs2-a-b-2026-12-25", ["esports"], [gamma_market(6, gameStartTime=None)], gameId=7), event("who-wins-the-cup", ["sports"], [gamma_market(7)]),
                         event("nba-x-y-2026-12-25", ["games", "basketball"], [gamma_market(8, gameStartTime="2026-12-25 12:30:00+00"), gamma_market(9, gameStartTime="broken")])], "next_cursor": None}]
    asked = []

    def get(url, q):
        asked.append(q)
        return pages[len(asked) - 1]
    U = {m["slug"]: m for m in G.fetch_games(get, NOW, 720, 3 * 3600, pause=0)}
    assert list(U) == ["m1", "m4", "m6"] and asked[0]["start_time_min"] == "2026-12-25T09:00:00Z" and asked[0]["start_time_max"] == "2026-12-25T12:12:00Z" and asked[1]["after_cursor"] == "x"
    assert U["m1"]["ev"] == U["m4"]["ev"] == "epl-ars-che-2026-12-25" and U["m1"]["start"] == NOW - 600 and U["m6"]["start"] == NOW - 600      # one match, all its events
    assert (U["m1"]["sport"], U["m6"]["sport"], U["m4"]["what"]) == ("soccer", "esports", "soccer_exact_score")


def test_places_go_where_the_study_found_the_money():
    Y = G.load_yield()
    m = lambda sport, what="", start=NOW - 600: {"sport": sport, "what": what, "start": start}  # noqa: E731
    s = lambda *a, **k: G.score(Y, m(*a, **k), NOW)  # noqa: E731
    assert s("esports", "child_moneyline") > s("tennis", "moneyline") > s("soccer", "moneyline") > s("soccer", "soccer_exact_score") > s("other", "spreads") > 0
    assert s("soccer", "a new kind") == Y["soccer"][0] and s("soccer", "moneyline", start=NOW - 7200) < .1 < s("basketball", "points", start=NOW - 7200)
    assert s("esports", start=NOW - 7199) == Y["esports"][0] and len(Y) > 50 and all(len(v) == 2 for v in Y.values())


def test_the_price_before_the_fall():
    H = [(100., .50, .52), (110., .47, .52), (110.3, .06, .60), (110.4, .0, 1.)]
    assert G.highest(H, 0, 108.4) == .50                                       # what stood at that moment counts, although it was said long before
    assert G.highest(H, 0, 110.1) == .47 and G.highest(H, 0, 110.4) == 0 and G.highest(H, 1, 108.4) == .48 and G.highest((), 0, 1.) == 0


# ------------------------------------------------------------------------------------------------ the bot
class GameFeed(Feed):
    """Tells the book of a market as soon as it is followed, like the real one."""
    ids = {}

    def want(self, ids):
        new, self.ids = [c for c in ids if c not in self.ids], ids
        for c in new:
            if c in self.top:
                self.bot.on_best(c, *self.top[c])


def make(tmp_path, live=False, n=2, client=None, clock=None, **kw):
    """A bot with n markets of two matches at 0.50 / 0.52, on since ten minutes, their books known for a while."""
    cfg = gb.load_config(LIVE if live else PAPER, live_flag=live)
    for k, v in {"ramp_from": 1000, **kw}.items():
        setattr(cfg.traps, k, v)
    cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j")
    ck, j = clock or Clock(), J()
    if live:
        br = gb.PlayBroker(cfg.live, max_bids=cfg.traps.max_bids, need_usd=cfg.traps.max_positions_usd, journal=j, client=client or Client(), geoblock_get=OK_GEO, env=ENV, clock=ck)
        br.stream_ok, br.hb_ok_at, br.balance_usd, br.wallet = True, float("inf"), 300.0, WALLET.lower()
        br.taker = Taker(br.client)
    else:
        br = tb.PaperTraps(cfg.live, journal=j, delay_s=0, clock=ck)
    b = gb.PlayTraps(cfg, j, broker=br, clock=ck, get=None)
    b.feed = GameFeed(b)
    b.M = {f"0xc{i}": G.market_of(gamma_market(i), event(f"epl-{'ab'[i % 2]}-x-2026-12-25", ["soccer", "games"], []), {"soccer", "games"}) for i in range(1, n + 1)}
    b.tok = {t: (c, s) for c, m in b.M.items() for s, t in enumerate(m["tok"])}
    for c in b.M:
        b.feed.set(c, .50, .52)
    ck.t += 5
    b.rank()
    return b, ck, j


def have(b):
    return sorted((o.key, o.side, round(o.price, 2), o.size) for k, o in b.broker.orders.items() if k not in b.broker.sells)


def test_two_bids_on_each_side_while_the_best_is_far_above(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=1)
        await steps(b)
        all4 = [("m1", "D", .05, 40), ("m1", "D", .10, 20), ("m1", "U", .05, 40), ("m1", "U", .10, 20)]
        assert have(b) == all4
        b.feed.set("0xc1", .29, .72)                                           # 29 cents: too close to 10, far enough from 5; the other side stands at 28
        assert b.wake.is_set()
        await steps(b)
        assert have(b) == [("m1", "D", .05, 40), ("m1", "U", .05, 40)]
        b.feed.set("0xc1", .19, .72)
        await steps(b)
        assert have(b) == [("m1", "D", .05, 40)]
        b.feed.set("0xc1", .60, .62)                                           # back: placed again once it has stood there for three seconds
        b.rank()
        await steps(b)
        assert ("m1", "U", .05, 40) not in have(b)
        ck.t += 3.1
        await steps(b)
        assert have(b) == all4
        b.feed.set("0xc1", .985, .99)                                          # as good as decided: nothing rests there
        ck.t += 1
        b.rank()
        await steps(b)
        assert not have(b)
        b.feed.set("0xc1", .0, 1.0)                                            # an empty book
        await steps(b)
        assert not have(b)
    run(go())


def test_bids_only_while_the_match_is_on(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=2)
        start = b.M["0xc1"]["start"]
        ck.t = start + .5                                                      # the exchange has just emptied the books
        b.since.clear()
        for c in b.M:
            b.feed.set(c, .50, .52)
        b.rank()
        await steps(b)
        assert not b.order and not have(b)
        assert set(b.feed.ids) == {"0xc1", "0xc2"}                             # but they are read already
        ck.t = start + 4
        b.rank()
        await steps(b)
        assert len(have(b)) == 8
        b.M["0xc2"]["gone"] = True                                             # closed by the exchange
        b.rank()
        await steps(b)
        assert {x[0] for x in have(b)} == {"m1"}
        ck.t = start + 3 * 3600 + 1
        b.rank()
        await steps(b)
        assert not have(b) and not b.feed.ids and not b.sides and not b.hist and not b.since
    run(go())


def test_a_sweep_fills_both_bids_once_and_is_offered_at_the_old_best(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=2)
        await steps(b)
        b.feed.set("0xc1", .07, .52)                                           # the book is swept ...
        b.on_trade("0xc1", 0, "SELL", .10, 500, 0)                             # at our price: maybe not ours, not counted
        assert not b.pos
        b.on_trade("0xc1", 0, "SELL", .08, 30, 0)                              # ... through the 10 cents
        b.on_trade("0xc1", 1, "BUY", .97, 25, 0)                               # and buying the other side at 97 = selling this one at 3: 25 shares, given out once
        await steps(b)
        p = b.pos["0xc1|0"]
        assert p["n"] == 45 and p["paid"] == pytest.approx(20 * .10 + 25 * .05) and p["target"] == .50 and b.bets == 1 and p["fam"] == "soccer" and p["play_min"] == 10.1
        assert {x[0] for x in have(b)} == {"m2"}                               # nothing else in that market until it is sold
        await b.tend(p)
        ask = [o for k, o in b.broker.orders.items() if k in b.broker.sells]
        assert [(o.price, o.size) for o in ask] == [(.50, 45)]
        b.on_trade("0xc1", 0, "BUY", .51, 20, 0)
        assert p["n"] == 25
        b.on_trade("0xc1", 0, "BUY", .55, 99, 0)
        s = j.of("settle")[0]
        assert not b.pos and s["pnl"] == pytest.approx(45 * .50 - 20 * .10 - 25 * .05) and s["how"] == "ask"
        b.feed.set("0xc1", .50, .52)
        b.rank()
        ck.t += 4
        await steps(b)
        assert len(have(b)) == 8
    run(go())


def test_one_trade_is_not_given_to_two_bids(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=1)
        await steps(b)
        b.on_trade("0xc1", 0, "SELL", .02, 6, 0)                               # through both prices, but only 6 shares: the better price gets them
        assert b.pos["0xc1|0"]["n"] == 6 and b.pos["0xc1|0"]["paid"] == pytest.approx(.60)
    run(go())


def test_what_nobody_buys_back_is_held_to_the_payout(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=1)
        await steps(b)
        b.on_trade("0xc1", 1, "SELL", .01, 1000, 0)
        p = b.pos["0xc1|1"]
        assert p["n"] == 60 and p["target"] == .48 and p["name"] == "B"
        asked = []

        def get(url, q):
            asked.append(q)
            return [{"closed": True, "outcomePrices": '["0", "1"]', "umaResolutionStatus": "resolved"}]
        b._get, b.nap = get, lambda s: stop(s)

        async def stop(s):
            b._stop = True
            assert s == 120
        await b.result_loop()
        assert not b.pos and b.realized == pytest.approx(60 - 4.0) and asked[0]["condition_ids"] == "0xc1" and j.of("settle")[0]["how"] == "result"
    run(go())


def test_three_positions_a_match_are_enough(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=8, max_event_positions=3)
        await steps(b, 8)
        for i in (2, 4, 6):                                                    # the match with the even numbers
            b.on_trade(f"0xc{i}", 0, "SELL", .01, 1000, 0)
        b.rank()
        await steps(b)
        assert {x[0] for x in have(b)} == {"m1", "m3", "m5", "m7"}
    run(go())


def test_live_limits(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=40, max_event_positions=99)
        await steps(b, 40)
        cl = b.broker.client
        assert len(cl.open) == 120 and {(o["price"], o["size"], o["side"], o["post_only"]) for o in cl.open.values()} == {("0.10", "20.00", "BUY", True), ("0.05", "40.00", "BUY", True)}
        assert max(sum(o["asset_id"] in b.M[c]["tok"] for c in b.M if b.M[c]["ev"] == e for o in cl.open.values()) for e in {m["ev"] for m in b.M.values()}) == 60      # 60 of one match
        n = 0
        while not b.why and n < 40:                                            # one sweep after another, faster than anything
            k, o = next((k, o) for k, o in b.broker.orders.items() if o.side == "U" and round(o.price, 2) == .10)
            n += 1
            cl.open.pop(k)
            b.broker.handle_trade(trade(f"t{n}", "MATCHED", (k, 20, .10, WALLET, o.token)))
            await steps(b, 2)
        assert b.why == "positions_full" and 38 < b.open_cost() <= 40 and not cl.open
        assert "сработала ловушка в игре" in j.of("probe")[0]["text"] and "по 0.10, продаём по 0.50" in j.of("probe")[0]["text"]
    run(go())


def test_the_test_stops_for_good_at_its_loss(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=30, max_event_positions=99)
        await steps(b, 30)
        n = 0
        while not b.stopped and n < 30:
            k, o = next((k, o) for k, o in b.broker.orders.items() if o.side == "U" and round(o.price, 2) == .10)
            n += 1
            b.broker.handle_trade(trade(f"t{n}", "MATCHED", (k, 20, .10, WALLET, o.token)))
            p = next(iter(b.pos.values()))
            b.sold(p, 20, 0.0, 0.0, "result")
            await steps(b, 2)
        assert n == 8 and "«Ловушек в игре»" in b.stopped and len(j.of("kill")) == 1 and not have(b)
    run(go())


def test_the_broker_refuses_anything_dearer_than_ten_cents(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=1)
        assert await b.broker.place_bid("y1", "m1", "U", .11, 5) is None and await b.broker.place_bid("y1", "m1", "U", .05, 41) is None and not b.broker.client.open
        assert await b.broker.place_bid("y1", "m1", "U", .05, 40)
    run(go())


def test_restart_keeps_positions_and_their_sale(tmp_path):
    async def go():
        b, ck, j = make(tmp_path, n=2)
        await steps(b)
        b.on_trade("0xc1", 0, "SELL", .01, 1000, 0)
        c, _, _ = make(tmp_path, n=2, clock=ck)
        assert c.pos["0xc1|0"]["n"] == 60 and c.pos["0xc1|0"]["target"] == .50 and set(c.left) >= {"y1", "y2"}
        c.M = {"0xc1": {"cid": "0xc1", "tok": ["y1", "n1"], "slug": "m1", "ev": "e", "min": 5.0}}        # what run() rebuilds from a position: no start is known
        c.rank()
        assert not c.order and set(c.feed.ids) == {"0xc1"}
    run(go())


def test_the_list_is_read_again_and_closed_markets_get_no_bid(tmp_path, monkeypatch):
    async def go():
        b, ck, j = make(tmp_path, n=2)
        M, calls = dict(b.M), []

        def fetch(get, now, before_s, after_s):
            calls.append((before_s, after_s))
            return list(M.values()) if len(calls) == 1 else [M["0xc1"]]
        monkeypatch.setattr(G, "fetch_games", fetch)
        n = [0]

        async def nap(s):
            assert s == 5.0
            n[0] += 1
            ck.t += 5 if n[0] < 3 else 300
            b._stop = n[0] >= 4
        b.nap = nap
        await b.universe_loop()
        assert calls == [(720, 10800)] * 2 and b.M["0xc2"]["gone"] and "gone" not in b.M["0xc1"] and {k[0] for k in b.order} == {"0xc1"}
        assert b.tok["y2"] == ("0xc2", 0)                                      # a fill that is told late still finds its market
        r = j.of("trap_rank")
        assert len(r) == 2 and r[0]["playing"] == 2 and r[0]["sports"] == {"soccer": 8} and os.path.exists(b.cfg.state_file)
    run(go())


def test_live_config_is_a_small_test_and_the_paper_twin_has_the_same_rule(tmp_path):
    c, p = gb.load_config(LIVE, live_flag=True), gb.load_config(PAPER)
    t = c.traps
    assert (t.usd, t.max_bids, t.max_event, t.max_event_positions, t.max_positions_usd, t.test_stop, t.test_limit) == (2, 400, 60, 3, 40, 15, 40) and c.live.reserve_usd == 120
    assert p.mode == "paper" and p.state_file != c.state_file and p.journal_dir != c.journal_dir and p.state_file != tb.load_config(PAPER.replace("traps_play", "traps")).state_file
    assert all(getattr(p.traps, k) == getattr(t, k) for k in "rungs usd start_s after_h hi look_s min_yield hold_h".split())
    for path, flag in ((LIVE, False), (PAPER, True)):
        with pytest.raises(ValueError):
            gb.load_config(path, live_flag=flag)
    text = open(LIVE).read()
    for a, bad in (("usd = 2.0", "usd = 2.1"), ("max_bids = 400", "max_bids = 1001"), ("max_event = 60", "max_event = 61"), ("max_event_positions = 3", "max_event_positions = 4"),
                   ("max_positions_usd = 40.0", "max_positions_usd = 41.0"), ("test_stop = 15.0", "test_stop = 16.0"), ("test_limit = 40.0", "test_limit = nan"), ("[0.10, 3.0]", "[0.11, 3.0]"),
                   ("[0.10, 3.0]", "[0.10, 2.0]"), ("[0.10, 3.0]", "[0.05, 5.0]"), ("max_shares = 40", "max_shares = 50"), ("reserve_usd = 120.0", "reserve_usd = 50.0"), ("ttl_s = 7200", "ttl_s = 90000"),
                   ("after_h = 3.0", "after_h = 9.0"), ("hold_h = 72.0", "hold_h = 72.0\ntypo = 1")):
        f = tmp_path / "bad.toml"
        assert a in text
        f.write_text(text.replace(a, bad, 1))
        with pytest.raises(ValueError):
            gb.load_config(str(f), live_flag=True)


def test_the_whole_run_starts_works_and_leaves_nothing(tmp_path, monkeypatch):
    async def go():
        b, ck, j = make(tmp_path, live=True, n=3)
        cl = b.broker.client
        cl.open["old"] = {"asset_id": "y1", "price": "0.05", "size": "40.00", "side": "BUY"}
        cl.open["other bot"] = {"asset_id": "btc", "price": "0.95", "size": "5.00", "side": "BUY"}
        b.left = ["y1"]
        M, b.M = list(b.M.values()), {}
        monkeypatch.setattr(G, "fetch_games", lambda get, now, before_s, after_s: M)

        async def start():
            b.broker.hb_ok_at = float("inf")
            return True
        b.broker.start = start
        import time as _t
        t0 = _t.time()
        b.clock = b.broker.clock = lambda: NOW + (_t.time() - t0) * 100        # a hundred times faster
        task = asyncio.create_task(b.run())
        for _ in range(300):
            await asyncio.sleep(.02)
            if len(cl.open) == 13:
                break
        assert len(cl.open) == 13 and "old" not in cl.open and j.of("start")[0]["rungs"] == [[.10, 3.0], [.05, 4.0]]
        b._stop = True
        await asyncio.wait_for(task, 20)
        assert set(cl.open) == {"other bot"} and j.of("stopped") and not any("cancel_all" in str(c) or c == "hb" for c in cl.calls)
    run(go())


def test_the_paper_unit_is_known_everywhere_and_the_live_one_is_not_started():
    from pmbot import notify, ops
    inst, auto = (open(os.path.join(ROOT, "deploy", f)).read() for f in ("install_units.sh", "autoupdate.sh"))
    once, boot = (re.search(rf'(?m)^{k}="([^"]*)"', inst).group(1).split() for k in ("START_ONCE", "AUTOSTART"))
    p, svc = "pmbot-traps-play", open(os.path.join(ROOT, "deploy", "pmbot-traps-play.service")).read()
    assert "--live" not in svc and "EnvironmentFile" not in svc and "--config config/traps_play.toml" in svc and f"ConditionPathExists=!__REPO__/data/state/off-{p}\n" in svc
    assert p in once and p in boot and p in ops.BOT_UNITS and f" {p} " in inst and f" {p} " in auto and p in notify.BOTS and not ops.unit_is_live(p)
    assert ops.bot_paths(p) == ("data/journal-traps-play", "data/state/traps_play/risk.json", "paper")
    assert not any(x.startswith("pmbot-traps-play-live") for x in once + boot)                                  # real money only on the owner's word


def test_the_runner_takes_the_bot_from_the_config():
    import importlib.util
    spec = importlib.util.spec_from_file_location("run_traps_kind", os.path.join(ROOT, "scripts", "run_traps.py"))
    rt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rt)
    kinds = {f: rt.kind(os.path.join(ROOT, "config", f + ".toml")) for f in ("traps", "traps_live", "traps_games", "traps_games_live", "traps_play", "traps_play_live")}
    assert {f: k[0] for f, k in kinds.items()} == {"traps": "quiet", "traps_live": "quiet", "traps_games": "games", "traps_games_live": "games", "traps_play": "play", "traps_play_live": "play"}
    assert kinds["traps_play"][1:] == (gb.PlayTraps, gb.load_config) and kinds["traps_games_live"][1:] == (tb.Traps, tb.load_config)
    with pytest.raises(ValueError):
        tb.load_config(PAPER)                                                  # the other bot refuses this config
