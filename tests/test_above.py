"""lock.zone = "above" (reports/109): the daily "<coin> above K on <date>" markets, AboveBot, paper only."""
import asyncio
import json
import math
import os
import re
import time

import pytest

from pmbot.bot.above import (DAY, AboveBot, AbovePaperTaker, AboveWindow, above_key, above_slug, decide_above, minute_sigma,
                             parse_above_event, parse_key)
from pmbot.bot.lock import load_lock_config
from pmbot.bot.state import Book, State

ROOT = os.path.join(os.path.dirname(__file__), "..")
ABOVE = os.path.join(ROOT, "config", "above.toml")


class _J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))


def _event(end_iso="2026-12-03T17:00:00Z", closed=False, prices=("0.97", "0.03"), strikes=("90,000", "92,000")):
    return {"slug": "bitcoin-above-on-december-3-2026", "endDate": end_iso, "markets": [
        {"conditionId": f"0xc{i}", "groupItemTitle": k, "outcomes": '["Yes", "No"]', "clobTokenIds": f'["y{i}", "n{i}"]',
         "outcomePrices": json.dumps(list(prices)), "endDate": end_iso, "closed": closed, "acceptingOrders": not closed,
         "orderPriceMinTickSize": 0.001, "orderMinSize": 5, "feeSchedule": {"rate": 0.01, "exponent": 1, "takerOnly": True}}
        for i, k in enumerate(strikes)]}


# ------------------------------------------------------------------------------------------------ config
def test_config_is_paper_daily_and_the_replayed_rule():
    cfg = load_lock_config(ABOVE)
    c, r = cfg.lock, cfg.risk
    assert cfg.execution.mode == "paper" and c.zone == "above" and c.duration == 86400
    assert c.assets == ["btc", "eth"]
    assert c.rel_lo == -6900 and c.rel_hi == 290                 # 2 h .. 10 s before the end (rel from end - 300)
    assert c.z_min == 3 and c.ask_lo == 0.95 and c.a_max == 0.99
    assert c.max_entries_per_window == 5 and c.fair_gap_s == 60 and c.slow_sigma_h == 6
    assert r.state_file and r.resume_next_day and r.daily_loss_limit >= 1000


@pytest.mark.parametrize("over", [
    {"execution": {"mode": "live"}, "risk": {"resume_next_day": False}},     # paper only
    {"lock": {"duration": 3600}},                                          # zone above = daily windows only
    {"lock": {"rel_lo": -30000.0}},                                        # at most 6 h before the end
    {"lock": {"assets": ["doge"]}},                                        # no daily "above" events
    {"lock": {"fair_gap_s": 0.0}},                                         # several entries need a gap
    {"lock": {"max_entries_per_window": 11}},
    {"lock": {"ask_lo": 0.94}},                                            # below a_min
    {"lock": {"tiers": [[0.95, 0.96]]}},
])
def test_above_validation(over):
    with pytest.raises(ValueError):
        load_lock_config(ABOVE, overrides=over)


def test_daily_duration_is_only_for_the_above_and_the_early_zone():
    """A one-day window is the daily "above" markets (zone above, reports/109) or the daily Up/Down markets (zone early, reports/113):
    no other zone, and never with real money."""
    with pytest.raises(ValueError, match="86400"):                                     # the closing-minute rule (zone close)
        load_lock_config(os.path.join(ROOT, "config", "lock15_tier.toml"), overrides={"lock": {"duration": 86400}})
    with pytest.raises(ValueError, match="86400"):
        load_lock_config(os.path.join(ROOT, "config", "lock_fair.toml"), overrides={"lock": {"duration": 86400}})
    with pytest.raises(ValueError, match="measurement"):          # reports/139: real money only as the 5-share measurement unit
        load_lock_config(os.path.join(ROOT, "config", "lock15_early_live.toml"), overrides={"lock": {"duration": 86400}})
    assert load_lock_config(os.path.join(ROOT, "config", "lock15_early.toml"),
                            overrides={"lock": {"duration": 86400}}).lock.duration == 86400


