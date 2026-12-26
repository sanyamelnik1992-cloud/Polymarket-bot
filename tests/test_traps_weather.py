"""The cheap bids on "No" in the daily temperature markets (what = "ingame" with kinds = ["temperature"] and sides = [1], reports/208)."""
import os
import re
import time

import pytest

import test_traps as t
import test_traps_ingame as ti
from pmbot import notify, ops
from pmbot import traps as T
from pmbot.bot import traps as tb
from test_traps import NOW, WALLET, Clock, Feed, J, run, steps, trade

LIVE = os.path.join(t.ROOT, "config", "traps_weather_live.toml")
HOUR, DAY = 3600, 86400


def make(tmp_path, n=1, at=(.20, .22), **kw):
    """The live bot with n temperature markets whose day ends in ten hours, its broker talks to an imitated exchange. `at` is the book of "Yes"."""
    ck, cl, j = Clock(), t.Client(), J()
    cfg = tb.load_config(LIVE, live_flag=True)
    for k, v in kw.items():
        setattr(cfg.traps, k, v)
    cfg.traps.yields_to = str(tmp_path / "ingame" / "wants.json")
    cfg.traps.neighbours = [str(tmp_path / "quiet.json")]
    cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j")
    b = tb.Traps(cfg, j, broker=ti.real_broker(cfg, cl, ck, j), clock=ck, get=None)
    b.feed = Feed(b)
    for i in range(1, n + 1):
        m = T.market_of(t.gamma_market(i), {"slug": "highest-temperature-in-paris-on-december-27-2026" if i <= 12 else "e"}, ())
        b.M[m["cid"]] = {**m, "start": 0.0, "listed": NOW + 10 * HOUR, "end": NOW + 12 * HOUR, "typ": T.TEMP, "fam": T.TEMP, "vol": 1000.0 - i}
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
    return sorted(float(v["price"]) for v in cl.open.values() if v["side"] == "BUY" and tok in (None, v["asset_id"]))


def test_the_list_holds_the_open_temperature_markets_until_two_hours_after_the_listed_end():
    iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW + s))  # noqa: E731
    m = lambda i, end, **kw: t.gamma_market(i, endDate=iso(end), **kw)  # noqa: E731
    ev = lambda slug, ms: {"slug": slug, "tags": [{"slug": "weather"}], "endDate": iso(DAY), "markets": ms, "volume": 9e5}  # noqa: E731
    pages = [{"events": [ev("highest-temperature-in-paris-on-x", [m(1, DAY), m(2, -HOUR, volumeNum=3), m(3, -7200), m(4, DAY, closed=True), m(5, DAY, volumeNum=1000000), m(6, DAY, outcomes='["Up", "Down"]')]),
                         ev("precipitation-in-nyc-in-december", [m(7, DAY)]), {"slug": None, "markets": [m(8, DAY)]}], "next_cursor": "x"},
             {"events": [ev("lowest-temperature-in-oslo-on-x", [m(9, 3 * DAY)])], "next_cursor": None}]
    asked = []

    def get(url, q):
        asked.append(q)
        return pages[len(asked) - 1]
    U = T.fetch_temperature(get, NOW, pause=0)
    assert [(x["slug"], x["ev"], x["typ"], x["fam"], x["start"], x["listed"] - NOW, x["end"] - NOW) for x in U] == [
        ("m1", "highest-temperature-in-paris-on-x", "temperature", "temperature", 0.0, DAY, DAY + 7200), ("m2", "highest-temperature-in-paris-on-x", "temperature", "temperature", 0.0, -HOUR, HOUR),
        ("m9", "lowest-temperature-in-oslo-on-x", "temperature", "temperature", 0.0, 3 * DAY, 3 * DAY + 7200)]
    assert asked[0]["tag_slug"] == "weather" and asked[0]["end_date_min"] == iso(-7200) and asked[0]["end_date_max"] == iso(3.2 * DAY) and asked[1]["after_cursor"] == "x"
    assert not T.kind_of(["weather", "daily-temperature"]) and T.family(["weather", "daily-temperature"]) is None                      # the two other bots of this kind stay out of them


