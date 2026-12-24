"""lock.zone = "daily" (reports/162, pmbot/bot/daily.py): the 12:00 New York markets priced by history, paper and live. Offline: synthetic books,
a fake SDK client that only records dictionaries, temporary state files. Every time is relative to one fixed synthetic noon."""
import asyncio
import json
import math
import os
import re
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from pmbot import notify, ops
from pmbot.bot import daily as D
from pmbot.bot import lock
from pmbot.bot.above import AbovePaperTaker
from pmbot.bot.state import Book

ROOT = Path(__file__).resolve().parent.parent
END = lock.updown_start(1_797_000_000, D.DAY)          # a 12:00 New York time
START = END - D.DAY
SIG = 1e-4                                             # 1 bp a second -> 60 bp for the last hour
LIVE = "config/daily_live.toml"


class J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        assert "kind" not in kw
        self.ev.append((kind, kw))

    def all(self, kind):
        return [kw for k, kw in self.ev if k == kind]


class FakeClient:
    """Only builds dictionaries. Never signs or contacts a service."""

    def __init__(self, change=lambda: None, error=None, price=None):
        self.change, self.error, self.price, self.posted, self.prepared = change, error, price, [], []

    async def create_market_order(self, **p):
        self.prepared.append(p)
        self.change()
        return p

    async def place_market_order(self, **p):
        raise AssertionError("the allowance recovery must never run")

    async def post_order(self, order):
        self.posted.append(order)
        if self.error:
            raise self.error
        usd = float(order["amount"])
        got = usd / (self.price or float(order["max_price"]))
        return SimpleNamespace(ok=True, making_amount=f"{usd:.2f}", taking_amount=f"{got:.4f}", status="matched", order_id="fake")


@pytest.fixture
def clock(monkeypatch):
    now = [float(END - 3600)]                          # one hour before the end
    monkeypatch.setattr(time, "time", lambda: now[0])
    monkeypatch.setattr(lock, "PEER_FUSE", True)       # the budget as on the server (conftest.py switches it off for the live configs' files)
    return now


def table():
    return D.DayTable(ROOT / "config" / "daily_tables.npz")


def make(tmp_path, clock, live=False, client=None, **over):
    lk, history = over.pop("lock", {}), over.pop("history", True)
    risk = {"state_file": str(tmp_path / "own" / "risk.json"), "kill_file": str(tmp_path / "STOP"), **over}
    lk = {"day_p_min": 0.99 if live else 0.0, **lk}    # the orders and the money limits; the floor has its own test
    if live:
        risk.setdefault("capital_since", time.strftime("%Y-%m-%d", time.gmtime(clock[0])))
    cfg = lock.load_lock_config(str(ROOT / (LIVE if live else "config/daily.toml")), overrides={"risk": risk, "lock": lk})
    j = J()
    bot = D.DailyBot(cfg, j, broker=None if live else AbovePaperTaker(None, exec_ms=0))
    if live:
        bot.broker.b.client = client or FakeClient()
        if history:
            bot._check_history()                       # what run() does first: the state file and its marker
    else:
        bot.broker.st = bot.st
    for a in cfg.lock.assets:
        bot.slow[a] = (SIG, clock[0])
    return bot


def price(bot, clock, S, asset="btc"):
    now = int(clock[0] * 1000)
    px = bot.st.prices[asset]
    px.bn_hist.clear()
    for k in range(80):
        px.bn_hist.append((now - 7900 + k * 100, S))
    px.bn_last_rx = now
    bot.slow[asset] = (SIG, clock[0])
    bot.st.feed_alive["clob"][asset] = now


def market(bot, market_, lo, hi, yes=None, no=None, asset="btc", tick=0.001, end=END):
    key = D.day_key(market_, asset, lo, hi, end - D.DAY)
    w = D.DayWindow(asset=asset, start=end - D.DAY, slug="s", condition_id="c", token_up="y" + key, token_down="n" + key, end=end, tick=tick,
                    market=market_, lo=lo, hi=hi)
    bot.st.add_window(w)
    bot.st.books[w.token_up] = Book(asks={yes: 500.0} if yes else {})
    bot.st.books[w.token_down] = Book(asks={no: 500.0} if no else {})
    return w


async def decide(bot, clock):
    await bot.decide_once(int(clock[0] * 1000))
    for _ in range(50):
        await asyncio.sleep(0)
    if bot.busy:                                       # the paper taker sleeps for its (zero) latency
        await asyncio.sleep(0.02)


def lead(z, tau=3600):
    return math.exp(z * SIG * math.sqrt(tau))


# ------------------------------------------------------------------------------------------------ rule
def test_keys_sides_and_levels():
    k = D.day_key("above", "btc", 95000.0, math.inf, START)
    assert k == f"btc@95000-{START}" and D.parse_day_key(k) == ("above", "btc", 95000.0, math.inf, START)
    k = D.day_key("range", "xrp", 2.1, 2.2, START)
    assert k == f"xrp#2.1_2.2-{START}" and D.parse_day_key(k) == ("range", "xrp", 2.1, 2.2, START)
    assert D.parse_day_key(D.day_key("range", "eth", 4000.0, math.inf, START))[2:4] == (4000.0, math.inf)
    # the two families treat a close exactly on the level differently
    assert not D.is_yes("above", 95000.0, 95000.0, math.inf) and D.is_yes("range", 95000.0, 95000.0, math.inf)
    assert D.levels_of(95.0, math.inf, "U", 100.0) == [[95.0, -1]] and D.levels_of(95.0, math.inf, "D", 90.0) == [[95.0, 1]]
    assert D.levels_of(90.0, 95.0, "U", 92.0) == [[90.0, -1], [95.0, 1]]
    assert D.levels_of(90.0, 95.0, "D", 80.0) == [[90.0, 1]] and D.levels_of(90.0, 95.0, "D", 100.0) == [[95.0, -1]]
    assert D.levels_of(0.0, 95.0, "D", 100.0) == [[95.0, -1]] and D.levels_of(0.0, 95.0, "U", 90.0) == [[95.0, 1]]
    assert sorted(D.all_levels(0.0, 95.0)) == [[95.0, -1], [95.0, 1]] and len(D.all_levels(90.0, 95.0)) == 4