# ------------------------------------------------------------------------------------------------ markets
def test_slug_key_and_event_parsing():
    end = 1796317200                                              # 2026-12-03 17:00 UTC
    assert time.strftime("%Y-%m-%d %H:%M", time.gmtime(end)) == "2026-12-03 17:00"
    assert above_slug("btc", end) == "bitcoin-above-on-december-3-2026"
    assert above_slug("eth", end - 3600) == "ethereum-above-on-december-3-2026"
    k = above_key("eth", 3150.5, end - DAY)
    assert k == f"eth@3150.5-{end - DAY}" and parse_key(k) == ("eth", 3150.5, end - DAY)
    assert parse_key(above_key("btc", 92000.0, end - DAY)) == ("btc", 92000.0, end - DAY)
    ms = parse_above_event(_event())
    assert [m["k"] for m in ms] == [90000.0, 92000.0]
    assert ms[0]["token_yes"] == "y0" and ms[0]["token_no"] == "n0" and ms[0]["end"] == end
    assert ms[0]["winner"] is None and ms[0]["fee_rate"] == 0.01 and ms[0]["accepting"]
    won = parse_above_event(_event(closed=True, prices=("0", "1")))
    assert won[0]["winner"] == "No"
    # a "1" price of an open market is not a result
    assert parse_above_event(_event(closed=False, prices=("1", "0")))[0]["winner"] is None
    w = AboveWindow(asset="btc", start=end - DAY, slug="s", condition_id="c", token_up="y", token_down="n", end=end, k=92000.0)
    assert w.key == f"btc@92000-{end - DAY}"


def test_minute_sigma_is_the_rms_of_60s_returns_per_second():
    closes = [100.0]
    for i in range(200):
        closes.append(closes[-1] * math.exp(6e-4 if i % 2 else -6e-4))
    assert minute_sigma(closes) == pytest.approx(6e-4 / math.sqrt(60))
    assert minute_sigma(closes[:50]) is None


# ------------------------------------------------------------------------------------------------ rule
def _c():
    return load_lock_config(ABOVE).lock


END = 1796317200
SIG = 1e-4                                                        # 1 bp per sqrt(s)


def _decide(S=None, K=100.0, t_before=3600.0, ask_y=(0.97, 200.0), ask_n=(0.04, 200.0), mv1=0.0, mv3=0.0, sigma=SIG):
    if S is None:
        S = K * math.exp(3.5 * SIG * math.sqrt(t_before))         # z = 3.5 for Yes
    now = (END - t_before) * 1000
    return decide_above(_c(), END, K, now, S, sigma, S * math.exp(-mv1 * 1e-4), S * math.exp(-mv3 * 1e-4), ask_y, ask_n)


def test_decide_buys_the_decided_side_at_095_099():
    sig, ctx = _decide()
    assert sig and sig["side"] == "U" and sig["limit"] == 0.99 and sig["z"] == pytest.approx(3.5, abs=1e-3)
    S = 100.0 * math.exp(-3.2 * SIG * 60)                         # No leads by 3.2 sigma, 1 h before the end
    sig, ctx = _decide(S=S, ask_y=(0.02, 100.0), ask_n=(0.95, 50.0))
    assert sig and sig["side"] == "D" and sig["ask"] == 0.95


@pytest.mark.parametrize("kw, why", [
    ({"S": 100.0 * math.exp(2.9 * SIG * 60)}, "z"),
    ({"ask_y": (0.991, 100.0)}, "ask_too_high"),
    ({"ask_y": (0.94, 100.0)}, "ask_too_low"),
    ({"ask_y": None}, "no_ask"),
    ({"t_before": 7300.0}, "time"),                                # earlier than 2 h before the end
    ({"t_before": 5.0}, "time"),                                   # the last 10 s
    ({"sigma": None}, "no_sigma"),
    ({"mv3": -12.0}, "binance_against"),
    ({"mv1": 20.0}, "binance_jump"),
])
def test_decide_filters(kw, why):
    sig, ctx = _decide(**kw)
    assert sig is None and ctx["why"] == why


