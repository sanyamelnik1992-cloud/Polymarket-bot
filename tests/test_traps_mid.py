"""The second ladder during games (role = "mid", reports/195): bids at 20 and 12 cents with their own money beside those of "Ловушки: во время игры" at 6, 3 and 2 cents, in the same markets of one wallet."""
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

LIVE = os.path.join(t.ROOT, "config", "traps_mid_live.toml")
MID, INGAME, GAMES, PAIRS, TOP = (f"data/state/{x}/risk.json" for x in ("traps_mid_live", "traps_ingame_live", "traps_games_live", "pairs_live", "traps_top_live"))


def pair(tmp_path, n=2, at=(.60, .62)):
    """The two ladders of one wallet on the same games in play: (cheap one, middle one, clock, exchange)."""
    ck, cl, out = Clock(), t.Client(), []
    files = {INGAME: str(tmp_path / "ingame" / "risk.json"), MID: str(tmp_path / "mid" / "risk.json")}
    for name, own in (("traps_ingame_live.toml", INGAME), ("traps_mid_live.toml", MID)):
        cfg = tb.load_config(os.path.join(t.ROOT, "config", name), live_flag=True)
        assert cfg.state_file == own
        cfg.state_file, cfg.kill_file, cfg.journal_dir = files[own], str(tmp_path / "STOP"), str(tmp_path / "j")
        cfg.traps.neighbours = [files[x] for x in cfg.traps.neighbours if x in files]
        assert len(cfg.traps.neighbours) == 1                                                       # each reads the other's shares
        if cfg.traps.yields_to:
            cfg.traps.yields_to = str(tmp_path / "ingame" / "wants.json")
        j = J()
        b = tb.Traps(cfg, j, broker=g.real_broker(cfg, cl, ck, j), clock=ck, get=None, feed=object())
        b.feed, b.watch = Feed(b), None
        for k in range(1, n + 1):
            m = T.market_of(gm(k, endDate="2026-12-25T18:00:00Z"), {"slug": f"e{k}", "volume": 900}, [])
            b.M[f"0xc{k}"] = {**m, "start": NOW - 600, "end": NOW + 86400, "typ": "moneyline", "fam": "soccer", "ev": f"g{k}"}
        b.tok = {x: (c, s) for c, m in b.M.items() for s, x in enumerate(m["tok"])}
        for c in b.M:
            b.feed.set(c, *at)
        b.rank()
        out.append(b)
    return out[0], out[1], ck, cl


def rest(b, tok="y1"):
    return sorted((round(o.price, 2) for o in b.broker.orders.values() if o.token == tok), reverse=True)


def test_each_side_has_both_ladders_and_nobody_touches_the_other(tmp_path):
    async def go():
        i, m, ck, cl = pair(tmp_path)
        await g.both(i, m, ck, 1.1)
        assert rest(i) == [.06, .03, .02] and rest(m) == [.20, .12] and rest(m, "n1") == [] and rest(i, "n1") == []       # NO stands at 38: too cheap for either
        assert {round(o.price, 2): o.size for o in m.broker.orders.values()} == {.20: 25, .12: 41}                        # five dollars each
        assert set(cl.open) == set(i.broker.orders) | set(m.broker.orders) and len(cl.open) == 10
        for _ in range(4):
            ck.t += 90
            for b in (i, m):
                await b.broker.reconcile()
        assert len(cl.open) == 10 and not i.journal.of("trap_stray") and not m.journal.of("trap_stray")
        for b in (i, m):
            b.feed.set("0xc1", .47, .49)                                                          # under 48: the bid at 20 goes, the others stay
        await g.both(i, m, ck, .7)
        assert rest(m) == [.12] and rest(i) == [.06, .03, .02]
        for b in (i, m):
            b.feed.set("0xc1", .39, .41)                                                          # under 40: the one at 12, the cheap ones go at 38
        await g.both(i, m, ck, .7)
        assert rest(m) == [] and rest(i) == [.06, .03, .02]
        assert await m.broker.quiesce() == 0 and set(cl.open) == set(i.broker.orders) and len(i.broker.orders) >= 6       # its stop leaves the cheap ladder alone
    run(go())