def test_the_table_is_the_history_and_not_a_normal_distribution():
    t = table()
    for z, lo, hi in ((2.5, 0.009, 0.030), (3.0, 0.005, 0.017)):       # reports/161 section 2; a normal distribution: 0.62 %, 0.13 %
        for tau in (6300, 4500, 2700, 1200):
            miss = 1 - t.p_yes(100.0, math.inf, 100 * math.exp(z * SIG * math.sqrt(tau)), SIG, tau)
            assert lo < miss < hi, (z, tau, miss)
    edges = [0.0, 97.0, 99.0, 101.0, 103.0, math.inf]                   # the buckets of one day share out exactly 1
    for S in (95.0, 100.0, 104.0):
        assert sum(t.p_yes(a, b, S, SIG, 3600) for a, b in zip(edges, edges[1:])) == pytest.approx(1.0)
    assert t.p_yes(100.0, math.inf, 101.0, SIG, 600) > t.p_yes(100.0, math.inf, 101.0, SIG, 7000)
    assert 0.999 < t.p_yes(1.0, math.inf, 100.0, SIG, 3600) < 1.0            # history has moves beyond 12 sigma: never a certainty


def test_a_damaged_table_is_refused(tmp_path):
    import numpy as np
    p = tmp_path / "t.npz"
    np.savez(p, x=np.arange(3.0), mids=np.array([15.0, 45.0]), cdf=np.array([[0.0, 0.5, 1.0], [0.0, 0.6, 0.4]]))
    with pytest.raises(ValueError):
        D.DayTable(p)


def test_price_cap_keeps_the_margin_after_the_fee():
    for fair in (0.94, 0.9601, 0.97, 0.9835, 0.99, 0.995, 1.0):
        cap = D.price_cap(fair, 0.005, 0.95, 0.99)
        gain = lambda p: fair - p - 0.01 * p * (1 - p)  # noqa: E731
        if cap:
            assert gain(cap) >= 0.005 - 1e-9 and (cap == 0.99 or gain(cap + 0.001) < 0.005)
        else:
            assert gain(0.95) < 0.005
    assert D.price_cap(0.94, 0.005, 0.95, 0.99) == 0.0 and D.price_cap(1.0, 0.005, 0.95, 0.99) == 0.99


def decide_with(ask_yes=None, ask_no=None, S=100.0, lo=0.0, hi=math.inf, tick=0.001, z=2.5, tau=3600, adv=0.0, config="daily.toml", p_min=0.0):
    """The mechanics without the floor on the chance (p_min=None: the config's own)."""
    from dataclasses import replace
    c = replace(lock.load_lock_config(str(ROOT / "config" / config)).lock, z_min=z)
    if p_min is not None:
        c = replace(c, day_p_min=p_min)
    return D.decide_day(c, table(), END, lo, hi, (END - tau) * 1000, S, SIG, S * (1 + adv), S * (1 + adv), ask_yes and (ask_yes, 100.0),
                        ask_no and (ask_no, 100.0), tick)


def test_decide_day_buys_only_below_the_chance_by_history():
    # 3 sigma above the level an hour before the end: history ends below it ~1 % of the time
    sig, ctx = decide_with(ask_yes=0.97, S=100 * lead(3.05), lo=100.0, z=3.0)
    assert sig and sig["side"] == "U" and 0.985 < sig["p"] < 0.995 and sig["limit"] >= sig["send"] >= 0.97 and ctx["edge"] >= 0.005
    assert sig["levels"] == [[100.0, -1]]
    sig, ctx = decide_with(ask_yes=0.99, S=100 * lead(3.05), lo=100.0, z=3.0)
    assert sig is None and ctx["why"] == "edge" and ctx["fair"] < 0.995
    # the same ask is a bargain far away from the level
    sig, _ = decide_with(ask_yes=0.985, S=100 * lead(8), lo=100.0, z=3.0)
    assert sig and sig["limit"] == 0.99
    # the guards and the zone of decide_range stay in front
    assert decide_with(ask_yes=0.97, S=100 * lead(2.4), lo=100.0)[1]["why"] == "z"
    assert decide_with(ask_yes=0.97, S=100 * lead(4), lo=100.0, adv=0.0008)[1]["why"] == "binance_against"
    assert decide_with(ask_yes=0.94, S=100 * lead(4), lo=100.0)[1]["why"] == "ask_too_low"


def test_the_chance_itself_has_a_floor():
    """reports/163: the configs buy nothing that history gives less than 99.5 %, however cheap it looks."""
    S = 100 * lead(3.05)                                                                  # ~99 % by history
    assert decide_with(ask_yes=0.96, S=S, lo=100.0, z=3.0)[0]
    sig, ctx = decide_with(ask_yes=0.96, S=S, lo=100.0, z=3.0, p_min=None)
    assert sig is None and ctx["why"] == "p_min" and 0.985 < ctx["fair"] < 0.995 and ctx["edge"] > 0.02
    sig, ctx = decide_with(ask_yes=0.985, S=100 * lead(5), lo=100.0, z=3.0, p_min=None)
    assert sig and sig["p"] >= 0.995 and sig == decide_with(ask_yes=0.985, S=100 * lead(5), lo=100.0, z=3.0)[0]


def test_the_cap_follows_the_tick_of_the_book():
    """The exchange has 0.001 steps only above 0.96: below it the cap goes down to the 0.01 grid, and the margin is judged by that cap."""
    S = 100 * lead(2.6)
    cap = D.price_cap(table().p_yes(100.0, math.inf, S, SIG, 3600), 0.005, 0.95, 0.99)
    assert 0.97 < cap < 0.98
    assert decide_with(ask_yes=0.955, S=S, lo=100.0)[0]["send"] == 0.97                  # ask <= 0.96: the 0.01 grid
    assert decide_with(ask_yes=0.965, S=S, lo=100.0, tick=0.001)[0]["send"] == cap        # fine tick: the exact cap
    assert decide_with(ask_yes=0.97, S=S, lo=100.0, tick=0.01)[0]["send"] == 0.97
    assert decide_with(ask_yes=0.98, S=S, lo=100.0, tick=0.01)[1]["why"] == "edge"