def test_close_equal_to_strike_is_no():
    j = _J()
    bot = _bot(j)
    key = above_key("btc", 100.0, END - DAY)
    bot.entries[key] = [{"side": "U", "shares": 10.0, "price": 0.97, "cost": 9.7, "fee": 0.003, "t": 0, "limit": 0.99, "p": 0.99}]
    bot._provisional_close(key, 100.0)                            # "higher than the price": equal = No
    assert bot.risk["provisional"][key] == pytest.approx(-9.703)
    assert [kw["winner"] for k, kw in j.ev if k == "provisional"] == ["Down"]


# ------------------------------------------------------------------------------------------------ paper fills
def test_paper_taker_daily_fee_and_own_fills_out_of_unchanged_levels():
    st = State(["btc"])
    st.books["tok"] = Book(asks={0.96: 30.0, 0.98: 50.0, 0.995: 500.0})
    pt = AbovePaperTaker(st, exec_ms=0)
    px, got, fee = asyncio.run(pt.buy("tok", "k", "U", 0.99, 60.0))
    assert got == pytest.approx(60.0) and px == pytest.approx((30 * 0.96 + 30 * 0.98) / 60)
    assert fee == pytest.approx(0.01 * (30 * 0.96 * 0.04 + 30 * 0.98 * 0.02))      # rate 0.01, not 0.07
    # 60 s later the book shows the same levels: what we took is not there any more
    px, got, fee = asyncio.run(pt.buy("tok", "k", "U", 0.99, 60.0))
    assert got == pytest.approx(20.0) and px == pytest.approx(0.98)
    # a level that changed size is a new level (its old shares are gone)
    st.books["tok"].asks[0.96] = 40.0
    px, got, fee = asyncio.run(pt.buy("tok", "k", "U", 0.99, 60.0))
    assert got == pytest.approx(40.0) and px == pytest.approx(0.96)


# ------------------------------------------------------------------------------------------------ the bot
def _bot(j, tmp=None, **risk):
    over = {"risk": {"state_file": str(tmp / "s.json") if tmp else "", "kill_file": "", **risk}}
    cfg = load_lock_config(ABOVE, overrides=over)
    st = State(cfg.lock.assets)
    bot = AboveBot(cfg, j, broker=AbovePaperTaker(st, exec_ms=0))
    bot.st = st
    return bot


def _ready(bot, now_s, end, K, lead_sig=3.5, ask=0.97, size=500.0):
    """A strike window of `bot` in the zone: Binance S at lead_sig sigma above K, a Yes ask, fresh feeds and sigma."""
    st = bot.st
    w = AboveWindow(asset="btc", start=end - DAY, slug="s", condition_id="c", token_up="y", token_down="n", end=end, k=K)
    st.add_window(w)
    S = K * math.exp(lead_sig * SIG * math.sqrt(end - now_s))
    px = st.prices["btc"]
    for k in range(40):
        px.bn_hist.append((now_s * 1000 - 4000 + k * 100, S))
    px.bn_last_rx = now_s * 1000
    st.books["y"] = Book(asks={ask: size})
    st.books["n"] = Book(asks={0.05: size})
    st.feed_alive["clob"]["btc"] = now_s * 1000
    bot.slow["btc"] = (SIG, now_s)
    return w


def test_bot_enters_up_to_five_times_60s_apart(tmp_path):
    j = _J()
    bot = _bot(j, tmp_path)
    now_s = int(time.time())
    end = now_s + 3600
    w = _ready(bot, now_s, end, 100.0)

    async def go(t):
        await bot.decide_once(t)
        await asyncio.sleep(0.02)
    asyncio.run(go(now_s * 1000))
    es = bot.entries.get(w.key)
    assert es and len(es) == 1 and es[0]["side"] == "U" and es[0]["shares"] == 100 and es[0]["price"] == 0.97
    asyncio.run(go(now_s * 1000 + 1000))                          # within the 60 s gap: nothing
    assert len(bot.entries[w.key]) == 1
    for i in range(1, 8):                                         # every 61 s a new entry, at most 5
        bot.st.books["y"] = Book(asks={0.97: 500.0 + i})            # a changed level: fresh shares for the paper fill
        bot.st.feed_alive["clob"]["btc"] = (now_s + 61 * i) * 1000
        bot.st.prices["btc"].bn_hist.append(((now_s + 61 * i) * 1000, bot.st.prices["btc"].bn_mid()))
        bot.st.prices["btc"].bn_last_rx = (now_s + 61 * i) * 1000
        bot.slow["btc"] = (SIG, now_s + 61 * i)
        asyncio.run(go((now_s + 61 * i) * 1000))
    assert len(bot.entries[w.key]) == 5
    assert sum(1 for k, _ in j.ev if k == "lock_entry") == 5


