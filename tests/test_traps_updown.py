"""The bids of "Ловушки: во время игры" in the short "Up or Down" markets of thin coins and commodities (what = "ingame" with `assets`, reports/182)."""
import json
import os
import re

import pytest

import test_traps as t
import test_traps_ingame as ti
from pmbot import notify, ops
from pmbot import traps as T
from pmbot.bot import bookfeed as bf
from pmbot.bot import traps as tb
from test_traps import NOW, Clock, Feed, J, run, steps

LIVE = os.path.join(t.ROOT, "config", "traps_updown_live.toml")


def ud(slug, **kw):
    """A short market as Gamma gives it."""
    return {**t.gamma_market(1), "conditionId": "0x" + slug, "clobTokenIds": json.dumps(["u-" + slug, "d-" + slug]), "outcomes": '["Up", "Down"]', "slug": slug, "question": slug, "volumeNum": None,
            "endDate": "2026-12-25T12:05:00Z", **kw}


def make(tmp_path, windows=((0, 300),), at=(.50, .52), **kw):
    """The live bot with one market per window (seconds from now), its broker talks to an imitated exchange."""
    ck, cl, j = Clock(), t.Client(), J()
    cfg = tb.load_config(LIVE, live_flag=True)
    cfg.traps.rungs = [[.12, 10.0], [.06, 10.0], [.03, 10.0]]                                    # the sizes these tests were written for; the live ones are looked at in test_the_live_limits
    cfg.traps.poll_s, cfg.traps.watch, cfg.traps.patience_s = 0.0, False, .05                    # a bot that follows the stream by itself; since reports/200 the live one leaves that to watch.py (tests/test_watch.py)
    for k, v in kw.items():
        setattr(cfg.traps, k, v)
    cfg.traps.yields_to = str(tmp_path / "ingame" / "wants.json")
    cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j")
    b = tb.Traps(cfg, j, broker=ti.real_broker(cfg, cl, ck, j), clock=ck, get=None)
    b.feed = Feed(b)
    for i, (a, e) in enumerate(windows, 1):
        m = T.market_of(ud(f"hype-updown-5m-{i}"), {"slug": f"w{i}"}, ())
        b.M[m["cid"]] = {**m, "start": NOW + a - 900, "end": NOW + e, "typ": "5m", "fam": "hype", "ev": m["slug"]}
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


def resting(cl):
    return sorted((v["asset_id"][:1], float(v["price"]), float(v["size"])) for v in cl.open.values())


def test_the_windows_that_are_open_or_open_soon():
    s = T.updown_slugs(NOW, ["hype", "xau"], ["5m", "15m", "1h", "4h"], 900.0)          # 25 Dec 2026, 12:00 UTC
    n = int(NOW)
    assert {k for k in s if k.startswith("hype")} == {f"hype-updown-5m-{n + d}" for d in (0, 300, 600)} | {f"hype-updown-15m-{n}", f"hype-updown-1h-{n}", f"hype-updown-4h-{n}", f"hype-updown-4h-{n - 3 * 3600}"}
    assert s[f"xau-updown-15m-{n}"] == ("xau", "15m", n) and len(s) == 14
    late = T.updown_slugs(NOW + 299, ["hype"], ["5m", "1h"], 900.0)
    assert sorted(late) == [f"hype-updown-1h-{n}"] + [f"hype-updown-5m-{n + d}" for d in (0, 300, 600, 900)]
    assert f"hype-updown-1h-{n + 3600}" in T.updown_slugs(NOW + 2701, ["hype"], ["1h"], 900.0) and list(T.updown_slugs(NOW, ["hype"], ["5m"], 0.0)) == [f"hype-updown-5m-{n}"]