def test_the_wide_paper_rule_also_buys_cheap_favourites():
    """reports/163: asks from 0.70 that are 8 c below the chance by history; everything the narrow rule buys stays the same."""
    def wide(**kw):
        return decide_with(config="daily_wide.toml", **kw)
    t, S = table(), 100 * lead(1.6)
    fair = t.p_yes(100.0, math.inf, S, SIG, 3600)
    assert 0.90 < fair < 0.95
    ask = round(fair - 0.10, 2)
    sig, ctx = wide(ask_yes=ask, S=S, lo=100.0)
    assert sig and sig["side"] == "U" and ctx["fav"] and "why" not in ctx and ctx["edge"] >= 0.08 and sig["levels"] == [[100.0, -1]]
    assert ask <= sig["send"] <= sig["limit"] < 0.95 and round(sig["send"] * 100) == pytest.approx(sig["send"] * 100)     # the 0.01 grid
    assert fair - sig["limit"] - 0.01 * sig["limit"] * (1 - sig["limit"]) >= 0.08 - 1e-9
    assert decide_with(ask_yes=ask, S=S, lo=100.0)[1]["why"] == "z"                       # the narrow rule leaves it
    assert wide(ask_yes=round(fair - 0.06, 2), S=S, lo=100.0)[1]["why"] == "z"            # too little below its chance
    assert wide(ask_yes=0.69, S=S, lo=100.0)[0] is None                                   # not a favourite for the market
    assert wide(ask_yes=ask, S=S, lo=100.0, adv=0.0008)[0] is None                        # Binance runs towards the level
    assert wide(ask_yes=ask, S=S, lo=100.0, adv=0.002)[0] is None                         # ... or jumps
    # the other side of the book: far below the level "No" is the favourite; the underdog is never bought
    S = 100 * lead(-1.6)
    ask = round(1 - t.p_yes(100.0, math.inf, S, SIG, 3600) - 0.10, 2)
    sig, _ = wide(ask_no=ask, ask_yes=0.02, S=S, lo=100.0)
    assert sig and sig["side"] == "D" and sig["levels"] == [[100.0, 1]]
    # "No" on a narrow bucket the price stands in: both edges count as used in both directions
    S, lo, hi = 100.0, 100 * lead(-0.15), 100 * lead(0.15)
    ask = round(1 - t.p_yes(lo, hi, S, SIG, 3600) - 0.10, 2)
    sig, _ = wide(ask_no=ask, S=S, lo=lo, hi=hi)
    assert 0.70 <= ask < 0.90 and sig["side"] == "D" and sorted(sig["levels"]) == sorted(D.all_levels(lo, hi))
    # what the narrow rule buys is bought the same way
    a, b = (f(ask_yes=0.97, S=100 * lead(3.05), lo=100.0, z=3.0) for f in (decide_with, wide))
    assert a == b


def test_the_direction_that_hurts_a_side_first():
    assert D.bad_way(100.0, math.inf, "U", 101.0) == -1 and D.bad_way(100.0, math.inf, "D", 99.0) == 1
    assert D.bad_way(90.0, 100.0, "U", 91.0) == -1 and D.bad_way(90.0, 100.0, "U", 99.0) == 1
    assert D.bad_way(90.0, 100.0, "D", 91.0) == 1 and D.bad_way(90.0, 100.0, "D", 99.0) == -1       # inside: "No" needs a way out
    assert D.bad_way(90.0, 100.0, "D", 89.0) == 1 and D.bad_way(90.0, 100.0, "D", 101.0) == -1      # outside: back towards the bucket


# ------------------------------------------------------------------------------------------------ config
def lock_dict(path):
    from dataclasses import asdict
    return asdict(lock.load_lock_config(str(ROOT / path)).lock)


def test_the_wide_paper_config_differs_only_in_its_favourites():
    a, b = lock_dict("config/daily.toml"), lock_dict("config/daily_wide.toml")
    assert {k: (a[k], b[k]) for k in a if a[k] != b[k]} == {"day_fav_min": (0.0, 0.70)} and b["day_fav_edge"] == 0.08
    x, y = (lock.load_lock_config(str(ROOT / "config" / f)) for f in ("daily.toml", "daily_wide.toml"))
    assert (x.risk.max_open_usd, x.risk.max_usd_per_entry) == (y.risk.max_open_usd, y.risk.max_usd_per_entry) == (40, 10)
    assert x.risk.state_file != y.risk.state_file and x.journal_dir != y.journal_dir and y.execution.mode == "paper"
    with pytest.raises(ValueError, match="paper only"):
        lock.load_lock_config(str(ROOT / LIVE), overrides={"lock": {"day_fav_min": 0.70}})
    for bad in ({"day_fav_min": 0.4}, {"day_fav_min": 0.95}, {"day_fav_min": 0.7, "day_fav_edge": 0.0}):
        with pytest.raises(ValueError):
            lock.load_lock_config(str(ROOT / "config" / "daily.toml"), overrides={"lock": bad})


def test_live_config_is_the_checked_rule_with_its_own_small_budget():
    c = lock.load_lock_config(str(ROOT / LIVE))
    k, r = c.lock, c.risk
    assert c.execution.mode == "live" and k.day_z == {"above": 3.0, "range": 2.5} and k.day_edge == 0.005 and k.day_p_min == 0.995 and (k.rel_lo, k.rel_hi) == (-6900, 240)
    assert (k.a_min, k.ask_lo, k.a_max, k.shares, k.max_entries_per_window) == (0.95, 0.95, 0.99, 10, 1)
    assert r.peer_state_files == [] and r.peer_budget == "enforce" and r.capital_limit == r.peer_open_limit == r.max_open_usd == 40
    assert r.max_request_shares == 10 and r.max_usd_per_entry == 10 and r.hold_streak == 1 and not c.execution.excess_sell
    others = [lock.load_lock_config(str(f)).risk for f in (ROOT / "config").glob("lock*live.toml")]
    assert all(os.path.dirname(o.state_file) != os.path.dirname(r.state_file) for o in others)       # never the lock file of the 15m bots
    assert all(r.state_file not in o.peer_state_files for o in others)
    assert lock_dict(LIVE) == lock_dict("config/daily.toml")                                         # the paper twin
    assert lock.load_lock_config(str(ROOT / "config" / "daily.toml")).execution.mode == "paper"


@pytest.mark.parametrize("over", [
    {"lock": {"duration": 3600}}, {"lock": {"rel_hi": 250.0}}, {"lock": {"rel_lo": -7000.0}}, {"lock": {"day_z": {}}},
    {"lock": {"day_z": {"above": 1.5}}}, {"lock": {"day_z": {"touch": 3.0}}}, {"lock": {"day_z": {"range": True}}}, {"lock": {"day_z": 3.0}},
    {"lock": {"a_max": 0.995}}, {"lock": {"day_edge": -0.01}}, {"lock": {"slow_sigma_h": 3.0}}, {"lock": {"shares": 4}}, {"lock": {"shares": 7.5}},
    {"lock": {"max_entries_per_window": 2}}, {"lock": {"day_p_min": 1.0}}, {"lock": {"day_p_min": -0.1}}, {"lock": {"assets": ["btc", "hype"]}}, {"lock": {"stop_price": 0.8}},
    {"lock": {"asset_shares": {"btc": 5}}}, {"execution": {"excess_sell": True}}])