def test_a_run_through_the_book_reaches_both_and_each_counts_its_own(tmp_path):
    async def go():
        i, m, ck, cl = pair(tmp_path, n=1)
        await g.both(i, m, ck, 1.1)
        ids = {round(o.price, 2): (k, o.size) for b in (i, m) for k, o in b.broker.orders.items()}
        for q in (.20, .12, .06):
            oid, n = ids[q]
            cl.open.pop(oid)
            cl.shares["y1"] = cl.shares.get("y1", 0.0) + n
            for b in (i, m):                                                                       # both hear of every trade of the wallet
                b.broker.handle_trade(t.trade(f"t{q}", "MATCHED", (oid, n, q, t.WALLET, "y1")))
        assert m.pos["0xc1|0"]["n"] == 66 and m.pos["0xc1|0"]["paid"] == pytest.approx(25 * .20 + 41 * .12) and i.pos["0xc1|0"]["n"] == 166
        i._theirs, m._theirs = {}, {}
        assert i.shares_of_others("y1") == 66 and m.shares_of_others("y1") == 166                 # so neither takes the other's shares for a purchase the stream has not told
        for b in (i, m):
            for oid in [k for k, o in b.broker.orders.items() if o.token == "y1"]:                 # the rest is gone without a word: the wallet has nothing more
                cl.open.pop(oid, None)
                assert await b.broker.account(oid) == 0
        assert m.pos["0xc1|0"]["n"] == 66 and i.pos["0xc1|0"]["n"] == 166
        p = m.pos["0xc1|0"]
        for b in (i, m):
            b.feed.set("0xc1", .40, .58)
            b._get = lambda url, q: {"bids": [{"price": ".40", "size": "50"}], "asks": [{"price": ".58", "size": "50"}]}
        await m.tend(p)
        await i.tend(i.pos["0xc1|0"])
        assert not m.broker.sells                                                                 # a fresh purchase cannot be sold for some seconds
        ck.t += 10
        await m.tend(p)
        await i.tend(i.pos["0xc1|0"])
        (oid, o), = [(k, o) for k, o in m.broker.orders.items() if k in m.broker.sells]           # it offers its own 66 shares and no more, a cent under the others (reports/196)
        assert (round(o.price, 2), o.size) == (.57, 66) and not i.broker.sells and not i.broker.taker.sales and not m.broker.taker.sales      # the cheap ladder goes on waiting for 90 % of the old price
        cl.open.pop(oid)
        cl.shares["y1"] -= 66
        for b in (i, m):
            b.broker.handle_trade(t.trade("sold", "MATCHED", (oid, 66, .57, t.WALLET, "y1")))
        assert "0xc1|0" not in m.pos and m.realized == pytest.approx(66 * .57 - 25 * .20 - 41 * .12) and i.pos["0xc1|0"]["n"] == 166
    run(go())


def test_an_order_nobody_knows_belongs_to_the_bot_of_its_price(tmp_path):
    async def go():
        i, m, ck, cl = pair(tmp_path, n=1)
        for b in (i, m):
            b.broker.tokens.setdefault("y1", ("m1", "U", tb.FAR_END))
        for k, (q, n) in enumerate(((.12, 41), (.06, 166), (.33, 5))):                             # the last one is "Пары" or a human
            for b in (i, m):
                b.broker.handle_trade(t.trade(f"t{k}", "MATCHED", (f"x{k}", n, q, t.WALLET, "y1")))
        assert m.pos["0xc1|0"]["n"] == 41 and i.pos["0xc1|0"]["n"] == 166
    run(go())