def test_the_markets_of_the_windows():
    n, asked = int(NOW), []
    have = {f"hype-updown-5m-{n}": {}, f"hype-updown-5m-{n + 300}": {"acceptingOrders": False}, f"hype-updown-5m-{n + 600}": {"closed": True}, f"hype-updown-15m-{n}": {"outcomes": '["Yes", "No"]'},
            f"hype-updown-4h-{n - 10800}": {"volumeNum": "12.5"}, "not-asked": {}}

    def get(url, q):
        asked.append((url, q))
        return [ud(k, **v) for k, v in have.items()] if len(asked) == 1 else []
    U = T.fetch_updown(get, NOW, ["hype"], list(T.UPDOWN_S), chunk=4)
    assert [(m["slug"], m["fam"], m["typ"], m["start"], m["end"], m["vol"], m["ev"]) for m in U] == [
        (f"hype-updown-5m-{n}", "hype", "5m", NOW - 900, NOW + 300, 0.0, f"hype-updown-5m-{n}"), (f"hype-updown-4h-{n - 10800}", "hype", "4h", NOW - 10800 - 900, NOW + 3600, 12.5, f"hype-updown-4h-{n - 10800}")]
    assert U[0]["tok"] == [f"u-hype-updown-5m-{n}", f"d-hype-updown-5m-{n}"] and U[0]["names"] == ["Up", "Down"]
    assert [len(q["slug"]) for _, q in asked] == [4, 3] and asked[0][0].endswith("/markets") and all(q["limit"] == 100 for _, q in asked)


def test_the_bids_go_in_before_the_window_and_are_gone_before_it_ends(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path, windows=((0, 300), (1200, 1500)))
        await settle(b, ck)
        side = [(.03, 333.0), (.06, 166.0), (.12, 83.0)]
        assert resting(cl) == [(x, *y) for x in "du" for y in side]                            # only the market whose bids may rest: the other window opens in twenty minutes
        assert {v["expiration"] for v in cl.open.values()} == {int(NOW + 300 + 60)}                # the exchange takes them off a minute before that: when the window ends, also if this program is dead
        ck.t = NOW + 280
        await settle(b, ck, s=1.0)
        assert len(cl.open) == 6
        ck.t = NOW + 290.5
        await settle(b, ck, s=.1, n=1)
        assert resting(cl) == [] and not b.pos                                                   # ten seconds before the end
        ck.t = NOW + 305
        await settle(b, ck)
        assert len(cl.open) == 6 and all("w2" not in v["asset_id"] for v in cl.open.values())       # now the next window (its start - 900 s has come)
        assert {v["expiration"] for v in cl.open.values()} == {int(NOW + 1500 + 60)}
    run(go())


def test_in_the_last_minutes_an_order_gets_the_life_the_exchange_asks_for(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path, at=(.30, .72))                                             # Up 0.30: no place for the bid at 12 cents
        ck.t = NOW + 200
        await settle(b, ck)
        assert [x for x in resting(cl) if x[0] == "u"] == [("u", .03, 333.0), ("u", .06, 166.0)]
        assert all(v["expiration"] >= NOW + 200 + 180 for v in cl.open.values())                  # "invalid expiration" under three minutes
        ck.t = NOW + 220
        b.feed.set("0xhype-updown-5m-1", .55, .57)                                              # the price comes back: its place was kept, the bid does not wait for the next list
        await settle(b, ck)
        assert [x for x in resting(cl) if x[0] == "u"] == [("u", .03, 333.0), ("u", .06, 166.0), ("u", .12, 83.0)]
        ck.t = NOW + 291
        await settle(b, ck, s=.1, n=1)
        assert resting(cl) == []
    run(go())