def test_daily_validation(over):
    with pytest.raises(ValueError):
        lock.load_lock_config(str(ROOT / LIVE), overrides=over)
    if "excess_sell" not in str(over):
        with pytest.raises(ValueError):
            lock.load_lock_config(str(ROOT / "config" / "daily.toml"), overrides=over)


@pytest.mark.parametrize("over", [
    {"lock": {"shares": 11}, "risk": {"max_usd_per_entry": 11.0}}, {"risk": {"max_usd_per_entry": 11.0}}, {"risk": {"max_open_usd": 61.0}},
    {"risk": {"max_request_shares": 0}}, {"risk": {"max_request_shares": 11}}, {"lock": {"day_edge": 0.0}}, {"lock": {"day_z": {"range": 2.0}}}, {"lock": {"day_p_min": 0.98}},
    {"lock": {"a_min": 0.94, "ask_lo": 0.94}}, {"risk": {"peer_budget": "off", "max_request_shares": 10}}, {"risk": {"capital_since": ""}},
    {"risk": {"capital_limit": 0.0}}, {"risk": {"capital_limit": 41.0}}, {"risk": {"peer_open_limit": 0.0}}, {"risk": {"peer_open_limit": 61.0}},
    {"risk": {"peer_loss_limit": 41.0}}, {"risk": {"daily_loss_limit": 41.0}}, {"risk": {"hold_streak": 0}},
    {"risk": {"peer_state_files": ["data/state/lock15_live.json"]}}, {"risk": {"state_file": "data/state/daily_live.json"}}])
def test_live_caps(over):
    """Real money: anything outside the small test the owner was asked about does not load."""
    with pytest.raises(ValueError):
        lock.load_lock_config(str(ROOT / LIVE), overrides=over)


def test_the_zone_options_do_not_leak_into_other_bots():
    with pytest.raises(ValueError):
        lock.load_lock_config(str(ROOT / "config" / "range.toml"), overrides={"lock": {"day_z": {"range": 2.5}}})
    with pytest.raises(ValueError):                                                      # the old paper bots still refuse live
        lock.load_lock_config(str(ROOT / "config" / "range.toml"), overrides={"execution": {"mode": "live"}})
    with pytest.raises(ValueError):                                                      # and the lock bots still need their peers
        lock.load_lock_config(str(ROOT / "config" / "lock15_live.toml"), overrides={"risk": {"peer_state_files": []}})


# ------------------------------------------------------------------------------------------------ the bot on paper
def test_one_bet_a_price_level_over_both_families(tmp_path, clock):
    """18 Dec: "ETH above 1,500" and "ETH 1,500-1,600" lost together. The cheaper of two markets with the same level is bought, once."""
    bot = make(tmp_path, clock)
    S = 100 * lead(5)
    price(bot, clock, S)
    a = market(bot, "above", 100.0, math.inf, yes=0.98)
    r = market(bot, "range", 100.0, 200.0, yes=0.97)                    # loses on the same fall through 100; its upper edge is far
    other = market(bot, "range", 200.0, 300.0, no=0.98)                 # loses on a rise through 200: the direction r has already
    low = market(bot, "range", 90.0, 100.0, no=0.975)                    # loses on a fall through 100 too
    asyncio.run(decide(bot, clock))
    assert list(bot.entries) == [r.key]
    e = bot.entries[r.key][0]
    assert e["shares"] == 10 and e["price"] == 0.97 and e["fee"] == pytest.approx(10 * 0.01 * 0.97 * 0.03) and e["levels"] == [[100.0, -1], [200.0, 1]]
    assert {k: bot.last_why.get(k) for k in (a.key, other.key, low.key)} == dict.fromkeys((a.key, other.key, low.key), "level")
    asyncio.run(decide(bot, clock))
    assert len(bot.entries) == 1 and len(bot.entries[r.key]) == 1        # one entry a market
    # another coin and another direction are other bets
    price(bot, clock, S, "eth")
    market(bot, "above", 100.0, math.inf, yes=0.97, asset="eth")
    asyncio.run(decide(bot, clock))
    assert len(bot.entries) == 2
    assert make(tmp_path, clock).used_levels() == bot.used_levels()                 # the levels survive a restart (state file)


def test_an_entry_without_levels_blocks_both_directions(tmp_path, clock):
    bot = make(tmp_path, clock)
    bot.entries[D.day_key("above", "btc", 100.0, math.inf, START)] = [{"side": "U", "shares": 10.0, "cost": 9.7, "fee": 0.0}]
    assert bot.used_levels() == {(START, "btc", 100.0, 1), (START, "btc", 100.0, -1)}


def test_the_money_limits_hold(tmp_path, clock):
    bot = make(tmp_path, clock)
    price(bot, clock, 100.0)
    for i in range(6):                                                   # six far levels, all buyable
        market(bot, "above", 50.0 + i, math.inf, yes=0.97)
    asyncio.run(decide(bot, clock))
    assert len(bot.entries) == 4 and bot.open_cost() <= 40.0             # 4 x 10 shares; the fifth would pass 40 $
    assert "risk:max_open" in bot.last_why.values()


def test_stale_prices_do_not_trade(tmp_path, clock):
    bot = make(tmp_path, clock)
    price(bot, clock, 100.0)
    w = market(bot, "above", 50.0, math.inf, yes=0.97)
    clock[0] += 4
    asyncio.run(decide(bot, clock))
    assert not bot.entries and bot.last_why[w.key] == "bn_stale"
    price(bot, clock, 100.0)
    bot.slow["btc"] = (SIG, clock[0] - 700)                              # the REST sigma is older than 10 minutes
    asyncio.run(decide(bot, clock))
    assert not bot.entries and bot.last_why[w.key] == "no_sigma"