def test_its_places_stand_beside_the_common_number(tmp_path):
    async def go():
        i, m, ck, cl = pair(tmp_path)
        await g.both(i, m, ck)
        d = tmp_path / "ingame"
        assert json.load(open(d / "wants.json"))["wants"] == i.wants == 12 and json.load(open(d / "wants-mid.json"))["wants"] == m.wants == 4
        q, ck2, j2 = t.make(tmp_path, together=20000, yields_to=str(d / "wants.json"), portion=.5)
        q.clock = ck
        assert q.places(ck.t) == 9900                                                              # .5 x (20 000 - 113)
        json.dump({"t": ck.t, "wants": 3000}, open(d / "wants-mid.json", "w"))
        q._looked = -1e9
        assert q.places(ck.t) == 9900
        m.broker.on_full(21000)                                                                    # the exchange takes no more: now everybody makes room
        q._looked = -1e9
        assert q.places(ck.t) == int(.5 * (min(20000, 21000 - 4 * tb.LEAVE - 3000) - 113)) // 100 * 100 < 9900
    run(go())


def test_the_live_limits(tmp_path):
    c = tb.load_config(LIVE, live_flag=True)
    assert tb.name_of(c.traps) == "mid" and tb.caps_of(c.traps)["max_positions_usd"] == 40
    assert (c.traps.what, c.traps.shares, c.traps.max_positions_usd, c.traps.test_stop, c.traps.test_limit, c.live.reserve_usd) == ("ingame", 5, 40, 15, 40, 100)
    assert c.traps.rungs == [[.20, 5.0], [.12, 5.0]] and c.traps.gap == .30 and c.traps.back == .9 and c.traps.offer == .3 and c.traps.unheld == 1 and c.traps.watch      # the rule of the test (reports/195), its sale since reports/196, the NBA since reports/201
    cfgs = {n: tb.load_config(os.path.join(t.ROOT, "config", f"traps_{n}_live.toml"), live_flag=True) for n in ("ingame", "games")}
    a = cfgs["ingame"].traps
    assert not {q for q, _ in a.rungs} & {q for q, _ in c.traps.rungs}                             # the price says whose an order is
    assert (c.traps.tags, c.traps.back_h, c.traps.unheld, c.traps.pull_s) == (a.tags, a.back_h, a.unheld, a.pull_s)
    # no 20 or 12 cents on what one goal ends for good: four of the six lost purchases of the morning of 26 Dec (reports/204)
    assert set(a.skip_types) < set(c.traps.skip_types) and {"totals", "first_half_totals", "both_teams_to_score", "soccer_first_to_score", "soccer_exact_score", "soccer_team_totals"} <= set(c.traps.skip_types)
    assert not {"moneyline", "spreads", "soccer_halftime_result"} & set(c.traps.skip_types)
    assert c.state_file == MID and MID in a.neighbours and MID in cfgs["games"].traps.neighbours and c.traps.neighbours == [INGAME, GAMES, PAIRS, TOP]
    assert c.traps.yields_to == os.path.dirname(INGAME) + "/wants.json" and c.journal_dir == "data/journal-traps-mid-live"
    src = open(os.path.join(t.ROOT, "pmbot", "bot", "traps.py")).read()
    gap, pace = float(re.search(r"PLACE_GAP_S = ([0-9.]+)", src).group(1)), tb.Traps.PACE
    assert tb.HOT * c.live.max_orders_hour > 3600 / gap / pace["mid"] and c.traps.ramp_per_min <= 60 / gap / pace["mid"]
    assert sum(1 / gap / pace[x] for x in ("ingame", "quiet", "games", "mid")) < 40                # the four that run ("updown" and "wide" are off since 26 Dec); the exchange takes 40 a second from a wallet
    assert 1 / a.poll_s + 1 / c.traps.poll_s <= 3                                                  # rounds a second of both: 5 000 markets are 16 requests a round, 50 a second are allowed
    text = open(LIVE).read()
    for x, y in (("max_bids = 3000", "max_bids = 3001"), ("\nshares = 5\n", "\nshares = 6\n"), ("max_positions_usd = 40.0", "max_positions_usd = 41.0"), ("test_stop = 15.0", "test_stop = 16.0"),
                 ("test_limit = 40.0", "test_limit = 41.0"), ("max_event = 400\n", "max_event = 401\n"), ("max_event_positions = 4", "max_event_positions = 5"), ("reserve_usd = 100.0", "reserve_usd = 60.0"),
                 ("[0.12, 5.0]", "[0.12, 6.0]"), ("gap = 0.30", "gap = 0.25"), ("max_resting_usd = 20000.0", "max_resting_usd = 5000.0"), ("unheld = 1.0", "unheld = 0.25"), ('\nrole = "mid"\n', '\nrole = "more"\n'),
                 ('what = "ingame"\n', 'what = "games"\n'), ('\nrole = "mid"\n', '\nrole = "mid"\nkinds = ["crypto"]\n'), ('\nrole = "mid"\n', '\nrole = "mid"\nassets = ["hype"]\n'),
                 ('yields_to = "data/state/traps_ingame_live/wants.json"', 'yields_to = ""'), (f'neighbours = ["{INGAME}", "{GAMES}", "{PAIRS}", "{TOP}"]', "neighbours = []")):
        assert text.count(x) == 1, x
        (tmp_path / "x.toml").write_text(text.replace(x, y))
        with pytest.raises(ValueError):
            tb.load_config(str(tmp_path / "x.toml"), live_flag=True)
    with pytest.raises(ValueError):
        tb.load_config(LIVE)