def test_a_sweep_is_bought_and_sold_when_the_price_is_back(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        await settle(b, ck)
        oid = next(k for k, v in cl.open.items() if v["asset_id"].startswith("u-") and float(v["price"]) == .12)
        b.broker._fill(oid, b.broker.orders[oid], 83.0, .12, trade_id="t1", status="MATCHED")
        del cl.open[oid]
        p = next(iter(b.pos.values()))
        assert p["n"] == 83 and p["old"] == .50 and p["end"] == NOW + 300
        cl.shares[p["tok"]] = 83.0
        ck.t += 2
        await b.tend(p)
        assert not b.pos and b.realized == pytest.approx(83 * .48 - 83 * .12 - .04 * .48 * .52 * 83, abs=1e-3)          # at most two cents under the best bid
        assert "держим до конца окна" in j.of("probe")[0]["text"]
        await settle(b, ck)
        assert len([x for x in resting(cl) if x[0] == "u"]) == 2                                    # each price buys once
    run(go())


def test_a_bid_that_waited_for_its_turn_is_not_sent_into_a_fallen_price(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        ck.t += 5
        b.step()                                                                                    # the first pass sees the price, the three seconds begin
        ck.t += 4
        b.step()                                                                                    # six orders are on their way to the exchange, none has left yet
        assert len(b._bg) == 6 and not cl.open
        b.feed.set("0xhype-updown-5m-1", .10, .12)                                              # Up falls to 10 cents meanwhile
        while b._bg:
            await t.asyncio.sleep(0)
        assert {x[0] for x in resting(cl)} == {"d"} and b.stats["late_place"] == 3
        assert all(not x.busy and x.nx is None for x in b.sides.values()) and not j.of("order_rejected")
        b.feed.set("0xhype-updown-5m-1", .55, .57)
        await settle(b, ck)
        assert len(cl.open) == 6
    run(go())


def test_the_message_that_says_the_price_has_gone_pulls_the_bids_itself(tmp_path):
    """25 Dec 2026, 23:41:48 UTC: 207 ms after the jump of DOGE another bot sold to a bid that was to go after 300."""
    async def go():
        b, ck, cl, j = make(tmp_path)
        assert b.fast and isinstance(tb.Traps(b.cfg, j, broker=b.broker, clock=ck, get=None).feed, bf.BookFeed)
        await settle(b, ck)
        assert len(cl.open) == 6
        b.feed.set("0xhype-updown-5m-1", .24, .56)                                                  # Up 0.24 carries the bids at 6 (just) and 3 cents, not the one at 12
        for _ in range(8):
            await t.asyncio.sleep(0)                                                                # no pass of the bot, no time on the clock
        assert [x[:2] for x in resting(cl)] == [("d", .03), ("d", .06), ("d", .12), ("u", .03), ("u", .06)] and b.stats["fast_pulls"] == 1
        b.feed.set("0xhype-updown-5m-1", .55, .57)                                                  # it was only a flicker: the bid comes back after its three quiet seconds
        ck.t += 1
        await steps(b, 5)
        assert len(cl.open) == 5
        await settle(b, ck)
        assert len(cl.open) == 6
        b.feed.set("0xhype-updown-5m-1", .88, .90)                                                  # a jump: nothing of Down may stay
        for _ in range(8):
            await t.asyncio.sleep(0)
        assert {x[0] for x in resting(cl)} == {"u"} and b.stats["fast_pulls"] == 4
        await settle(b, ck)
        assert {x[0] for x in resting(cl)} == {"u"}
        slow = tb.load_config(os.path.join(t.ROOT, "config", "traps_ingame_live.toml"), live_flag=True)
        assert slow.traps.poll_s and slow.traps.pull_s                                               # the bot during games asks and waits: a Saturday is too much for the stream
    run(go())


def test_a_price_that_falls_while_the_order_is_on_its_way(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        real, gate = cl.post_order, t.asyncio.Event()

        async def post(signed):
            r = await real(signed)                                                                  # the exchange has it, the answer is not here yet
            await gate.wait()
            return r
        cl.post_order = post
        ck.t += 5
        b.step()
        ck.t += 4
        b.step()
        while not any(v["asset_id"][0] == "u" for v in cl.open.values()):
            await t.asyncio.sleep(.01)
        b.feed.set("0xhype-updown-5m-1", .10, .12)
        assert b.stats["fast_pulls"] == 0                                                           # nothing to cancel yet: no id is known
        gate.set()
        for _ in range(8):
            await steps(b, 5)
        assert {x[0] for x in resting(cl)} == {"d"} and not any(x.busy for x in b.sides.values())
    run(go())


def test_a_stream_that_is_late_is_no_stream(tmp_path):
    f = bf.BookFeed(lambda *a: None, lambda *a: None, mono=lambda: now[0])
    now, c = [100.0], bf._Conn()
    f.conns.append(c)
    msg = lambda late: json.dumps({"market": "0x1", "price_changes": [{"asset_id": "5", "price": "0.5", "side": "BUY", "best_bid": "0.42", "best_ask": "0.45"}],  # noqa: E731
                                   "timestamp": str(int((tb.time.time() - late) * 1000)), "event_type": "price_change"}, separators=(",", ":"))
    assert f.lag() == 0
    c.heard = now[0]
    f.message(msg(17), c)
    assert 16.9 < f.lag() < 17.5
    now[0] = c.heard = 100.1
    f.message(msg(0), c)
    assert f.lag() > 16                                                                             # looked at five times a second at most
    now[0] = c.heard = 100.4
    f.message(msg(0), c)
    assert f.lag() < 1
    now[0] = 106.0
    assert f.lag() == 0                                                                             # an old measurement says nothing: age() watches the silence
    f.message(msg(3))                                                                               # (without a connection: only the prices count)

    async def go():
        b, ck, cl, j = make(tmp_path)
        await settle(b, ck)
        b.feed.late = tb.LATE_S + .1
        await steps(b, 5)
        assert not cl.open and j.of("trap_gate")[-1]["why"] == "feed_late"
        b.feed.late = .1
        await settle(b, ck, n=6)
        assert len(cl.open) == 6 and j.of("trap_gate")[-1]["why"] == ""
    run(go())


def test_a_refusal_of_the_exchange_is_told_to_the_ladders_and_nobody_elses_number_is_touched(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        d = tmp_path / "ingame"
        assert os.listdir(d) == ["wants-updown.json"] and json.load(open(d / "wants-updown.json"))["wants"] == 6                                # `wants` belongs to the bot during games
        b.broker.on_full(17000)
        assert json.load(open(d / "full.json"))["total"] == 17000 and sorted(os.listdir(d)) == ["full.json", "wants-updown.json"]
        assert b.places(ck.t) is None                                                               # it does not count itself among the 20 000
    run(go())


def test_the_list_is_the_one_of_the_short_markets(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        n, asked = int(NOW), []

        def get(url, q):
            asked.append(q)
            return [ud(s) for s in q["slug"] if s.startswith("xrp-updown-5m")]
        b._get, b.nap = get, lambda s: setattr(b, "_stop", True) or t.asyncio.sleep(0)
        await b.universe_loop()
        assert sorted(m["slug"] for m in b.M.values()) == [f"xrp-updown-5m-{n + d}" for d in (0, 300, 600)] and len(b.order) == 3 * 2 * 3
        assert j.of("trap_rank")[-1]["markets"] == 3 and {s.split("-")[0] for q in asked for s in q["slug"]} == set(b.c.assets)
        b._stop, naps = False, []
        b._get, b.nap = lambda url, q: [], lambda s: naps.append(s) or setattr(b, "_stop", True) or t.asyncio.sleep(0)
        await b.result_loop()
        assert naps == [60]
    run(go())


def test_the_live_limits(tmp_path):
    c = tb.load_config(LIVE, live_flag=True)
    assert (c.traps.what, c.traps.shares, c.traps.max_positions_usd, c.traps.test_stop, c.traps.test_limit, c.live.reserve_usd) == ("ingame", 5, 40, 20, 40, 120)
    assert set(c.traps.assets) == T.UPDOWN_THIN and not set(c.traps.assets) & {"btc", "eth", "sol"} and c.traps.gap == .20 and c.traps.back == .9
    assert c.traps.poll_s == .25 and c.traps.watch and c.traps.pull_s == c.traps.patience_s == 0 and c.traps.feed_max_age_s <= 12 and c.traps.stop_s == 10
    others = [tb.load_config(os.path.join(t.ROOT, "config", f), live_flag=True) for f in ("traps_live.toml", "traps_games_live.toml", "traps_ingame_live.toml")]
    assert not {c.state_file, c.journal_dir} & {x for o in others for x in (o.state_file, o.journal_dir)} and c.traps.yields_to == os.path.dirname(others[2].state_file) + "/wants.json"
    src = open(os.path.join(t.ROOT, "pmbot", "bot", "traps.py")).read()
    gap = float(re.search(r"PLACE_GAP_S = ([0-9.]+)", src).group(1))
    assert c.traps.rungs == [[.12, 5.0], [.06, 5.0], [.03, 5.0]] and c.traps.test_since > "2026-12-26" and gap == .085                    # the second start (reports/199): half the dollars, its own count of losses
    every = [c] + [tb.load_config(os.path.join(t.ROOT, "config", f"traps{x}_live.toml"), live_flag=True) for x in ("", "_games", "_ingame", "_mid", "_top")]
    assert c.traps.pace == 2 and tb.HOT * c.live.max_orders_hour > 3600 * c.traps.pace and sum(x.traps.pace for x in every) < 40          # all six live bots together under the pace of the exchange
    text = open(LIVE).read()
    for a, b in (("max_bids = 1000", "max_bids = 1201"), ("\nshares = 5\n", "\nshares = 6\n"), ("max_positions_usd = 40.0", "max_positions_usd = 61.0"), ("test_stop = 20.0", "test_stop = 31.0"), ("test_limit = 40.0", "test_limit = 61.0"),
                 ("max_event = 2 ", "max_event = 3 "), ("max_event_positions = 2", "max_event_positions = 3"), ("reserve_usd = 120.0", "reserve_usd = 50.0"), ("[0.12, 5.0]", "[0.12, 21.0]"), ("gap = 0.20", "gap = 0.15"),
                 ("max_resting_usd = 12000.0", "max_resting_usd = 4000.0"), ("poll_s = 0.25 ", "poll_s = 0.1 "), ("poll_s = 0.25 ", "poll_s = 0.0 "), ("patience_s = 0.0 ", "patience_s = 0.5 "), ("watch = true ", "watch = false "), ('assets = ["xau"', 'assets = ["btc", "xau"'), ('"hype", "bnb"', '"hype", "hype"'), ('"4h"]', '"1d"]'), ("ahead_s = 900.0", "ahead_s = 90000.0"),
                 ("stop_s = 10.0", "stop_s = 0.0"), ('what = "ingame"\n', 'what = "games"\n')):
        assert text.count(a) == 1, a
        (tmp_path / "x.toml").write_text(text.replace(a, b))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    with pytest.raises(ValueError):
        tb.load_config(LIVE)
    text = open(os.path.join(t.ROOT, "config", "traps_ingame_live.toml")).read()                       # thousands of markets are not asked four times a second
    (tmp_path / "x.toml").write_text(text.replace("\npoll_s = 1.0 ", "\npoll_s = 0.25 "))
    with pytest.raises(ValueError):
        tb.load_config(str(tmp_path / "x.toml"), live_flag=True)


def test_the_unit_is_known_everywhere():
    u = "pmbot-traps-updown-live"
    svc = open(os.path.join(t.ROOT, "deploy", u + ".service")).read()
    inst = open(os.path.join(t.ROOT, "deploy", "install_units.sh")).read()
    once, auto = (re.search(rf'(?m)^{k}="([^"]*)"', inst).group(1).split() for k in ("START_ONCE", "AUTOSTART"))
    assert f"ConditionPathExists=!__REPO__/data/state/off-{u}\n" in svc and u in ops.BOT_UNITS and u in once and u in auto and "KillSignal=SIGINT" in svc and "EnvironmentFile" in svc
    assert "--config config/traps_updown_live.toml --live\n" in svc
    for f in ("install_units.sh", "autoupdate.sh"):
        assert f" {u} " in open(os.path.join(t.ROOT, "deploy", f)).read()
    assert ops.bot_paths(u) == ("data/journal-traps-updown-live", "data/state/traps_updown_live/risk.json", "live")
    lim = notify.limits(u)
    assert "по 3 дешёвые заявки на 5$" in lim and "1000 заявок" in lim and "не больше 40$ (один обвал может добавить до 15$)" in lim and "−20$" in lim