# ------------------------------------------------------------------------------------------------ the live order path
def test_live_order_payload_fee_and_reservation(tmp_path, clock):
    client = FakeClient()
    bot = make(tmp_path, clock, live=True, client=client)
    price(bot, clock, 100 * lead(6))
    w = market(bot, "range", 100.0, 200.0, yes=0.972)

    def reserved():
        assert json.loads(Path(bot.cfg.risk.state_file).read_text())["unconfirmed"][w.key] > 9.9      # written before the order leaves
    client.change = reserved
    asyncio.run(decide(bot, clock))
    assert len(client.posted) == 1
    o = client.posted[0]
    assert (o["asset_id"], o["side"], o["order_type"], o["max_price"], o["amount"]) == (w.token_up, "BUY", "FAK", "0.99", "9.90")
    e = bot.entries[w.key][0]
    assert e["price"] == 0.99 and e["fee"] == pytest.approx(10 * 0.01 * 0.99 * 0.01) and e["levels"] == [[100.0, -1], [200.0, 1]]
    assert not bot.pending and not bot._unconfirmed and not bot.flying and not bot.busy
    entry = bot.j.all("lock_entry")[0]
    assert entry["market"] == "range" and entry["verified_limit"] == 0.99 and entry["fair"] > 0.99 and "risk_ms" in entry
    st = json.loads(Path(bot.cfg.risk.state_file).read_text())
    assert st["duration"] == D.DAY and st["open"][w.key][0]["levels"] == e["levels"]
    again = make(tmp_path, clock, live=True)
    assert again.used_levels() == bot.used_levels()
    b = again._budget(again._risk_snapshot(), [], again.today())
    assert b.reserved == pytest.approx(e["cost"] + e["fee"]) and b.room == pytest.approx(40 - b.reserved)


@pytest.mark.parametrize("change,reason", [("falls", "signal:z"), ("ask_gone", "signal:no_ask"), ("ask_up", "signal:ask_too_high"),
                                           ("window", "signal:window_gone"), ("stop", "stopping"), ("same", None)])
def test_live_order_is_checked_again_right_before_it_leaves(tmp_path, clock, change, reason):
    bot = make(tmp_path, clock, live=True)
    price(bot, clock, 100 * lead(3.2))
    w = market(bot, "above", 100.0, math.inf, yes=0.972)

    def move():
        if change == "falls":
            price(bot, clock, 100 * lead(2.9))
        elif change == "ask_gone":
            bot.st.books[w.token_up].asks.clear()
        elif change == "ask_up":
            bot.st.books[w.token_up] = Book(asks={0.995: 50.0})
        elif change == "window":
            bot.st.drop_window(w.key)
        elif change == "stop":
            Path(bot.cfg.risk.kill_file).write_text("")
    client = bot.broker.b.client = FakeClient(move)
    asyncio.run(decide(bot, clock))
    assert len(client.prepared) == 1 and not bot.busy and not bot.pending and not bot._unconfirmed and not bot.flying
    if reason:
        assert not client.posted and not bot.entries
        assert bot.j.all("order_suppressed")[0]["reason"] == reason
        assert not json.loads(Path(bot.cfg.risk.state_file).read_text()).get("unconfirmed")
    else:
        assert len(client.posted) == 1 and w.key in bot.entries


def test_an_unknown_answer_keeps_money_and_levels_reserved(tmp_path, clock):
    client = FakeClient(error=TimeoutError("reply lost"))
    bot = make(tmp_path, clock, live=True, client=client)
    price(bot, clock, 100 * lead(6))
    w = market(bot, "above", 100.0, math.inf, yes=0.97)
    twin = market(bot, "range", 100.0, 200.0, yes=0.97)
    asyncio.run(decide(bot, clock))
    asyncio.run(decide(bot, clock))
    assert len(client.posted) == 1 and not bot.entries                  # the same level is not bought through the other family
    first = client.posted[0]["asset_id"]
    key, rest = (w.key, twin.key) if first == w.token_up else (twin.key, w.key)
    assert bot._unconfirmed[key] > 9.6 and bot.last_why[rest] == "level" and bot.next_try[key] == float("inf")
    again = make(tmp_path, clock, live=True)                             # after a restart its levels are unknown: both directions blocked
    price(again, clock, 100 * lead(6))
    market(again, "above", 100.0, math.inf, yes=0.97)
    market(again, "range", 100.0, 200.0, yes=0.97)
    asyncio.run(decide(again, clock))
    assert not again.broker.b.client.posted and again._unconfirmed == bot._unconfirmed


def test_a_clean_miss_is_tried_again_after_the_pause(tmp_path, clock):
    bot = make(tmp_path, clock, live=True)
    price(bot, clock, 100 * lead(6))
    w = market(bot, "above", 100.0, math.inf, yes=0.97)
    calls = []

    async def miss(token, key, side, limit, shares, *, before_post=None):
        assert before_post() is None
        calls.append(limit)
        return 0.0, 0.0, 0.0
    bot.broker.buy = miss
    asyncio.run(decide(bot, clock))
    asyncio.run(decide(bot, clock))
    assert len(calls) == 1 and not bot.flying and bot.next_try[w.key] == int(clock[0] * 1000) + 5000
    clock[0] += 6
    price(bot, clock, 100 * lead(6))
    asyncio.run(decide(bot, clock))
    assert len(calls) == 2


def test_the_test_money_runs_out_for_good(tmp_path, clock):
    """Four lost bets end the test: the capital limit has no reset, neither at midnight nor by a restart. The last bets are cut to what is left."""
    lost, sizes = 0, []
    for day in range(8):
        end = END + day * D.DAY
        clock[0] = end - 3600.0
        bot = make(tmp_path, clock, live=True, capital_since=time.strftime("%Y-%m-%d", time.gmtime(END)))
        price(bot, clock, 100 * lead(6))
        w = market(bot, "above", 100.0, math.inf, yes=0.97, end=end)
        asyncio.run(decide(bot, clock))
        if not bot.entries:
            break
        lost += 1
        sizes.append(bot.entries[w.key][0]["shares"])
        clock[0] = end + 70.0
        bot._provisional_close(w.key, 99.0)
        bot._settle(w.key, "Down")
    total = sum(bot.risk["realized_by_day"].values())
    assert lost == 4 == day and -40 <= total < -34 and sizes[:3] == [10, 10, 10] and 5 <= sizes[3] < 10
    assert bot.j.all("capital_stop") and not bot.broker.b.client.posted


def test_a_lost_state_file_refuses_to_start(tmp_path, clock):
    bot = make(tmp_path, clock, live=True, history=False)
    assert not Path(bot.cfg.risk.state_file).exists()
    bot._check_history()                                                 # the very first start
    p = Path(bot.cfg.risk.state_file)
    assert p.exists() and Path(str(p) + ".born").exists()
    make(tmp_path, clock, live=True)                                     # an ordinary restart
    p.unlink()
    with pytest.raises(RuntimeError, match="missing live risk history"):
        make(tmp_path, clock, live=True)