def test_the_unit_is_known_everywhere_and_a_human_starts_it():
    u = "pmbot-traps-mid-live"
    svc = open(os.path.join(t.ROOT, "deploy", u + ".service")).read()
    inst = open(os.path.join(t.ROOT, "deploy", "install_units.sh")).read()
    once, auto = (re.search(rf'(?m)^{k}="([^"]*)"', inst).group(1).split() for k in ("START_ONCE", "AUTOSTART"))
    assert f"ConditionPathExists=!__REPO__/data/state/off-{u}\n" in svc and u in ops.BOT_UNITS and u not in once and u in auto and "KillSignal=SIGINT" in svc and "EnvironmentFile" in svc
    assert "--config config/traps_mid_live.toml --live\n" in svc and "wide" not in svc
    for f in ("install_units.sh", "autoupdate.sh"):
        assert f" {u} " in open(os.path.join(t.ROOT, "deploy", f)).read()
    assert ops.bot_paths(u) == ("data/journal-traps-mid-live", MID, "live")
    lim = notify.limits(u)
    assert "по 2 дешёвые заявки на 5$" in lim and "3000 заявок" in lim and "не больше 40$" in lim and "−15$" in lim and "Ловушки: средние" in notify.label(u)


def test_the_nba_is_the_only_sport_without_the_second_of_hold(tmp_path):
    """Reports/201: the ladders passed their tests there; what else comes without the hold (a new sport, a market that does not say it) gets no real money."""
    async def go():
        i, m, ck, cl = pair(tmp_path)
        for b in (i, m):
            for c, x in b.M.items():
                x["hold"] = 0.0
        ids = list(m.M)
        for b in (i, m):
            b.M[ids[0]]["fam"], b.M[ids[1]]["fam"] = "nba", "mlb"
            assert [b.held(b.M[c]) for c in ids] == [True, False]
        m.M[ids[1]]["hold"] = 1.0
        assert m.held(m.M[ids[1]])
        for b in (i, m):
            b.rank()
        await g.both(i, m, ck)
        assert {m.tok[o.token][0] for o in m.broker.orders.values()} == set(ids) and {i.tok[o.token][0] for o in i.broker.orders.values()} == {ids[0]}
        assert sorted(o.size for o in i.broker.orders.values()) == [166, 266, 300]                     # all the dollars, as in the other sports (one side: the other one is under 40 cents)
        i.c.unheld = m.c.unheld = 0.0
        assert not i.held(i.M[ids[0]]) and not m.held(m.M[ids[0]]) and m.held(m.M[ids[1]])
    run(go())