def test_bot_settles_from_binance_then_gamma(tmp_path, monkeypatch):
    j = _J()
    bot = _bot(j, tmp_path)
    end = int(time.time()) - 120                                  # ended two minutes ago
    key = above_key("btc", 92000.0, end - DAY)
    bot.entries[key] = [{"side": "D", "shares": 100.0, "price": 0.97, "cost": 97.0, "fee": 0.03, "t": 0, "limit": 0.99, "p": 0.99}]
    monkeypatch.setattr("pmbot.bot.above.fetch_resolution_close", lambda a, e: 91000.0)
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end))
    monkeypatch.setattr("pmbot.bot.above.fetch_event", lambda slug: _event(end_iso=iso, closed=True, prices=("0", "1")))

    async def go():
        try:
            await asyncio.wait_for(bot.settle_loop(), 0.6)
        except asyncio.TimeoutError:
            pass
    asyncio.run(go())
    assert key not in bot.entries and key in bot.risk["settled"]
    st = [kw for k, kw in j.ev if k == "settle"]
    assert len(st) == 1 and st[0]["winner"] == "Down" and st[0]["pnl"] == pytest.approx(100 - 97.03)
    assert [kw["winner"] for k, kw in j.ev if k == "provisional"] == ["Down"]


def test_open_entries_survive_a_restart(tmp_path):
    bot = _bot(_J(), tmp_path)
    key = above_key("eth", 3100.0, END - DAY)
    bot.entries[key] = [{"side": "U", "shares": 5.0, "price": 0.96, "cost": 4.8, "fee": 0.0, "t": 0, "limit": 0.99, "p": 0.99}]
    bot._save_state()
    bot2 = _bot(_J(), tmp_path)
    assert list(bot2.entries) == [key]


def test_sigma_needs_a_fresh_60s_sigma_and_takes_the_larger():
    bot = _bot(_J())
    assert bot.sigma("btc", 1000.0) is None
    bot.slow["btc"] = (1e-4, 1000.0)
    assert bot.sigma("btc", 1000.0) == pytest.approx(1e-4)
    h = bot.hsig["btc"]
    h.buckets = {10: [3600 * 4e-8, 3600]}                         # 1 s sigma 2 bp
    assert bot.sigma("btc", 1000.0) == pytest.approx(2e-4)
    assert bot.sigma("btc", 1000.0 + 601) is None                 # the REST sigma is stale: no entries


# ------------------------------------------------------------------------------------------------ wiring
def test_unit_is_wired_and_started_once():
    from pmbot import notify, ops
    text = open(os.path.join(ROOT, "deploy", "pmbot-above.service")).read()
    assert "--config config/above.toml" in text and "--live" not in text
    assert "pmbot-above" in ops.BOT_UNITS and "pmbot-above" in notify.BOTS
    for f in ("install_units.sh", "autoupdate.sh"):
        assert " pmbot-above " in open(os.path.join(ROOT, "deploy", f)).read(), f
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    assert "pmbot-above" in re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()
    assert "pmbot-above" in re.search(r'(?m)^RETIRED="([^"]*)"', inst).group(1).split()      # its rule is live in "Дневные рынки" (reports/162-163)
    from pmbot.ops import bot_paths
    p = bot_paths("pmbot-above")
    assert p and "journal-above" in str(p)