def test_a_stop_waits_for_the_answer_of_an_order(tmp_path, monkeypatch):
    clock_ = [float(END - 3600)]
    bot = make(tmp_path, clock_, live=True, capital_since="2026-01-01")
    calls = []

    async def above_run(self):
        self.busy.add("k")

        async def answer():
            await asyncio.sleep(0.25)
            self.risk["realized_by_day"]["2026-12-24"] = 1.0
            self.busy.discard("k")
        calls.append(asyncio.get_running_loop().create_task(answer()))
    monkeypatch.setattr(D.AboveBot, "run", above_run)
    asyncio.run(asyncio.wait_for(bot.run(), 5))
    assert not bot.busy and json.loads(Path(bot.cfg.risk.state_file).read_text())["realized_by_day"] == {"2026-12-24": 1.0}


# ------------------------------------------------------------------------------------------------ markets, settlement
def event(market_, title, closed=False, prices=("0.5", "0.5"), end=END, fee=0.01, cond="c1"):
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end))
    return {"slug": D.KINDS[market_][0]("btc", end), "endDate": iso, "markets": [
        {"conditionId": cond, "groupItemTitle": t, "outcomes": '["Yes", "No"]', "clobTokenIds": f'["y{i}", "n{i}"]', "outcomePrices": json.dumps(list(p)),
         "endDate": iso, "closed": closed, "acceptingOrders": not closed, "orderPriceMinTickSize": 0.001, "orderMinSize": 5,
         **({"feeSchedule": {"rate": fee, "exponent": 1}} if fee is not None else {})}
        for i, (t, p) in enumerate((x if isinstance(x, tuple) else (x, prices)) for x in title)]}


def test_discovery_takes_both_families_and_refuses_strange_markets(tmp_path, clock, monkeypatch):
    bot = make(tmp_path, clock, live=True)
    pages = {D.KINDS["above"][0]("btc", END): event("above", ["90,000", "92,000"]),
             D.KINDS["range"][0]("btc", END): event("range", ["<90,000", "90,000-92,000", ">92,000"])}
    monkeypatch.setattr(D, "fetch_event", lambda slug: pages[slug])
    for m, slug in (("above", D.KINDS["above"][0]("btc", END)), ("range", D.KINDS["range"][0]("btc", END))):
        asyncio.run(bot._discover_event(m, "btc", slug, clock[0]))
    bot._sync_windows(clock[0])
    assert sorted(bot.st.windows) == sorted(D.day_key(*k, START) for k in (
        ("above", "btc", 90000.0, math.inf), ("above", "btc", 92000.0, math.inf), ("range", "btc", 0.0, 90000.0),
        ("range", "btc", 90000.0, 92000.0), ("range", "btc", 92000.0, math.inf)))
    w = bot.st.windows[D.day_key("range", "btc", 92000.0, math.inf, START)]
    assert w.market == "range" and w.key == D.day_key("range", "btc", 92000.0, math.inf, START) and w.token_up == "y2"
    assert not any(t in lock.json.dumps(bot.j.all("day_event")) for t in ("Infinity", "NaN"))
    # another fee, no fee (live) or another end time: not our markets
    n = len(bot.meta)
    for e in (event("above", ["95,000"], fee=0.07), event("above", ["95,000"], fee=None), event("above", ["95,000"], end=END + 3600)):
        monkeypatch.setattr(D, "fetch_event", lambda slug, e=e: e)
        asyncio.run(bot._discover_event("above", "btc", "x", clock[0]))
    assert len(bot.meta) == n
    clock[0] = END + 310.0
    bot._sync_windows(clock[0])
    assert not bot.st.windows


def test_books_are_followed_only_in_the_last_two_hours(tmp_path, clock, monkeypatch):
    bot = make(tmp_path, clock)
    monkeypatch.setattr(D, "fetch_event", lambda slug: event("above", ["90,000"]))
    asyncio.run(bot._discover_event("above", "btc", "x", clock[0]))
    for left, n in ((9000, 0), (7300, 0), (7200, 1), (60, 1)):
        bot._sync_windows(END - left)
        assert len(bot.st.windows) == n, left


def test_settlement_of_both_families_on_the_level_itself(tmp_path, clock, monkeypatch):
    """A close exactly on 92 000: "above 92 000" is No, the 92 000-94 000 bucket is Yes."""
    bot = make(tmp_path, clock)
    a, r = D.day_key("above", "btc", 92000.0, math.inf, START), D.day_key("range", "btc", 92000.0, 94000.0, START)
    for k in (a, r):
        bot.entries[k] = [{"side": "U", "shares": 10.0, "price": 0.97, "cost": 9.7, "fee": 0.003, "t": 0, "limit": 0.99, "p": 0.99}]
    clock[0] = END + 70.0
    monkeypatch.setattr(D, "fetch_resolution_close", lambda a_, e: 92000.0)
    pages = {D.KINDS["above"][0]("btc", END): event("above", [("90,000", ("1", "0")), ("92,000", ("0", "1"))], closed=True),
             D.KINDS["range"][0]("btc", END): event("range", [("90,000-92,000", ("0", "1")), ("92,000-94,000", ("1", "0"))], closed=True)}
    monkeypatch.setattr(D, "fetch_event", lambda slug: pages[slug])

    async def go():
        try:
            await asyncio.wait_for(bot.settle_loop(), 0.6)
        except asyncio.TimeoutError:
            pass
    asyncio.run(go())
    assert not bot.entries
    got = {kw["key"]: (kw["winner"], kw["pnl"]) for kw in bot.j.all("settle")}
    assert got[a] == ("Down", pytest.approx(-9.703)) and got[r] == ("Up", pytest.approx(0.297))
    assert {kw["key"]: kw["winner"] for kw in bot.j.all("provisional")} == {a: "Down", r: "Up"}
    assert sum(bot.risk["realized_by_day"].values()) == pytest.approx(-9.406)