def test_only_no_gets_bids(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path, n=3)
        b.feed.set("0xc2", .85, .87)                                                                # "No" is worth 13 cents there: nothing under it
        b.feed.set("0xc3", .69, .71)                                                                # "No" 29: room under it for the bids at 6 and at 3
        assert tb.name_of(b.c) == "weather" and b.wants == 9 and {k[1] for k in b.order} == {1}       # (when the list was made all three stood at 20 / 22)
        await settle(b, ck)
        assert at(cl, "n1") == [.03, .06, .12] and not at(cl, "n2") and at(cl, "n3") == [.03, .06] and not any(at(cl, f"y{i}") for i in (1, 2, 3))
        assert sorted(float(v["size"]) for v in cl.open.values() if v["asset_id"] == "n1") == [33, 133, 266]                                   # $4, $8 and $8
        assert abs(1 / 0.085 / b.slow - .3) < 1e-9 and (tmp_path / "ingame" / "wants-weather.json").exists() and not (tmp_path / "ingame" / "wants.json").exists()
    run(go())


def test_the_bids_go_two_hours_after_the_listed_end(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        await settle(b, ck)
        assert at(cl) == [.03, .06, .12]
        ck.t = NOW + 10 * HOUR + 60                                                                 # the day is over on the paper, the market is open: they still stand (here renewed)
        await settle(b, ck, n=8)
        assert at(cl) == [.03, .06, .12] and all(v["expiration"] <= NOW + 12 * HOUR + 60 for v in cl.open.values())
        ck.t = NOW + 12 * HOUR + 1
        await settle(b, ck)
        assert not at(cl)
    run(go())


def test_a_sweep_is_bought_and_sold_when_the_price_is_back(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path)
        await settle(b, ck)
        by = {float(v["price"]): k for k, v in cl.open.items()}
        b.feed.set("0xc1", .20, .98)                                                                # one order "Yes" ran up to 98 cents: "No" is bid 2 cents, all three bids go or are bought
        b.broker.handle_trade(trade("t1", "MATCHED", (by[.12], 33, .12, WALLET, "n1")))
        b.broker.handle_trade(trade("t2", "MATCHED", (by[.06], 133, .06, WALLET, "n1")))
        p = b.pos["0xc1|1"]
        assert p["name"] == "No" and p["n"] == 166 and p["old"] == .78 and abs(p["n"] * p["price"] - 11.94) < 1e-3
        assert "0xc1|1|0.12" in b.done and "0xc1|1|0.06" in b.done                                       # each rung of a side buys once
        cl.shares["n1"] = 166.0
        cl.sell_price = .72
        b.feed.set("0xc1", .25, .28)                                                                # back at 72 of 78
        ck.t += 30
        await b.tend(p)
        assert not b.pos and b.realized > 100 and j.of("settle")[-1]["how"] == "back"
    run(go())


def test_two_markets_of_one_city_and_day_at_most(tmp_path):
    async def go():
        b, ck, cl, j = make(tmp_path, n=3)
        await settle(b, ck)
        for i in (1, 2):
            oid = next(k for k, v in cl.open.items() if v["asset_id"] == f"n{i}" and float(v["price"]) == .03)
            b.broker.handle_trade(trade(f"t{i}", "MATCHED", (oid, 100, .03, WALLET, f"n{i}")))
        await settle(b, ck)
        assert len(b.pos) == 2 and not at(cl, "n3")                                                   # one reading decides them all
    run(go())


def test_the_live_limits(tmp_path):
    c = tb.load_config(LIVE, live_flag=True)
    assert (c.traps.what, c.traps.kinds, c.traps.sides, c.traps.shares, c.traps.max_positions_usd, c.traps.test_stop, c.traps.test_limit, c.live.reserve_usd) == ("ingame", ["temperature"], [1], 5, 40, 15, 40, 100)
    assert c.traps.rungs == [[.12, 4.0], [.06, 8.0], [.03, 8.0]] and c.traps.gap == .20 and c.traps.back == .9 and c.traps.watch and c.traps.patience_s == 0 and c.traps.pull_s == 0
    every = [tb.load_config(os.path.join(t.ROOT, "config", f), live_flag=True) for f in sorted(os.listdir(os.path.join(t.ROOT, "config"))) if re.fullmatch(r"traps_\w*live\.toml|traps_live\.toml", f)]
    assert len({x.state_file for x in every}) == len({x.journal_dir for x in every}) == len(every) == 8
    run_now = [x.traps.pace for x in every if tb.name_of(x.traps) != "wide"]                        # "wide" is off since 26 Dec
    assert len(run_now) == 7 and sum(run_now) < 40 and tb.HOT * c.live.max_orders_hour > 3600 * c.traps.pace / tb.FAST
    text = open(LIVE).read()
    for a, b in (("max_bids = 1500", "max_bids = 2001"), ("\nshares = 5\n", "\nshares = 6\n"), ("max_positions_usd = 40.0", "max_positions_usd = 41.0"), ("test_stop = 15.0", "test_stop = 16.0"),
                 ("test_limit = 40.0", "test_limit = 41.0"), ("max_event_positions = 2", "max_event_positions = 3"), ("reserve_usd = 100.0", "reserve_usd = 90.0"), ("[0.12, 4.0]", "[0.12, 4.5]"),
                 ("gap = 0.20", "gap = 0.15"), ("max_resting_usd = 12000.0", "max_resting_usd = 5000.0"), ("sides = [1]", "sides = [0, 1]"), ("sides = [1]", "sides = [0]"), ("sides = [1]", "sides = []"),
                 ('\nkinds = ["temperature"]\n', '\nkinds = ["temperature", "crypto"]\n'), ('\nkinds = ["temperature"]\n', '\nkinds = ["weather"]\n'), ("pace = 0.3 ", "pace = 0.2 "),
                 ('neighbours = ["data/state/traps_live/risk.json", "data/state/traps_wide_live/risk.json"]', "neighbours = []"), ('\nwhat = "ingame"\n', '\nwhat = "games"\n')):
        assert text.count(a) == 1, a
        (tmp_path / "x.toml").write_text(text.replace(a, b))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    with pytest.raises(ValueError):
        tb.load_config(LIVE)


def test_the_unit_is_known_everywhere_and_a_human_starts_it():
    u = "pmbot-traps-weather-live"
    svc = open(os.path.join(t.ROOT, "deploy", u + ".service")).read()
    inst = open(os.path.join(t.ROOT, "deploy", "install_units.sh")).read()
    once, auto = (re.search(rf'(?m)^{k}="([^"]*)"', inst).group(1).split() for k in ("START_ONCE", "AUTOSTART"))
    assert f"ConditionPathExists=!__REPO__/data/state/off-{u}\n" in svc and u in ops.BOT_UNITS and u in auto and not any(x.split("@")[0] == u for x in once)
    assert "--config config/traps_weather_live.toml --live\n" in svc and "KillSignal=SIGINT" in svc and "EnvironmentFile" in svc
    for f in ("install_units.sh", "autoupdate.sh"):
        assert f" {u} " in open(os.path.join(t.ROOT, "deploy", f)).read()
    assert ops.bot_paths(u) == ("data/journal-traps-weather-live", "data/state/traps_weather_live/risk.json", "live")
    lim = notify.limits(u)
    assert "лесенка из 3 заявок по 4–8$" in lim and "1500 заявок" in lim and "не больше 40$ (один обвал может добавить до 20$)" in lim and "−15$" in lim
