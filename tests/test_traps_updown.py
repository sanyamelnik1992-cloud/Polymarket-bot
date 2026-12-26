"""The bids of "Ловушки: во время игры" in the short "Up or Down" markets of thin coins and commodities (what = "ingame" with `assets`, reports/182)."""
import json
import os
import re

import pytest

import test_traps as t
import test_traps_ingame as ti
from pmbot import notify, ops
from pmbot import traps as T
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


def test_a_bid_goes_a_tenth_of_a_second_after_the_price_came_down_to_it(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        await settle(b, ck)
        assert len(cl.open) == 6
        ck.t += .5
        b.feed.set("0xhype-updown-5m-1", .28, .30)                                              # Up 0.28: 16 cents over the bid at 12, the other two may stay
        ck.t += .003
        await steps(b, 4)
        assert len(cl.open) == 6                                                                # maybe only a flicker
        b.feed.set("0xhype-updown-5m-1", .50, .52)
        ck.t += .2
        await steps(b, 4)
        assert len(cl.open) == 6                                                                # it was one
        b.feed.set("0xhype-updown-5m-1", .28, .30)
        ck.t += .003
        await steps(b, 4)
        ck.t += .102
        await steps(b, 4)
        assert [x[1] for x in resting(cl) if x[0] == "u"] == [.03, .06] and len([x for x in resting(cl) if x[0] == "d"]) == 3
        ck.t += .5
        b.feed.set("0xhype-updown-5m-1", .02, .04)
        ck.t += .105
        await steps(b, 4)
        assert [x for x in resting(cl) if x[0] == "u"] == []
        v = b.speed()
        assert v["n"] == 3 and v["react"] == 5.0 and v["react95"] == 5.0
        assert (b.pause, b.idle) == (.004, .02)                                                  # the clock of a pull does not wait for the next news
        b.feed.set("0xhype-updown-5m-1", .50, .52)                                              # back: three quiet seconds first
        await settle(b, ck, s=.9, n=3)
        assert [x for x in resting(cl) if x[0] == "u"] == []
        await settle(b, ck, s=.9, n=4)
        assert len(cl.open) == 6
    run(go())


def test_the_stream_tells_how_late_it_is(monkeypatch):
    seen = []
    f = tb.BookFeed(lambda *a: seen.append(a), None)
    f.want({"m": ("111", "222")})
    f.stats["changes"] = 48
    monkeypatch.setattr("pmbot.bot.bookfeed.time.time", lambda: 1798230421.220)
    raw = '{"market":"0x01","price_changes":[{"asset_id":"111","price":"0.55","size":"213","side":"BUY","hash":"","best_bid":"0.56","best_ask":"0.57","seq":42849}],"timestamp":"1798230421189","event_type":"price_change"}'
    f.message(raw)
    assert not f.late and seen == [("m", .56, .57)]
    f.message(raw)
    assert [round(x, 3) for x in f.late] == [.031]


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


def test_a_refusal_of_the_exchange_is_told_to_the_ladders_and_nobody_elses_number_is_touched(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        d = tmp_path / "ingame"
        assert not d.exists()                                                                       # `wants` belongs to the bot during games
        b.broker.on_full(17000)
        assert json.load(open(d / "full.json"))["total"] == 17000 and os.listdir(d) == ["full.json"]
        assert b.places(ck.t) is None                                                               # it does not count itself among the 12 000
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
    assert (c.traps.what, c.traps.shares, c.traps.max_positions_usd, c.traps.test_stop, c.traps.test_limit, c.live.reserve_usd) == ("ingame", 5, 60, 30, 60, 120)
    assert set(c.traps.assets) == T.UPDOWN_THIN | T.UPDOWN_FAST and "btc" not in c.traps.assets and c.traps.gap == .20 and c.traps.back == .9
    assert (c.traps.poll_s, c.traps.pull_s, c.traps.feed_max_age_s, c.traps.stop_s) == (0, .1, 3, 10)
    b = tb.Traps(c, J(), broker=tb.PaperTraps(c.live, journal=J(), clock=Clock()), clock=Clock(), get=None)
    assert isinstance(b.feed, tb.BookFeed) and b.pause <= .005                                       # it hears every change and does not sleep over it
    others = [tb.load_config(os.path.join(t.ROOT, "config", f), live_flag=True) for f in ("traps_live.toml", "traps_games_live.toml", "traps_ingame_live.toml")]
    assert not {c.state_file, c.journal_dir} & {x for o in others for x in (o.state_file, o.journal_dir)} and c.traps.yields_to == os.path.dirname(others[2].state_file) + "/wants.json"
    src = open(os.path.join(t.ROOT, "pmbot", "bot", "traps.py")).read()
    gap = float(re.search(r"PLACE_GAP_S = ([0-9.]+)", src).group(1))
    assert tb.HOT * c.live.max_orders_hour > 3600 / gap / tb.Traps.PACE["updown"] and sum(1 / gap / x for x in tb.Traps.PACE.values()) < 40          # all four bots together under the pace of the exchange
    text = open(LIVE).read()
    for a, b in (("max_bids = 1000", "max_bids = 1201"), ("\nshares = 5\n", "\nshares = 6\n"), ("max_positions_usd = 60.0", "max_positions_usd = 61.0"), ("test_stop = 30.0", "test_stop = 31.0"), ("test_limit = 60.0", "test_limit = 61.0"),
                 ("max_event = 2 ", "max_event = 3 "), ("max_event_positions = 2", "max_event_positions = 3"), ("reserve_usd = 120.0", "reserve_usd = 50.0"), ("[0.12, 10.0]", "[0.12, 11.0]"), ("gap = 0.20", "gap = 0.15"),
                 ("max_resting_usd = 12000.0", "max_resting_usd = 5000.0"), ("poll_s = 0.0 ", "poll_s = 0.1 "), ("poll_s = 0.0 ", "poll_s = 0.25 "), ("pull_s = 0.1 ", "pull_s = 0.3 "), ("feed_max_age_s = 3.0", "feed_max_age_s = 6.0"),
                 ('assets = ["xau"', 'assets = ["btc", "xau"'), ('"hype", "bnb"', '"hype", "hype"'), ('"4h"]', '"1d"]'), ("ahead_s = 900.0", "ahead_s = 90000.0"),
                 ("stop_s = 10.0", "stop_s = 0.0"), ('what = "ingame"\n', 'what = "games"\n')):
        assert text.count(a) == 1, a
        (tmp_path / "x.toml").write_text(text.replace(a, b))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    with pytest.raises(ValueError):
        tb.load_config(LIVE)
    slow = text.replace(', "eth", "sol"]', "]").replace("poll_s = 0.0 ", "poll_s = 0.25 ").replace("pull_s = 0.1 ", "pull_s = 0.3 ")       # as it was in the first night: still allowed, without ETH and SOL
    (tmp_path / "x.toml").write_text(slow)
    assert tb.load_config(str(tmp_path / "x.toml"), live_flag=True).traps.poll_s == .25
    text = open(os.path.join(t.ROOT, "config", "traps_ingame_live.toml")).read()                       # thousands of markets are not asked four times a second
    (tmp_path / "x.toml").write_text(text.replace("poll_s = 0.5 ", "poll_s = 0.25 "))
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
    assert "по 3 дешёвые заявки на 10$" in lim and "1000 заявок" in lim and "не больше 60$ (один обвал может добавить до 30$)" in lim and "−30$" in lim