# ------------------------------------------------------------------------------------------------ wiring
def test_units_lists_and_telegram_texts(tmp_path, monkeypatch):
    live, paper = (ROOT / "deploy" / f"pmbot-daily{s}.service" for s in ("-live", ""))
    assert "--config config/daily_live.toml --live" in live.read_text() and "--config config/daily.toml" in paper.read_text()
    assert "--live" not in paper.read_text()
    inst = (ROOT / "deploy" / "install_units.sh").read_text()
    for u in ("pmbot-daily", "pmbot-daily-live"):
        assert u in ops.BOT_UNITS and u in notify.BOTS and notify.BOTS[u][1] == "Дневные рынки"
        for f in ("install_units.sh", "autoupdate.sh"):
            assert f" {u} " in (ROOT / "deploy" / f).read_text(), (u, f)
    once = [e.split("@")[0] for e in re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()]
    assert "pmbot-daily" in once
    assert notify.TWINS["pmbot-daily"] == "pmbot-daily-live"
    text = notify.limits("pmbot-daily-live")
    assert "10 акций" in text and "в рынке до 40$" in text and "−40$" in text
    k = D.day_key("range", "btc", 94000.0, 96000.0, START)
    assert notify.window_name(k, 86400).startswith("BTC 94 000–96 000 · ") and notify.window_name(k, 86400).endswith(" 17:00")
    assert notify.window_name(D.day_key("above", "eth", 3100.0, math.inf, START), 86400).startswith("ETH выше 3 100 · ")
    assert "ниже 90 000" in notify.window_name(D.day_key("range", "btc", 0.0, 90000.0, START))
    assert "от 110 000" in notify.window_name(D.day_key("range", "btc", 110000.0, math.inf, START))
    msg = notify.event_message("settle", dict(key=k, winner="Down", up=0, down=10, cost=9.72, pnl=0.28, duration=86400), unit="pmbot-daily-live",
                               mode="live")
    assert "<b>Нет</b>" in msg and "Нет 10" in msg and "Up" not in msg and "+0.28$" in msg
    for ev in ("capital_stop", "peer_stop"):                                # the fleet's texts speak of all live bots: not this unit's
        m = notify.event_message(ev, dict(limit=40, drawdown=38.9, since="2026-12-24", wallet_day=-39.0), unit="pmbot-daily-live", mode="live")
        assert "Остальных ботов это не касается" in m and "Живые боты вместе" not in m


def test_status_card_shows_the_test_money_and_no_chainlink_warning(tmp_path, clock, monkeypatch):
    monkeypatch.delenv("PMBOT_CHAINLINK_API_KEY", raising=False)
    bot = make(tmp_path, clock, live=True)
    price(bot, clock, 100 * lead(6))
    market(bot, "above", 100.0, math.inf, yes=0.97)
    asyncio.run(decide(bot, clock))
    from dataclasses import asdict
    monkeypatch.setattr(ops, "load_toml", lambda p: {"lock": asdict(bot.cfg.lock), "risk": asdict(bot.cfg.risk), "execution": {"mode": "live"}})
    s = {"unit": "pmbot-daily-live", "config": "x", "state": "active", "pnl_today": 0.0, "settles": [], "wins": 0, "losses": 0, "pnl_all": None,
         "pnl_by_day": {}, "open_worst": 9.9, "killed": False, "kill_reason": "", "manual_hold": False}
    card = "\n".join(notify._card(s, True))
    assert "ждёт ключ" not in card and "свои деньги теста, итог +0.00$" in card and "из 40$" in card and "до остановки теста 40.00$" in card
    assert ops.shared_budget_line([s]) == ""                              # the fleet's line belongs to the lock units
    bot.risk["realized_by_day"] = {"2026-12-01": -5.0, time.strftime("%Y-%m-%d", time.gmtime(clock[0])): -36.0}
    bot._save_state()
    assert "тест остановлен по потерям" in ops.own_budget_line(s)


# ------------------------------------------------------------------------------------------------ the second contract of the exchange
@pytest.mark.parametrize("amount,state,on", [(10**30, "ok", True), (0, "none", False), (None, "unknown", True), ("boom", "unknown", True)])
def test_range_markets_are_left_out_without_the_wallets_approval(tmp_path, clock, amount, state, on):
    """Read-only at the start: a refused range order would keep its $10 of the budget reserved to the end of the day (an unknown answer)."""
    from polymarket.environments import PRODUCTION
    from pmbot import notify
    from pmbot.bot import alerts
    bot = make(tmp_path, clock, live=True)
    asked = []

    async def allowance(**kw):
        asked.append(kw)
        if amount == "boom":
            raise TimeoutError
        have = {PRODUCTION._config.standard_exchange: 5}
        if amount is not None:
            have[PRODUCTION._config.neg_risk_exchange.lower()] = amount
        return SimpleNamespace(balance=300_000_000, allowances=have)
    bot.broker.b.client.get_balance_allowance = allowance
    bot.broker.b.journal = bot.j
    bot.broker.nr_ok = asyncio.run(bot.broker.neg_risk_allowed())
    assert bot.broker.nr_ok is on and asked == [{"asset_type": "COLLATERAL"}]
    log = bot.j.all("nr_allowance")
    assert len(log) == 1 and log[0]["state"] == state and "0x" not in str(log)
    assert len(bot.j.all("nr_off")) == (0 if on else 1)
    m = dict(closed=False, accepting=True, end=END, fee_rate=0.01, lo=94000.0, hi=96000.0, slug="s", condition_id="c", token_yes="y", token_no="n",
             tick=0.001, min_size=5)
    bot._add_markets("btc", [m], "range")
    bot._add_markets("btc", [{**m, "hi": float("inf")}], "above")
    assert sorted(v["market"] for v in bot.meta.values()) == (["above", "range"] if on else ["above"])
    assert "nr_off" in alerts.ALERT_TYPES and "nr_off" in alerts.LIVE_ONLY
    assert "только" in notify.event_message("nr_off", {}, unit="pmbot-daily-live", mode="live")


def test_the_check_runs_at_the_live_start(tmp_path, clock, monkeypatch):
    bot = make(tmp_path, clock, live=True)

    async def start(self):
        return True

    async def allowed(self):
        return False
    monkeypatch.setattr(lock.LiveTaker, "start", start)
    monkeypatch.setattr(D.DailyLiveTaker, "neg_risk_allowed", allowed)
    assert asyncio.run(bot.broker.start()) is True and bot.broker.nr_ok is False
    paper = make(tmp_path / "p", clock)
    assert getattr(paper.broker, "nr_ok", True)


# ------------------------------------------------------------------------------------------------ 2-8 h before the end (reports/166, paper)
def minutes(n, sig, start=1_700_000_000 // 60 * 60, p=100.0):
    """n + 1 minute closes that move by +-sig * sqrt(60) every minute"""
    out = {start: p}
    for k in range(n):
        p *= math.exp(sig * math.sqrt(60.0) * (1 if k % 2 else -1))
        out[start + 60 * (k + 1)] = p
    return out


def test_geo_sigma_is_the_mean_of_four_windows():
    c = minutes(10_081, 2e-4)
    assert D.geo_sigma(c) == pytest.approx(2e-4)
    last = max(c)
    for t in range(last - 59 * 60, last + 1, 60):              # the last hour is four times as wild
        c[t] = c[t - 60] * math.exp(8e-4 * math.sqrt(60.0) * (1 if t // 60 % 2 else -1))
    w = [math.sqrt((60 * 16 + (n - 60)) / n) for n in D.GEO_MIN]
    assert D.geo_sigma(c) == pytest.approx(2e-4 * math.prod(w) ** 0.25)
    for t in [last - 60 * k for k in (5, 6, 7)]:
        del c[t]
    assert D.geo_sigma(c) is not None                          # a few missing minutes are left out
    for k in range(8, 20):
        c.pop(last - 60 * k, None)
    assert D.geo_sigma(c) is None and D.geo_sigma({}) is None  # a tenth of the hour is missing


def test_the_long_table_goes_with_its_own_sigma_and_hours(tmp_path):
    t = D.DayTable(ROOT / "config" / "daily_long_tables.npz")
    assert t.sigma_kind == "geo" and table().sigma_kind == ""
    assert (np.diff(t.mids) > 0).all() and t.mids[0] <= 120 - 480 and t.mids[-1] >= 0          # covers 480 .. 120 minutes left
    far, near = (1 - t.p_yes(0.0, 100 * math.exp(4 * 1e-4 * math.sqrt(h * 3600)), 100.0, 1e-4, h * 3600) for h in (7.9, 2.1))
    assert 0.002 < far < near < 0.02                            # 4 sigma away: 0.5-1 % lost, never the 0.003 % of a normal distribution
    with pytest.raises(ValueError):                             # a table with the wrong sigma is refused at the start
        D.DailyBot(lock.load_lock_config(str(ROOT / "config/daily.toml"), {"lock": {"day_table": str(ROOT / "config/daily_long_tables.npz")}}), J(),
                   broker=AbovePaperTaker(None))


def test_the_long_config_is_the_daily_rule_earlier_and_paper_only():
    a, b = lock_dict("config/daily.toml"), lock_dict("config/daily_long.toml")
    assert {k for k in {**a, **b} if a.get(k) != b.get(k)} == {"rel_lo", "rel_hi", "day_table", "day_sigma"}
    assert (b["rel_lo"], b["rel_hi"], b["day_sigma"]) == (-28500.0, -6900.0, "geo")
    path = str(ROOT / "config/daily_long.toml")
    c = lock.load_lock_config(path)
    assert c.risk.max_open_usd == 100 and c.execution.mode == "paper" and c.risk.state_file == "data/state/daily_long.json"
    for bad in ({"execution": {"mode": "live"}}, {"lock": {"rel_hi": 0.0}}, {"lock": {"rel_lo": -40000.0}}, {"lock": {"day_sigma": "x"}},
                {"lock": {"day_fav_min": 0.7}}, {"lock": {"day_sigma": ""}}):
        with pytest.raises(ValueError):
            lock.load_lock_config(path, overrides=bad)
    svc = (ROOT / "deploy" / "pmbot-daily-long.service").read_text()
    assert "config/daily_long.toml" in svc and "--live" not in svc
    inst = (ROOT / "deploy" / "install_units.sh").read_text()
    for name in ("START_ONCE", "AUTOSTART"):
        assert "pmbot-daily-long" in re.search(rf'(?m)^{name}="([^"]*)"', inst).group(1).split()
    assert "pmbot-daily-long" in ops.BOT_UNITS and "pmbot-daily-long" in notify.BOTS


def test_the_long_bot_buys_hours_before_and_drops_its_books_after(tmp_path, clock, monkeypatch):
    cfg = lock.load_lock_config(str(ROOT / "config/daily_long.toml"), overrides={"risk": {"state_file": str(tmp_path / "s.json"), "kill_file": ""}})
    j = J()
    bot = D.DailyBot(cfg, j, broker=AbovePaperTaker(None, exec_ms=0))
    bot.broker.st = bot.st
    clock[0] = float(END - 5 * 3600)
    rows = minutes(10_090, 1e-4, start=int(clock[0]) // 60 * 60 - 10_091 * 60)
    asked = []

    def get_json(url, params, tries, timeout):
        asked.append(params["startTime"] // 1000)
        ts = [t for t in sorted(rows) if t >= params["startTime"] // 1000][: params["limit"]]
        return [[t * 1000, 0, 0, 0, str(rows[t]), 0, t * 1000 + 59_999] for t in ts]
    monkeypatch.setattr(D, "get_json", get_json)
    s = bot._geo_now("btc")
    assert s == pytest.approx(1e-4, rel=1e-6) and len(asked) == 11                    # a week at 1000 minutes a request
    rows[max(rows) + 60] = rows[max(rows)]
    clock[0] += 60
    assert bot._geo_now("btc") is not None and len(asked) == 12                       # then only the new minutes
    bot.slow["btc"] = (s, clock[0])
    bot.hsig["btc"] = SimpleNamespace(sigma=lambda n: 9.0, last_sec=None)             # the 1 s sigma does not count here
    assert bot.sigma("btc", clock[0]) == s and bot.sigma("btc", clock[0] + 601) is None
    S = 100_000.0
    price(bot, clock, S)
    bot.slow["btc"] = (s, clock[0])
    K = S * math.exp(-7 * s * math.sqrt(END - clock[0]))
    w = market(bot, "above", K, math.inf, yes=0.98)
    sig, ctx = bot._signal(w, clock[0] * 1000)
    assert sig and sig["side"] == "U" and ctx["fair"] >= 0.995
    clock[0] = float(END - 3600)                                                      # the last two hours belong to the other bot
    price(bot, clock, S)
    bot.slow["btc"] = (s, clock[0])
    assert bot._signal(w, clock[0] * 1000)[1]["why"] == "time"
    bot.meta[w.key] = dict(end=END, slug="s", condition_id="c", token_yes="y", token_no="n", tick=0.001, min_size=5, market="above", lo=K, hi=math.inf)
    bot._sync_windows(clock[0])
    assert w.key not in bot.st.windows and w.key in bot.meta                          # no books any more, still known for the settlement
