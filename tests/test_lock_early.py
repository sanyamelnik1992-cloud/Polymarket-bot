"""lock.zone = "early" (reports/80-81): the leader 1-5 minutes before the end, one-hour sigma, asks 0.985-0.99 only."""
import asyncio
import math
import os

import pytest

from pmbot.bot.lock import LockBot, PaperTaker, decide_early, fak_budget, load_lock_config
from pmbot.bot.state import State, Window
from pmbot.lockmodel import EARLY_AVG_VAR, HourSigma, early_z

ROOT = os.path.join(os.path.dirname(__file__), "..")
T = 1_794_000_000          # a window start (multiple of 900)
EARLY5 = os.path.join(ROOT, "config", "lock_early.toml")
EARLY15 = os.path.join(ROOT, "config", "lock15_early.toml")


class _J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))


def test_hour_sigma_is_the_rms_of_the_last_hour_and_survives_a_restart():
    h = HourSigma(3600)
    h.on_print(1000, 100.0)
    assert h.sigma(min_n=1) is None
    v = 100.0
    for s in range(1001, 1001 + 1800):                   # +-1 bp every second
        v *= math.exp(1e-4 if s % 2 else -1e-4)
        h.on_print(s, v)
    assert h.sigma(min_n=1800) == pytest.approx(1e-4, rel=1e-6)
    assert h.sigma(min_n=3600) is None                   # not trusted before min_n seconds of returns
    # an hour of a calm market afterwards pushes the old returns out of the window
    for s in range(2801, 2801 + 4000):
        h.on_print(s, v)
    assert h.sigma(min_n=1) == pytest.approx(0.0, abs=1e-12)
    assert h.n <= 3600 + 60
    # missing seconds are zero returns (forward fill), at most 120 of them
    h2 = HourSigma(3600)
    h2.on_print(0, 100.0)
    h2.on_print(5, 100.0 * math.exp(2e-4))
    assert h2.n == 5 and h2.sigma(min_n=1) == pytest.approx(math.sqrt(4e-8 / 5))
    # state file round trip
    h3 = HourSigma(3600)
    h3.load(h.to_dict())
    assert h3.n == h.n and h3.last_sec == h.last_sec and h3.sigma(min_n=1) == pytest.approx(h.sigma(min_n=1), abs=1e-15)


def test_early_z_counts_the_wait_and_the_closing_average():
    assert EARLY_AVG_VAR == pytest.approx(sum(min(i, j) for i in range(60) for j in range(60)) / 3600, abs=0.01)
    # 30 bp ahead, sigma 1 bp / s, 100 s to the first closing print: 30 / sqrt(119.5)
    assert early_z(100.3, 100.0, 1e-4, 100.0) == pytest.approx(math.log(1.003) / (1e-4 * math.sqrt(119.5)))
    assert early_z(99.7, 100.0, 1e-4, 100.0) < -2.7
    assert early_z(100.3, 100.0, None, 100.0) == 0.0


def _inputs(lead_bp=35.0, sigma=1e-4, rel=200.0, Tc=T, ask_up=(0.99, 500.0), ask_dn=(0.02, 500.0)):
    K = 100.0
    now = int((Tc + rel) * 1000)
    S = K * math.exp(lead_bp * 1e-4)
    cl = (S, now - 1000, now - 400)                      # (value, print ts, received)
    return dict(T=Tc, K=K, now_ms_=now, cl_last=cl, sigma=sigma, bn_now=75000.0, bn_at_last=75000.0, bn_1s=75000.0,
                bn_3s=75000.0, ask_up=ask_up, ask_dn=ask_dn)


def test_configs_are_paper_and_early():
    for path, dur, lo, hi in ((EARLY5, 300, 120.0, 238.0), (EARLY15, 900, 0.0, 180.0)):
        cfg = load_lock_config(path)
        c = cfg.lock
        assert cfg.execution.mode == "paper" and c.zone == "early" and c.duration == dur
        assert (c.rel_lo, c.rel_hi) == (lo, hi)               # 5m: 180-62 s before the end; 15m: 300-120 s (reports/80-81)
        assert c.z_min == 4.0 and c.z_agree == 3.5 and c.a_max == 0.99 and c.sigma_window_s == 3600
        assert c.ask_lo == (0.98 if dur == 900 else 0.985)  # reports/126: 15m floor 0.98 (5m paper unchanged)
        assert not c.tiers and not c.hedge_p and not c.big_shares
    a, b = load_lock_config(EARLY5), load_lock_config(EARLY15)
    assert a.lock.assets == ["btc", "sol", "xrp"] and b.lock.assets == ["btc", "eth", "sol", "xrp"]   # reports/81: no ETH on 5m
    assert a.journal_dir != b.journal_dir and a.risk.state_file != b.risk.state_file


@pytest.mark.parametrize("bad", [
    {"rel_lo": 240.0, "rel_hi": 299.5},          # the early rule ends before the closing TWAP
    {"z_min": 1.0},
    {"ask_lo": 0.995},                           # above a_max
    {"tiers": [[0.99, 0.98]], "theta": 0.99},
    {"hedge_p": 0.65},
])
def test_early_validation(bad):
    with pytest.raises(ValueError):
        load_lock_config(EARLY5, overrides={"lock": bad})
    with pytest.raises(ValueError):
        load_lock_config(overrides={"lock": {"zone": "middle"}})


def test_decide_early_buys_the_leader_at_099():
    c = load_lock_config(EARLY5).lock
    sig, ctx = decide_early(c, **_inputs())
    assert sig and sig["side"] == "U" and sig["limit"] == 0.99 and sig["ask"] == 0.99, ctx
    assert ctx["tau0"] == pytest.approx(38.0) and ctx["z"] == pytest.approx(35 / math.sqrt(57.5), rel=1e-3)
    sig, ctx = decide_early(c, **_inputs(lead_bp=-35.0, ask_up=(0.02, 500.0), ask_dn=(0.988, 50.0)))
    assert sig and sig["side"] == "D" and sig["ask"] == 0.988, ctx


@pytest.mark.parametrize("change,why", [
    ({"lead_bp": 25.0}, "z"),                         # 25 / sqrt(57.5) = 3.3 < 4
    ({"ask_up": (0.98, 500.0)}, "ask_too_low"),       # a cheaper seller knows more (reports/80)
    ({"ask_up": (0.995, 500.0)}, "ask_too_high"),
    ({"ask_up": None}, "no_ask"),
    ({"rel": 239.0}, "time"),                         # the closing TWAP has started: the closing-minute bots decide there
    ({"rel": 110.0}, "time"),                         # more than 180 s before the end
    ({"sigma": None}, "no_sigma"),
    ({"bn_1s": 75000 * (1 + 2e-4)}, "binance_against"),
    ({"stale": True}, "cl_stale"),
    ({"agree": True}, "agree"),
])
def test_decide_early_filters(change, why):
    c = load_lock_config(EARLY5).lock
    kw = _inputs(**{k: v for k, v in change.items() if k in ("lead_bp", "ask_up", "rel", "sigma")})
    if "bn_1s" in change:
        kw["bn_1s"] = change["bn_1s"]
    if change.get("stale"):
        kw["cl_last"] = (kw["cl_last"][0], kw["cl_last"][1], kw["now_ms_"] - 5000)
    if change.get("agree"):          # Binance says +35 bp, the received prints only +10 bp: wait for Chainlink
        kw["cl_last"] = (100.0 * math.exp(10e-4), kw["cl_last"][1], kw["cl_last"][2])
        kw["bn_now"] = 75000.0 * math.exp(25e-4)
        kw["bn_1s"] = kw["bn_3s"] = kw["bn_now"]
    sig, ctx = decide_early(c, **kw)
    assert sig is None and ctx["why"] == why, ctx


def test_decide_early_shock_pause_scales_with_sigma():
    """reports/136 (14 Dec 13:12 UTC): SOL and XRP were bought 0.3 s after a 5.3 / 3.9 bp Binance move of the whole market (ETH, SOL, XRP and
    BTC all fell together) and the price snapped back in the last 77 s: -$54.5. The early rule had no shock pause (the Ступени have one since
    10 Nov, reports/55 + 58). lock.shock_bp + lock.shock_sigmas now work in decide_early as in decide_state: no entry while the largest 3 s
    Binance move of the last shock_s seconds is above max(shock_bp, shock_sigmas * sigma * sqrt(3))."""
    import dataclasses
    base = load_lock_config(EARLY5).lock
    assert base.shock_bp == 0.0 and base.shock_sigmas == 0.0                    # off by default: every unit without the keys is unchanged
    sig, ctx = decide_early(base, **_inputs(), shock=lambda: 99.0)
    assert sig and "shock_bp" not in ctx                                        # off: the callable is never even asked
    c = dataclasses.replace(base, shock_bp=2.5, shock_sigmas=3.0)
    sig, ctx = decide_early(c, **_inputs())                                     # no shock information (old callers): unchanged
    assert sig and "shock_bp" not in ctx
    lim = 3.0 * 1.0 * math.sqrt(3)                                              # sigma 1 bp / s: 5.196 bp
    sig, ctx = decide_early(c, **_inputs(sigma=1e-4), shock=lambda: 5.0)
    assert sig and ctx["shock_bp"] == 5.0 and ctx["shock_lim"] == pytest.approx(lim, abs=1e-3)
    sig, ctx = decide_early(c, **_inputs(sigma=1e-4), shock=5.3)
    assert sig is None and ctx["why"] == "shock" and ctx["shock_bp"] == 5.3
    # the same 3 bp move is a shock in a calm market (sigma 0.5 bp: limit 2.6 bp) and an ordinary move in a hot one (sigma 1 bp: 5.2 bp)
    sig, ctx = decide_early(c, **_inputs(sigma=0.5e-4, lead_bp=17.0), shock=3.0)
    assert sig is None and ctx["why"] == "shock" and ctx["shock_lim"] == pytest.approx(2.598, abs=1e-3)
    sig, ctx = decide_early(c, **_inputs(sigma=1e-4), shock=3.0)
    assert sig, ctx
    # the floor: in a very calm market the limit is shock_bp, not 3 sigma
    sig, ctx = decide_early(c, **_inputs(sigma=0.3e-4, lead_bp=10.0), shock=2.6)
    assert sig is None and ctx["why"] == "shock" and ctx["shock_lim"] == 2.5
    sig, ctx = decide_early(c, **_inputs(sigma=0.3e-4, lead_bp=10.0), shock=2.4)
    assert sig, ctx
    # shock_sigmas 0 = the fixed threshold of before
    fixed = dataclasses.replace(base, shock_bp=2.5)
    sig, ctx = decide_early(fixed, **_inputs(sigma=1e-4), shock=2.6)
    assert sig is None and ctx["why"] == "shock" and "shock_lim" not in ctx
    # lazy: a state that fails an earlier filter never asks for the shock
    calls = []
    sig, ctx = decide_early(c, **_inputs(lead_bp=25.0), shock=lambda: calls.append(1) or 9.0)
    assert sig is None and ctx["why"] == "z" and calls == []


def test_15m_early_zone_is_measured_from_the_anchor():
    c = load_lock_config(EARLY15).lock
    Tc = T + 600                                       # 15m anchor = end - 300
    sig, ctx = decide_early(c, **_inputs(rel=100.0, Tc=Tc, lead_bp=60.0))    # 200 s before the end
    assert sig and ctx["tau0"] == pytest.approx(138.0), ctx
    sig, ctx = decide_early(c, **_inputs(rel=200.0, Tc=Tc, lead_bp=60.0))    # 100 s before the end: too late for this bot
    assert sig is None and ctx["why"] == "time"


def test_early_bot_subscribes_books_early_and_enters_once(tmp_path):
    import time as _t
    cfg = load_lock_config(EARLY5, overrides={"risk": {"state_file": str(tmp_path / "s.json"), "kill_file": ""}})
    j = _J()
    st = State(["btc"])
    bot = LockBot(cfg, j, broker=PaperTaker(st, exec_ms=0))
    bot.st = st
    now_s = int(_t.time())
    start = now_s - 200                                # window second 200: inside the early zone (180-238)
    w = Window(asset="btc", start=start, slug="s", condition_id="c", token_up="tu", token_down="td")
    st.add_window(w)
    key = w.key
    K = 100.0
    for s in range(start - 70, start):
        st.prices["btc"].cl_by_sec[s] = K
    bot.strikes[key] = K
    v = K * math.exp(40e-4)
    px = st.prices["btc"]
    px.cl_by_sec[now_s - 1] = v
    px.cl_last = (v, (now_s - 1) * 1000, now_s * 1000 - 300)
    for k in range(40):
        px.bn_hist.append((now_s * 1000 - 4000 + k * 100, 75000.0))
    st.feed_alive["binance"] = now_s * 1000
    h = bot.hsig["btc"]
    h.last_sec, h.last_v = now_s - 1, v
    h.buckets = {(now_s - 1) // 60: [3600 * 1e-8, 3600]}     # sigma 1 bp / s over the last hour
    from pmbot.bot.state import Book
    st.books["tu"] = Book()
    st.books["tu"].asks = {0.99: 300.0}
    st.books["td"] = Book()
    st.books["td"].asks = {0.02: 300.0}
    st.feed_alive["clob"]["btc"] = now_s * 1000

    async def go():
        await bot.decide_once(now_s * 1000)
        await asyncio.sleep(0.02)
        await bot.decide_once(now_s * 1000 + 50)
        await asyncio.sleep(0.02)
    asyncio.run(go())
    es = bot.entries.get(key)
    assert es and len(es) == 1 and es[0]["side"] == "U" and es[0]["price"] == 0.99 and es[0]["shares"] == cfg.lock.shares
    assert any(k == "lock_entry" for k, _ in j.ev)
    # the hour of returns is written to the state file and read back
    bot._save_state()
    bot2 = LockBot(cfg, _J(), broker=PaperTaker(State(["btc"])))
    assert bot2.hsig["btc"].n == 3600 and bot2.hsig["btc"].sigma(cfg.lock.min_sigma_s) == pytest.approx(1e-4)


def test_every_bot_unit_is_restarted_by_autoupdate():
    """17 Nov: the two early paper bots were missing from deploy/autoupdate.sh and kept the old config after an update."""
    import re
    from pmbot import ops
    s = open(os.path.join(ROOT, "deploy", "autoupdate.sh")).read()
    loop = re.search(r"for u in (pmbot-5m [^;]+); do", s).group(1).split()
    # reports/119: the release recorder and the latency probe restart only when their own code changes (their own block)
    own = set(re.findall(r"systemctl restart --no-block (pmbot-[a-z0-9-]+); RESTARTED", s))
    assert {"pmbot-release-rec", "pmbot-latprobe"} <= own and not own & set(loop)
    assert [u for u in ops.BOT_UNITS + ops.REWARD_UNITS + ops.WEATHER_UNITS + ops.RESEARCH_UNITS if u not in loop and u not in own] == []
    assert "pmbot-lock-early" in loop and "pmbot-lock-15-early" in loop
    assert not [u for u in ops.REWARD_LIVE_UNITS if u in loop]      # the live rewards test is never restarted by an update


def test_15m_early_live_is_its_paper_twin_with_real_money_limits():
    """reports/82 (owner 19 Nov: "плюсовые переводи на реальные деньги ... можешь использовать все что на кошельке"): the 15m early
    sniper trades real money with exactly its paper twin's rule; 30 shares (reports/114), three windows at most, the first loss ends the day and a
    human restarts it. The 5m early bot (paper -$24.51, 4 of 167 lost) stays paper."""
    from pmbot import notify, ops
    paper = load_lock_config(EARLY15)
    live = load_lock_config(os.path.join(ROOT, "config", "lock15_early_live.toml"))
    assert live.execution.mode == "live" and paper.execution.mode == "paper" and load_lock_config(EARLY5).execution.mode == "paper"
    from dataclasses import replace as _repl
    assert live.lock.asset_shares == {"btc": 5, "eth": 5, "sol": 5, "xrp": 5} and paper.lock.asset_shares == {"btc": 30}   # reports/138: live 5 shares a coin
    assert _repl(live.lock, asset_shares=paper.lock.asset_shares) == paper.lock, \
        "the live early sniper must stay identical to its paper twin pmbot-lock-15-early (but for the size, reports/138)"
    # reports/92 (24 Nov, owner: "Давай"): back on money at 5 shares, two windows at most, the FIRST loss ends the day;
    # reports/100 (1 Dec, owner: "давай увеличим деньги в обороте для плюсовых позиций"): 10 shares (166 / 0 at 5 since 24 Nov);
    # reports/109 (3 Dec, owner: "поднимаем лимиты для стратегий", "увеличиваем количество входов"): 15 shares, three windows
    # (212 / 0 since 24 Nov; a loss ~-$14.9 = 4.2 % of the $352 wallet);
    # reports/114 (4 Dec, REAL MONEY, owner: "Так подними лимит уже на этой сумме, если уйдем в минус то я просто докину деньги"):
    # 30 shares on the $353 wallet (a loss ~-$29.7 = 8.4 %), still three windows and the first loss ends the day;
    # reports/124 (8 Dec, REAL MONEY, owner: "... лимиты рабочим стратегиям по максимуму"): 50 shares on ETH / SOL / XRP, BTC keeps
    # 30 (no edge on 96 days, reports/122 section 6); a loss up to -$49.5 = 13 % of the $370 wallet, still three windows
    # reports/138 (14 Dec, REAL MONEY, only smaller; owner: "сделай как считаешь нужным ... что бы мы проигрывали меньше"): 5 shares on
    # every coin (438 live windows = -$9.89 on $7 874: no plus yet), a loss -$4.95; the paper twins keep the full size
    assert live.lock.shares == 50 and live.lock.asset_shares == {"btc": 5, "eth": 5, "sol": 5, "xrp": 5} and live.lock.big_shares == 0
    assert live.risk.daily_loss_limit < 5 * live.lock.ask_lo                        # one 5-share loss still ends the day
    # reports/137 (14 Dec, owner: "предохранители что бы такого не было"): two windows of a slot at most (coins lose together)
    assert live.risk.max_usd_per_entry == 50.0 and live.risk.max_open_entries == 2
    assert live.risk.max_open_usd <= 2 * 50.0
    assert live.risk.resume_next_day is True and live.risk.hold_streak == 2     # reports/134: resumes at 00:00 UTC, not after 2 stop days in a row
    assert 0 < live.risk.daily_loss_limit < 30 * live.lock.ask_lo                   # one loss stops it, also a 30-share BTC one
    assert live.risk.max_usd_per_entry >= fak_budget(live.lock.shares, live.lock.a_max)     # whole 50-share FAKs fit the dollars
    assert (paper.risk.max_open_usd, paper.risk.max_open_entries) == (live.risk.max_open_usd, live.risk.max_open_entries)
    assert live.risk.state_file not in ("", paper.risk.state_file) and live.journal_dir != paper.journal_dir
    text = open(os.path.join(ROOT, "deploy", "pmbot-lock-15-early-live.service")).read()
    assert "--config config/lock15_early_live.toml --live" in text and "CPUWeight=500" in text
    assert "pmbot-lock-15-early-live" in ops.BOT_UNITS and notify.TWINS["pmbot-lock-15-early"] == "pmbot-lock-15-early-live"
    for f in ("autoupdate.sh", "install_units.sh"):
        assert " pmbot-lock-15-early-live " in open(os.path.join(ROOT, "deploy", f)).read(), f


# ------------------------------------------------------------------------------------------------ hourly markets (reports/108)
EARLY1H = os.path.join(ROOT, "config", "lock_1h_early.toml")
EARLY15_LIVE = os.path.join(ROOT, "config", "lock15_early_live.toml")


def _fake_hour_event(slug):
    """A Gamma event of an hourly Up/Down market as parse_event reads it."""
    import json
    return {"slug": slug, "id": "ev-" + slug, "markets": [{
        "conditionId": "0x" + slug, "clobTokenIds": json.dumps(["up-" + slug, "dn-" + slug]), "outcomes": json.dumps(["Up", "Down"]),
        "outcomePrices": json.dumps(["0.5", "0.5"]), "endDate": "2026-12-02T21:00:00Z", "closed": False, "volume": "1000",
        "orderPriceMinTickSize": 0.01}]}


def _hour_bot(tmp_path, assets=None, **lock_over):
    over = {"risk": {"state_file": str(tmp_path / "s.json"), "kill_file": ""},
            "execution": {"cl_feed": "polybolt"}}         # these tests are about the strike from Chainlink's own prints; Pyth: test_pyth_feed.py
    lock = dict(lock_over)
    if assets:
        lock["assets"] = assets
    if lock:
        over["lock"] = lock
    cfg = load_lock_config(EARLY1H, overrides=over)
    return cfg, LockBot(cfg, _J(), broker=PaperTaker(State(cfg.lock.assets)))


def test_1h_early_config_is_the_15m_rule_on_hourly_markets():
    """reports/108 (owner 2 Dec: "Давай, делай бумажный юнит на часовые"): the early sniper on the hourly Up/Down markets, paper. The rule is the
    15m early sniper's (z, ask band, guards, sigma; the size stays 10 shares on paper); the window length, the coins, the decision zone (900-62 s before the end), the strike
    tolerance (priceToBeat is published DURING an hourly window) and the open limits (7 coins) are what differs."""
    import re
    from pmbot import notify, ops
    h, q = load_lock_config(EARLY1H), load_lock_config(EARLY15)
    assert h.execution.mode == "paper" and h.lock.zone == "early" and h.lock.duration == 3600
    assert (h.lock.rel_lo, h.lock.rel_hi) == (-600.0, 238.0)                     # 900 .. 62 s before the end
    assert h.lock.assets == ["btc", "eth", "sol", "xrp", "bnb", "doge", "hype"]
    for f in ("z_min", "z_agree", "a_min", "a_max", "sigma_window_s", "min_sigma_s", "adv1_bp", "adv3_bp", "jump_bp",
              "shock_bp", "tiers", "hedge_p", "big_shares", "entry", "cl_max_age_ms"):
        assert getattr(h.lock, f) == getattr(q.lock, f), f
    # reports/126: the 15m floor 0.98 (ETH / SOL / XRP), the per-coin bands and entries, top-ups and the 0.3 s retry are 15m changes;
    # the hourly paper keeps measuring its own rule
    assert (h.lock.ask_lo, h.lock.max_entries_per_window, h.lock.asset_band, h.lock.asset_entries, h.lock.retry_ms) == (0.985, 1, {}, {}, 1000)
    keep = [0.985, 0.99]
    assert (q.lock.ask_lo, q.lock.max_entries_per_window, q.lock.retry_ms) == (0.98, 3, 300)
    assert q.lock.asset_band == {"btc": [0.991, 0.995], "doge": keep, "bnb": keep, "hype": keep}   # reports/127: BTC 0.991-0.995
    assert q.lock.asset_entries == {"btc": 1, "doge": 1, "bnb": 1, "hype": 1}
    assert h.lock.shares == 10            # the hourly paper unit keeps measuring at 10 shares (the 15m live went to 15 on 3 Dec, reports/109)
    assert not h.lock.tiers and not h.lock.hedge_p and not h.lock.big_shares
    assert h.lock.strike_tol_bp == 5.0 and h.lock.strike_block is True and h.lock.strike_published is True   # reports/113
    assert h.risk.max_usd_per_entry >= h.lock.shares * h.lock.a_max               # one entry fits its dollars
    assert h.risk.max_open_entries == len(h.lock.assets) and h.risk.max_open_usd == len(h.lock.assets) * h.risk.max_usd_per_entry
    assert h.risk.resume_next_day is True                                          # paper: the day stop lifts at 00:00 UTC
    assert h.journal_dir not in ("", q.journal_dir) and h.risk.state_file not in ("", q.risk.state_file)
    # wiring: the unit file, the update's restart list, the installer, Telegram
    text = open(os.path.join(ROOT, "deploy", "pmbot-lock-1h-early.service")).read()
    assert "--config config/lock_1h_early.toml" in text and "--live" not in text and "CPUWeight=20" in text
    assert "pmbot-lock-1h-early" in ops.BOT_UNITS and "pmbot-lock-1h-early" in notify.BOTS
    for f in ("autoupdate.sh", "install_units.sh"):
        assert " pmbot-lock-1h-early " in open(os.path.join(ROOT, "deploy", f)).read(), f
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    assert "pmbot-lock-1h-early" in re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()     # started once on its first deploy
    assert "pmbot-lock-1h-early" not in re.search(r'(?m)^RETIRED="([^"]*)"', inst).group(1).split()


def test_hourly_windows_are_paper_only():
    """reports/108: real money trades 5m / 15m windows only; the hourly markets stay a paper test until the owner says otherwise."""
    live = load_lock_config(EARLY15_LIVE)
    assert live.execution.mode == "live" and live.lock.duration == 900
    with pytest.raises(ValueError, match="measurement"):
        load_lock_config(EARLY15_LIVE, overrides={"lock": {"duration": 3600}})
    with pytest.raises(ValueError, match="measurement"):                        # the paper config (10 shares, 7 windows) with live switched on
        load_lock_config(EARLY1H, overrides={"execution": {"mode": "live"}, "risk": {"resume_next_day": False},
                                             "lock": {"assets": ["btc", "eth"]}})
    assert load_lock_config(EARLY15, overrides={"lock": {"duration": 3600}}).lock.duration == 3600      # paper takes it


def test_hourly_slug_anchor_and_end():
    from pmbot.gamma import slug_for, window_start
    start = window_start(T + 4321, 3600)
    assert start % 3600 == 0 and start <= T + 4321 < start + 3600
    assert slug_for("hype", start, "1h") == f"hype-updown-1h-{start}" and slug_for("btc", start, "15m") == f"btc-updown-15m-{start}"
    cfg = load_lock_config(EARLY1H)
    bot = LockBot(cfg, _J(), broker=PaperTaker(State(["btc"])))
    assert bot.dur == 3600 and bot.tag == "1h"
    assert bot.anchor(start) == start + 3300 and bot.end_of(f"btc-{start}") == start + 3600     # the closing TWAP is [end - 62, end - 3]


def test_hourly_early_zone_is_900_to_62_s_before_the_end():
    c = load_lock_config(EARLY1H).lock
    Tc = T + 3300                                                  # the anchor of a window that started at T: end - 300
    sig, ctx = decide_early(c, **_inputs(rel=-600.0, Tc=Tc, lead_bp=130.0))        # 900 s before the end: the first moment
    assert sig and sig["side"] == "U" and ctx["tau0"] == pytest.approx(838.0), ctx
    assert ctx["z"] == pytest.approx(130 / math.sqrt(838 + 19.5), rel=1e-3)
    sig, ctx = decide_early(c, **_inputs(rel=-601.0, Tc=Tc, lead_bp=130.0))
    assert sig is None and ctx["why"] == "time"
    sig, ctx = decide_early(c, **_inputs(rel=238.0, Tc=Tc, lead_bp=130.0))         # 62 s before the end: the closing TWAP starts
    assert sig and ctx["tau0"] == pytest.approx(0.0), ctx
    sig, ctx = decide_early(c, **_inputs(rel=239.0, Tc=Tc, lead_bp=130.0))
    assert sig is None and ctx["why"] == "time"
    sig, ctx = decide_early(c, **_inputs(rel=-600.0, Tc=Tc, lead_bp=100.0))        # 100 bp = z 3.4 with 838 s to go: not decided yet
    assert sig is None and ctx["why"] == "z"


def test_hourly_windows_are_added_920_s_before_the_end(tmp_path, monkeypatch):
    """The books of an hourly window are subscribed 20 s before the early zone starts (rel -600 = 2700 s into the hour), not for the whole hour:
    seven coins x two token books for 3600 s would be most of the unit's CPU."""
    import time as _t
    from pmbot.gamma import window_start
    cfg, _ = _hour_bot(tmp_path)
    start = window_start(int(_t.time()), 3600)

    def discover_at(at):
        _, bot = _hour_bot(tmp_path)
        seen = []
        with monkeypatch.context() as m:
            m.setattr("pmbot.bot.lock.fetch_event", lambda slug: (seen.append(slug), _fake_hour_event(slug))[1])
            m.setattr(_t, "time", lambda: float(at))

            async def go():
                t = asyncio.create_task(bot.discover_loop())
                await asyncio.sleep(0.5)
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass
            asyncio.run(go())
        return bot, seen

    bot, seen = discover_at(start + 2600)                                          # 1000 s before the end: too early
    assert not bot.st.windows
    assert sorted(seen) == sorted(f"{a}-updown-1h-{s}" for a in cfg.lock.assets for s in (start, start + 3600))   # events of this and the next hour
    bot, _ = discover_at(start + 2700)                                             # 900 s before the end: the books are there
    assert sorted(bot.st.windows) == sorted(f"{a}-{start}" for a in cfg.lock.assets)
    w = bot.st.windows[f"hype-{start}"]
    assert w.end == start + 3600 and w.token_up == f"up-hype-updown-1h-{start}" and w.condition_id == f"0xhype-updown-1h-{start}"
    assert f"btc-{start + 3600}" in bot.meta and f"btc-{start + 3600}" not in bot.st.windows      # the next hour is known, not subscribed


def test_hourly_bot_enters_once_on_a_running_hour(tmp_path):
    """The whole decision path on an hourly window: 600 s before the end the leader is bought at 0.99, 10 shares, once."""
    import time as _t
    cfg, bot = _hour_bot(tmp_path, assets=["btc"])
    j = bot.j = _J()
    st = State(["btc"])
    bot.st = st
    bot.broker = PaperTaker(st, exec_ms=0)
    now_s = int(_t.time())
    start = now_s - 3000                                # anchor (end - 300) is 300 s ahead: rel -300, inside -600 .. 238
    w = Window(asset="btc", start=start, slug="s", condition_id="c", token_up="tu", token_down="td", end=start + 3600)
    st.add_window(w)
    key = w.key
    K = 100.0
    for s in range(start - 70, start):
        st.prices["btc"].cl_by_sec[s] = K
    bot.strikes[key] = K
    v = K * math.exp(110e-4)                            # 110 bp ahead, sigma 1 bp / s, 538 s to the closing prints: z = 110 / 23.6 = 4.7
    px = st.prices["btc"]
    px.cl_by_sec[now_s - 1] = v
    px.cl_last = (v, (now_s - 1) * 1000, now_s * 1000 - 300)
    for k in range(40):
        px.bn_hist.append((now_s * 1000 - 4000 + k * 100, 75000.0))
    st.feed_alive["binance"] = now_s * 1000
    h = bot.hsig["btc"]
    h.last_sec, h.last_v = now_s - 1, v
    h.buckets = {(now_s - 1) // 60: [3600 * 1e-8, 3600]}
    from pmbot.bot.state import Book
    st.books["tu"] = Book()
    st.books["tu"].asks = {0.99: 300.0}
    st.books["td"] = Book()
    st.books["td"].asks = {0.02: 300.0}
    st.feed_alive["clob"]["btc"] = now_s * 1000

    async def go():
        await bot.decide_once(now_s * 1000)
        await asyncio.sleep(0.02)
        await bot.decide_once(now_s * 1000 + 50)
        await asyncio.sleep(0.02)
    asyncio.run(go())
    es = bot.entries.get(key)
    assert es and len(es) == 1 and es[0]["side"] == "U" and es[0]["price"] == 0.99 and es[0]["shares"] == 10, j.ev[-3:]
    assert any(k == "lock_entry" for k, _ in j.ev)


def _strike_check_pass(bot, monkeypatch, start, K, published):
    """One pass of strike_check_loop over running windows of the bot's coins whose strike is K and whose published priceToBeat is
    published[coin]; returns {key: coin}."""
    keys = {}
    for a in published:
        for s in range(start - 70, start):
            bot.st.prices[a].cl_by_sec[s] = K
        keys[a] = f"{a}-{start}"
        bot.meta[keys[a]] = {"slug": f"{a}-updown-1h-{start}"}
        assert bot.strike(keys[a], a, start) == pytest.approx(K)
    monkeypatch.setattr("pmbot.bot.lock.fetch_event",
                        lambda slug: {"eventMetadata": {"priceToBeat": published[slug.split("-")[0]]}})

    async def go():
        try:
            await asyncio.wait_for(bot.strike_check_loop(), 0.6)         # one pass, then it sleeps 10 s
        except asyncio.TimeoutError:
            pass
    asyncio.run(go())
    return keys


def test_strike_mismatch_with_the_published_price_to_beat_blocks_the_window(tmp_path, monkeypatch):
    """The paper hourly unit (lock.strike_block): a strike further than strike_tol_bp from the published priceToBeat stops the window for good.
    The old code set it to None and strike() recomputed the same value from the same prints on the next pass, so the window was traded anyway."""
    import time as _t
    cfg, bot = _hour_bot(tmp_path, assets=["btc", "eth"])
    assert cfg.lock.strike_block
    j = bot.j = _J()
    start = int(_t.time()) - 2800                        # a running hourly window
    K = 2500.0
    keys = _strike_check_pass(bot, monkeypatch, start, K, {"eth": K * (1 + 1e-4), "btc": K * (1 + 12e-4)})   # eth: 1 bp (fine), btc: 12 bp (> 5 bp)
    checks = {kw["key"]: kw["diff_bp"] for k, kw in j.ev if k == "strike_check"}
    assert checks == {keys["eth"]: pytest.approx(1.0, abs=0.01), keys["btc"]: pytest.approx(12.0, abs=0.01)}
    assert [kw["key"] for k, kw in j.ev if k == "strike_mismatch"] == [keys["btc"]]
    assert bot.strike(keys["eth"], "eth", start) == pytest.approx(K)       # within the tolerance: traded as before
    assert bot.strike(keys["btc"], "btc", start) is None and bot.strike(keys["btc"], "btc", start) is None      # blocked, and it stays blocked
    assert keys["btc"] in bot.strike_bad and keys["eth"] not in bot.strike_bad


def test_strike_mismatch_does_not_block_without_strike_block(tmp_path, monkeypatch):
    """Every other unit, the live ones included (the live 5m / 15m journals have `strike_check` since 1 Dec: 1076 checks, 0 mismatches at 0.3 bp):
    the mismatch is journalled and nothing else changes, strike() recomputes K from the prints and the window is traded as it always was."""
    import time as _t
    cfg, bot = _hour_bot(tmp_path, assets=["btc"], strike_block=False)
    assert not cfg.lock.strike_block
    j = bot.j = _J()
    start = int(_t.time()) - 2800
    K = 2500.0
    keys = _strike_check_pass(bot, monkeypatch, start, K, {"btc": K * (1 + 12e-4)})
    assert [kw["key"] for k, kw in j.ev if k == "strike_mismatch"] == [keys["btc"]]            # journalled ...
    assert bot.strike(keys["btc"], "btc", start) == pytest.approx(K)                           # ... and the window keeps its strike
    assert not bot.strike_bad


def _configs_with(flag):
    import glob
    import tomllib
    on = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "config", "*.toml"))):
        with open(path, "rb") as f:
            d = tomllib.load(f)
        if (d.get("lock") or {}).get(flag):
            on[os.path.basename(path)] = d
    return on


def test_strike_block_is_on_only_in_the_paper_1h_4h_1d_units():
    """strike_block changes what a unit trades: only the paper hourly / 4h / daily units carry it (a live unit gets it only on the
    owner's word: reports/108 section 1)."""
    on = _configs_with("strike_block")
    assert list(on) == ["lock_1d_early.toml", "lock_1d_early_live.toml", "lock_1h_early.toml", "lock_1h_early_live.toml", "lock_4h_early.toml",
                        "lock_4h_early_live.toml"]             # reports/139: the live measurement units carry their paper twin's rule
    assert all(d["lock"]["duration"] >= 3600 for d in on.values())


def test_strike_published_is_on_in_the_15m_units_with_their_twins_and_the_paper_1h_4h_1d_units():
    """reports/113: the paper hourly / 4h / daily units; owner 4 Dec ("для 15 минуток так же делай"): the live 15m units (early sniper,
    Ступени) together with every paper twin of their rule. Never a 5m unit (Gamma publishes the 5m priceToBeat after the end only)."""
    on = _configs_with("strike_published")
    assert list(on) == ["lock15_alt.toml", "lock15_early.toml", "lock15_early_alt.toml", "lock15_early_live.toml", "lock15_early_stop.toml",
                        "lock15_live.toml", "lock15_tier.toml", "lock_1d_early.toml", "lock_1d_early_live.toml", "lock_1h_early.toml",
                        "lock_1h_early_live.toml", "lock_1h_tier.toml", "lock_4h_early.toml", "lock_4h_early_live.toml"]
    live = sorted(n for n, d in on.items() if (d.get("execution") or {}).get("mode") == "live")
    assert live == ["lock15_early_live.toml", "lock15_live.toml", "lock_1d_early_live.toml", "lock_1h_early_live.toml", "lock_4h_early_live.toml"]
    assert all(d["lock"].get("duration", 300) >= 900 for d in on.values())
    for name in ("lock15_live.toml", "lock15_early_live.toml"):          # the loader really gives the live units the flag
        assert load_lock_config(os.path.join(ROOT, "config", name)).lock.strike_published


def test_15m_early_alt_is_the_live_rule_on_three_more_coins():
    """reports/109 (owner 3 Dec: "увеличиваем количество входов и монет"): the live early 15m rule on BNB / DOGE / HYPE, paper; every
    [lock] number equal to the paper twin of the live bot except the coins, so its paper result is the rule's result on new coins."""
    import re
    from dataclasses import replace
    from pmbot import notify, ops
    alt = load_lock_config(os.path.join(ROOT, "config", "lock15_early_alt.toml"))
    twin = load_lock_config(EARLY15)
    assert alt.execution.mode == "paper" and alt.lock.assets == ["bnb", "doge", "hype"]
    assert alt.lock == replace(twin.lock, assets=["bnb", "doge", "hype"])
    assert alt.journal_dir not in (twin.journal_dir, load_lock_config(EARLY15_LIVE).journal_dir)
    assert alt.risk.state_file not in ("", twin.risk.state_file)
    with pytest.raises(ValueError):                                   # live needs the owner's word and a loader change
        load_lock_config(os.path.join(ROOT, "config", "lock15_early_alt.toml"),
                         overrides={"execution": {"mode": "live"}, "risk": {"resume_next_day": False}})
    text = open(os.path.join(ROOT, "deploy", "pmbot-lock-15-early-alt.service")).read()
    assert "--config config/lock15_early_alt.toml" in text and "--live" not in text and "CPUWeight=20" in text
    assert "pmbot-lock-15-early-alt" in ops.BOT_UNITS and "pmbot-lock-15-early-alt" in notify.BOTS
    for f in ("autoupdate.sh", "install_units.sh"):
        assert " pmbot-lock-15-early-alt " in open(os.path.join(ROOT, "deploy", f)).read() + " ", f
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    assert "pmbot-lock-15-early-alt" in re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()


# ------------------------------------------------------------------------------------------------ 4h / 1d markets (reports/113)
EARLY4H = os.path.join(ROOT, "config", "lock_4h_early.toml")
EARLY1D = os.path.join(ROOT, "config", "lock_1d_early.toml")


def _utc(s):
    from datetime import datetime, timezone
    return int(datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp())


def _fake_event(slug, end):
    """A Gamma Up/Down event as parse_event reads it, ending at unix s `end`."""
    import json
    from datetime import datetime, timezone
    return {"slug": slug, "id": "ev-" + slug, "markets": [{
        "conditionId": "0x" + slug, "clobTokenIds": json.dumps(["up-" + slug, "dn-" + slug]), "outcomes": json.dumps(["Up", "Down"]),
        "outcomePrices": json.dumps(["0.5", "0.5"]), "endDate": datetime.fromtimestamp(end, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "closed": False, "volume": "1000", "orderPriceMinTickSize": 0.01}]}


def _bot(path, tmp_path, assets=None, **lock_over):
    over = {"risk": {"state_file": str(tmp_path / "s.json"), "kill_file": ""},
            "execution": {"cl_feed": "polybolt"}}         # Chainlink's own prints; the same units on Pyth: test_pyth_feed.py
    lock = dict(lock_over)
    if assets:
        lock["assets"] = assets
    if lock:
        over["lock"] = lock
    cfg = load_lock_config(path, overrides=over)
    return cfg, LockBot(cfg, _J(), broker=PaperTaker(State(cfg.lock.assets)))


def test_4h_and_1d_windows_start_at_new_york_hours():
    """Gamma, 3 Dec: btc-updown-4h-1796331600 runs 3 Dec 21:00 - 4 Dec 01:00 UTC, btc-updown-1d-1796317200 3 Dec 17:00 - 4 Dec 17:00 UTC.
    The 4h windows start at 00 / 04 / ... / 20 New York time and the daily ones at 12:00 New York time, so in UTC they move with daylight
    saving; the 5m / 15m / 1h windows stay multiples of their length."""
    from pmbot.bot.lock import next_updown_start, updown_start
    from pmbot.gamma import window_start
    assert _utc("2026-12-03 21:00") == 1796331600 and _utc("2026-12-03 17:00") == 1796317200
    for at in ("2026-12-03 21:00", "2026-12-03 22:30", "2026-12-04 00:59"):          # winter: EST = UTC - 5
        assert updown_start(_utc(at), 14400) == 1796331600, at
    assert updown_start(_utc("2026-12-03 20:59"), 14400) == _utc("2026-12-03 17:00")
    assert updown_start(_utc("2026-12-04 01:00"), 14400) == _utc("2026-12-04 01:00")
    for at in ("2026-12-03 17:00", "2026-12-04 05:00", "2026-12-04 16:59"):
        assert updown_start(_utc(at), 86400) == 1796317200, at
    assert updown_start(_utc("2026-12-03 16:59"), 86400) == _utc("2026-12-02 17:00")
    assert updown_start(_utc("2026-07-01 18:00"), 86400) == _utc("2026-07-01 16:00")  # summer: EDT = UTC - 4
    assert updown_start(_utc("2026-07-01 15:59"), 86400) == _utc("2026-06-30 16:00")
    assert updown_start(_utc("2026-07-01 05:00"), 14400) == _utc("2026-07-01 04:00")
    assert updown_start(_utc("2026-07-01 03:59"), 14400) == _utc("2026-07-01 00:00")
    for dur in (300, 900, 3600):
        assert updown_start(T + 4321, dur) == window_start(T + 4321, dur)
        assert next_updown_start(window_start(T, dur), dur) == window_start(T, dur) + dur
    assert next_updown_start(1796331600, 14400) == _utc("2026-12-04 01:00")
    assert next_updown_start(1796317200, 86400) == _utc("2026-12-04 17:00")
    # daylight saving ends on 1 Nov 2026: the daily window of 31 Oct runs 25 h (16:00 UTC -> 17:00 UTC). One window length after its start
    # folds back onto it, half a window more finds the next one
    ws0 = updown_start(_utc("2026-11-01 16:30"), 86400)
    assert ws0 == _utc("2026-10-31 16:00") and updown_start(ws0 + 86400, 86400) == ws0
    assert next_updown_start(ws0, 86400) == _utc("2026-11-01 17:00")
    assert next_updown_start(_utc("2026-11-01 04:00"), 14400) == _utc("2026-11-01 09:00")    # a 5 h "4h" window that night
    # ... and starts on 8 Mar 2026: a 23 h day and a 3 h "4h" window
    assert next_updown_start(updown_start(_utc("2026-03-08 15:00"), 86400), 86400) == _utc("2026-03-08 16:00")
    assert next_updown_start(_utc("2026-03-08 05:00"), 14400) == _utc("2026-03-08 08:00")


def test_4h_and_1d_configs_are_the_hourly_rule_in_the_last_two_hours():
    """reports/113 (owner 3 Dec: "сосредотачиваемся ... на рабочих стратегиях и развиваем их"): the hourly paper unit's rule on the 4h and
    daily Up/Down markets. Equal to it in every [lock] number but the window length and the zone start (7200 s before the end instead of
    900): the replay's entries sat there, and the daily "above" rule lost 3 of 69 strike-days 2-3 h before the end (reports/109)."""
    import re
    from dataclasses import replace
    from pmbot import notify, ops
    h = load_lock_config(EARLY1H)
    for path, dur, unit in ((EARLY4H, 14400, "pmbot-lock-4h-early"), (EARLY1D, 86400, "pmbot-lock-1d-early")):
        cfg = load_lock_config(path)
        c = cfg.lock
        assert cfg.execution.mode == "paper" and c.zone == "early" and c.duration == dur
        assert c == replace(h.lock, duration=dur, rel_lo=-6900.0)
        assert (c.rel_lo, c.rel_hi) == (-6900.0, 238.0)                         # 7200 .. 62 s before the end (anchor = end - 300)
        assert c.strike_block and c.strike_published
        assert cfg.risk == replace(h.risk, state_file=cfg.risk.state_file)
        assert cfg.execution == h.execution
        assert cfg.journal_dir not in ("", h.journal_dir) and cfg.risk.state_file not in ("", h.risk.state_file)
        bot = LockBot(cfg, _J(), broker=PaperTaker(State(c.assets)))
        assert bot.tag == {14400: "4h", 86400: "1d"}[dur]
        assert bot.anchor(1796331600) == 1796331600 + dur - 300 and bot.end_of(f"btc-{1796331600}") == 1796331600 + dur
        # wiring: the unit file, the update's restart list, the installer (started once on its first deploy), Telegram
        text = open(os.path.join(ROOT, "deploy", f"{unit}.service")).read()
        assert f"--config config/{os.path.basename(path)}" in text and "--live" not in text and "CPUWeight=20" in text
        assert unit in ops.BOT_UNITS and unit in notify.BOTS
        for f in ("autoupdate.sh", "install_units.sh"):
            assert f" {unit} " in open(os.path.join(ROOT, "deploy", f)).read(), f
        inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
        assert unit in re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()
        for lst in ("RETIRED", "PAUSED", "STOP_LIVE"):
            m = re.search(rf'(?m)^{lst}="([^"]*)"', inst)
            assert m is None or unit not in m.group(1).split(), lst


def test_4h_and_1d_windows_are_paper_only_and_the_zone_bound_follows_the_window():
    live = load_lock_config(EARLY15_LIVE)
    for dur in (14400, 86400):
        with pytest.raises(ValueError, match="measurement"):
            load_lock_config(EARLY15_LIVE, overrides={"lock": {"duration": dur}})
    with pytest.raises(ValueError, match="measurement"):                        # the paper config (10 shares, 7 windows) with live switched on
        load_lock_config(EARLY4H, overrides={"execution": {"mode": "live"}, "risk": {"resume_next_day": False},
                                             "lock": {"assets": ["btc", "eth"]}})
    assert live.lock.duration == 900
    # the early zone may start at the window start (rel_lo = 300 - duration), not before; 5m / 15m keep -600
    assert load_lock_config(EARLY4H, overrides={"lock": {"rel_lo": -14100.0}}).lock.rel_lo == -14100.0
    with pytest.raises(ValueError, match="rel_lo"):
        load_lock_config(EARLY4H, overrides={"lock": {"rel_lo": -14101.0}})
    assert load_lock_config(EARLY1D, overrides={"lock": {"rel_lo": -85800.0}}).lock.rel_lo == -85800.0
    with pytest.raises(ValueError, match="rel_lo"):
        load_lock_config(EARLY15, overrides={"lock": {"rel_lo": -601.0}})
    with pytest.raises(ValueError, match="86400"):                              # a daily window is for the early or the "above" zone only
        load_lock_config(overrides={"lock": {"duration": 86400}})


def test_4h_discovery_takes_the_strike_at_the_start_and_skips_a_daylight_saving_window(tmp_path, monkeypatch):
    """A 4h / 1d window is decided in its last 2 h, but the State keeps ~1 h of Chainlink prints: the strike is taken as soon as the prints
    of [T-62, T-3] are in. A window whose end is not start + duration (a daylight-saving day) is never traded."""
    import time as _t
    from pmbot.bot.lock import updown_start
    start = updown_start(int(_t.time()), 14400)
    _, bot = _bot(EARLY4H, tmp_path, assets=["btc", "eth"])
    j = bot.j = _J()
    for a in ("btc", "eth"):
        for s in range(start - 70, start + 15):
            bot.st.prices[a].cl_by_sec[s] = 100.0 if a == "btc" else 3000.0
    seen = []

    def ev(slug):
        seen.append(slug)
        s = int(slug.rsplit("-", 1)[1])
        return _fake_event(slug, s + 14400 + (3600 if slug.startswith("eth") else 0))     # eth: a 5 h window

    with monkeypatch.context() as m:
        m.setattr("pmbot.bot.lock.fetch_event", ev)
        m.setattr(_t, "time", lambda: float(start + 20))

        async def go():
            t = asyncio.create_task(bot.discover_loop())
            await asyncio.sleep(0.5)
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass
        asyncio.run(go())
    assert f"btc-updown-4h-{start}" in seen and f"btc-updown-4h-{start + 14400}" in seen
    assert f"btc-{start}" in bot.meta and f"eth-{start}" not in bot.meta and f"eth-{start}" in bot.skip_keys
    assert [kw["key"] for k, kw in j.ev if k == "window_skip"] == [f"eth-{start}", f"eth-{start + 14400}"]
    assert bot.strikes[f"btc-{start}"] == pytest.approx(100.0)                # taken 20 s into the window, 3 h 40 min before the decisions
    assert f"btc-{start + 14400}" not in bot.strikes                            # the next window has not started
    assert not bot.st.windows                                                   # books only in the last 2 h


def test_a_restarted_4h_bot_takes_the_published_strike(tmp_path, monkeypatch):
    """A window whose [T-62, T-3] prints this process did not see (an update restart): with lock.strike_published the exchange's
    priceToBeat (Gamma shows it during the window) becomes the strike, journalled with src "published". Only such windows are asked,
    at most every 30 s, and nothing once they have a strike."""
    import time as _t
    _, bot = _bot(EARLY4H, tmp_path, assets=["btc", "eth", "sol"])
    j = bot.j = _J()
    now = int(_t.time())
    start = now - 9000                                   # a running 4h window, 2.5 h in
    calls = []
    pub = {"btc": "91234.5", "sol": None}                # sol: not published yet

    def ev(slug):
        calls.append(slug)
        return {"eventMetadata": {"priceToBeat": pub[slug.split("-")[0]]}}

    monkeypatch.setattr("pmbot.bot.lock.fetch_event", ev)
    for a, px in (("btc", 91000.0), ("eth", 3000.0), ("sol", 251.0)):
        bot.meta[f"{a}-{start}"] = {"slug": f"{a}-updown-4h-{start}"}
        bot.st.prices[a].on_chainlink(px, (now - 1) * 1000, now * 1000)   # prints from after the restart only ...
    for s in range(start - 70, start):                   # ... but eth's process saw its strike prints
        bot.st.prices["eth"].cl_by_sec[s] = 3000.0
    asyncio.run(bot.fetch_published(now))
    assert sorted(calls) == [f"btc-updown-4h-{start}", f"sol-updown-4h-{start}"]
    assert bot.published == {f"btc-{start}": 91234.5}
    assert bot.strike(f"btc-{start}", "btc", start) == 91234.5
    assert {"key": f"btc-{start}", "K": 91234.5, "src": "published"} in [kw for k, kw in j.ev if k == "strike"]
    assert bot.meta[f"btc-{start}"].get("_checked")      # nothing to compare a published strike with
    assert bot.strike(f"eth-{start}", "eth", start) == pytest.approx(3000.0)
    assert bot.strike(f"sol-{start}", "sol", start) is None
    calls.clear()
    asyncio.run(bot.fetch_published(now + 5))            # btc has its strike; sol waits 30 s
    assert calls == []
    pub["sol"] = 250.0
    asyncio.run(bot.fetch_published(now + 31))
    assert calls == [f"sol-updown-4h-{start}"] and bot.strike(f"sol-{start}", "sol", start) == 250.0
    calls.clear()
    asyncio.run(bot.fetch_published(start - 10))         # nothing is asked before a window starts
    assert calls == []


def test_without_strike_published_a_restarted_window_stays_without_a_strike(tmp_path, monkeypatch):
    """A unit without the flag (the 5m units): nothing is fetched for a missed strike and the window is skipped, as before reports/113."""
    import time as _t
    _, bot = _bot(EARLY4H, tmp_path, assets=["btc"], strike_published=False)
    now = int(_t.time())
    start = now - 9000
    calls = []
    monkeypatch.setattr("pmbot.bot.lock.fetch_event", lambda slug: (calls.append(slug), {"eventMetadata": {"priceToBeat": "1"}})[1])
    bot.meta[f"btc-{start}"] = {"slug": f"btc-updown-4h-{start}"}
    bot.st.prices["btc"].cl_by_sec[now - 1] = 1.0

    async def go():
        try:
            await asyncio.wait_for(bot.strike_check_loop(), 0.3)
        except asyncio.TimeoutError:
            pass
    asyncio.run(go())
    assert calls == [] and bot.strike(f"btc-{start}", "btc", start) is None


@pytest.mark.parametrize("name", ["lock15_tier.toml", "lock15_early.toml"])
def test_15m_units_take_the_published_strike_only_before_the_closing_minute(name, tmp_path, monkeypatch):
    """Owner 4 Dec ("для 15 минуток так же делай"; the paper twins carry the live [lock]): after a restart in the middle of a 15m window
    the exchange's priceToBeat is the strike (fetched by strike_check_loop). A process that started in the closing minute (end - 62 on)
    has missed closing prints too, which the last-minute model would count as random: that window is not asked and stays skipped. A
    value far from the last Chainlink print (another coin, a unit change) is never used."""
    import time as _t
    _, bot = _bot(os.path.join(ROOT, "config", name), tmp_path, assets=["btc", "eth", "sol"])
    j = bot.j = _J()
    assert bot.dur == 900 and bot.cfg.lock.strike_published
    now = int(_t.time())
    starts = {"btc": now - 300, "eth": now - 300, "sol": now - 845}     # sol: restarted 7 s into the closing TWAP
    pub = {"btc": "91234.5", "eth": "30000", "sol": "250.5"}             # eth: 10x the price = a gross error
    calls = []

    def ev(slug):
        calls.append(slug)
        return {"eventMetadata": {"priceToBeat": pub[slug.split("-")[0]]}}

    monkeypatch.setattr("pmbot.bot.lock.fetch_event", ev)
    for a, px in (("btc", 91000.0), ("eth", 3000.0), ("sol", 251.0)):
        bot.meta[f"{a}-{starts[a]}"] = {"slug": f"{a}-updown-15m-{starts[a]}"}
        bot.st.prices[a].on_chainlink(px, (now - 1) * 1000, now * 1000)

    async def go():
        try:
            await asyncio.wait_for(bot.strike_check_loop(), 0.3)
        except asyncio.TimeoutError:
            pass
    asyncio.run(go())
    assert sorted(calls) == [f"btc-updown-15m-{starts['btc']}", f"eth-updown-15m-{starts['eth']}"]
    assert bot.strike(f"btc-{starts['btc']}", "btc", starts["btc"]) == 91234.5
    assert bot.strike(f"eth-{starts['eth']}", "eth", starts["eth"]) is None
    assert {"key": f"eth-{starts['eth']}", "K": 30000.0, "last": 3000.0} in [kw for k, kw in j.ev if k == "strike_published_bad"]
    assert bot.strike(f"sol-{starts['sol']}", "sol", starts["sol"]) is None
    calls.clear()
    asyncio.run(bot.fetch_published(now + 40))                         # eth is asked again 30 s after the loop's own clock, which may be a
    assert calls == [f"eth-updown-15m-{starts['eth']}"]                # second past the whole-second `now` (now + 31 failed on a busy machine); sol never


def test_a_long_window_stop_does_not_wait_for_a_settlement_hours_away(tmp_path):
    """A 4h / 1d entry is open for up to 2 h: a stop (an update restart) does not wait 15 min for its settlement; the state file keeps
    it and the next start settles it. An entry that ends within the wait is still waited for, and the 5m / 15m units always wait."""
    now = 1796331600 + 9000
    _, bot = _bot(EARLY4H, tmp_path, assets=["btc"])
    entry = [{"side": "U", "shares": 10, "cost": 9.9, "fee": 0.01, "price": 0.99}]
    assert bot._settle_wait(now) == 900                                         # nothing open
    bot.entries = {f"btc-{1796331600}": entry}                                  # ends 5400 s after `now`
    assert bot._settle_wait(now) == 0
    assert bot._settle_wait(1796331600 + 14400 - 600) == 900                    # ends in 10 min: wait for it
    _, b15 = _bot(EARLY15, tmp_path, assets=["btc"])
    b15.entries = {f"btc-{now + 1200}": entry}
    assert b15._settle_wait(now) == 900


@pytest.mark.parametrize("tag,dur", [("1h", 3600), ("4h", 14400), ("1d", 86400)])
def test_live_1h_4h_1d_units_are_the_paper_rule_at_ten_shares(tag, dur):
    """reports/139 (owner 14 Dec: "запускай все их тогда на реальные деньги и будем смотреть и пробовать"): the paper unit's frozen rule on
    the four coins real money may trade, two windows, the first loss ends the day, the shared day fuse. 5 shares until reports/154
    (19 Dec, REAL MONEY, owner: "сделай 2 пункта по красоте и запусти"): 10 = the paper twins' size (paper 358 windows, live 30,
    none lost). The loader refuses anything bigger on these window lengths (LIVE_LONG_SHARES)."""
    import re
    from dataclasses import replace
    from pmbot import notify, ops
    path = os.path.join(ROOT, "config", f"lock_{tag}_early_live.toml")
    live, paper = load_lock_config(path), load_lock_config(os.path.join(ROOT, "config", f"lock_{tag}_early.toml"))
    assert live.execution.mode == "live" and paper.execution.mode == "paper" and live.lock.duration == dur
    assert live.lock.assets == ["btc", "eth", "sol", "xrp"] and live.lock.shares == 10 and live.lock.max_entries_per_window == 1
    assert live.lock.shares == paper.lock.shares == live.risk.max_request_shares
    assert replace(live.lock, assets=paper.lock.assets, shares=paper.lock.shares) == paper.lock       # nothing else of the rule moved
    r = live.risk
    assert (r.max_usd_per_entry, r.max_open_usd, r.max_open_entries, r.daily_loss_limit) == (10.0, 20.0, 2, 3.0)
    assert r.max_usd_per_entry >= fak_budget(live.lock.shares, live.lock.a_max)                      # a whole 10-share FAK fits
    assert r.daily_loss_limit < 10 * live.lock.ask_lo and r.resume_next_day is True and r.hold_streak == 2
    assert r.peer_loss_limit == 32.0 and len(r.peer_state_files) == 5 and r.state_file not in r.peer_state_files
    assert r.state_file not in ("", paper.risk.state_file) and live.journal_dir not in ("", paper.journal_dir)
    for over in ({"lock": {"shares": 11}, "risk": {"max_usd_per_entry": 11.0}}, {"risk": {"max_open_entries": 3, "max_open_usd": 30.0}},
                 {"lock": {"max_entries_per_window": 2, "fair_gap_s": 5.0}}, {"risk": {"daily_loss_limit": 11.0}},
                 {"risk": {"max_usd_per_entry": 11.0}}):
        with pytest.raises(ValueError, match="measurement"):
            load_lock_config(path, overrides=over)
    unit = f"pmbot-lock-{tag}-early-live"
    text = open(os.path.join(ROOT, "deploy", unit + ".service")).read()
    assert f"--config config/lock_{tag}_early_live.toml --live" in text and "CPUWeight=500" in text
    assert unit in ops.BOT_UNITS and unit in notify.BOTS and notify.TWINS[f"pmbot-lock-{tag}-early"] == unit
    assert ops.unit_is_live(unit) and notify.limits(unit) == "запрос до 10 акций · до 2 окон одновременно · личный стоп −$3 в день"
    for f in ("install_units.sh", "autoupdate.sh"):
        assert f" {unit} " in open(os.path.join(ROOT, "deploy", f)).read(), f
    inst = open(os.path.join(ROOT, "deploy", "install_units.sh")).read()
    assert unit in re.search(r'(?m)^START_ONCE="([^"]*)"', inst).group(1).split()


class _FakeLive:
    """A live broker that fills every FAK whole at its limit and remembers what it was asked."""
    mode = "live"
    last_reject = None

    def __init__(self):
        self.orders = []

    async def buy(self, token, key, side, limit, shares):
        self.orders.append((token, key, side, limit, shares))
        return limit, shares, 0.0


def test_live_hourly_bot_buys_ten_shares_holds_two_windows_and_keeps_the_position_over_a_restart(tmp_path):
    """reports/139, 154: the decision path of the LIVE hourly unit with its real config: 10 shares at 0.99 once a window, the third coin of a
    slot is refused (two open windows), a stop does not wait for a window that ends later, and the next start still holds the position."""
    import time as _t
    from pmbot.bot.state import Book
    path = os.path.join(ROOT, "config", "lock_1h_early_live.toml")
    over = {"risk": {"state_file": str(tmp_path / "live1h.json"), "kill_file": ""}}
    cfg = load_lock_config(path, overrides=over)
    coins = ["btc", "eth", "sol"]
    st = State(cfg.lock.assets)
    broker, j = _FakeLive(), _J()
    bot = LockBot(cfg, j, broker=broker)
    bot.st = st
    now_s = int(_t.time())
    start = now_s - 3000                                # anchor (end - 300) is 300 s ahead: rel -300, inside -600 .. 238
    K = 100.0
    v = K * math.exp(110e-4)
    for a in coins:
        w = Window(asset=a, start=start, slug="s" + a, condition_id="c" + a, token_up="tu" + a, token_down="td" + a, end=start + 3600)
        st.add_window(w)
        for s in range(start - 70, start):
            st.prices[a].cl_by_sec[s] = K
        bot.strikes[w.key] = K
        px = st.prices[a]
        px.cl_by_sec[now_s - 1] = v
        px.cl_last = (v, (now_s - 1) * 1000, now_s * 1000 - 300)
        for k in range(40):
            px.bn_hist.append((now_s * 1000 - 4000 + k * 100, 75000.0))
        h = bot.hsig[a]
        h.last_sec, h.last_v = now_s - 1, v
        h.buckets = {(now_s - 1) // 60: [3600 * 1e-8, 3600]}
        st.books["tu" + a] = Book()
        st.books["tu" + a].asks = {0.99: 300.0}
        st.books["td" + a] = Book()
        st.books["td" + a].asks = {0.02: 300.0}
        st.feed_alive["clob"][a] = now_s * 1000
    st.feed_alive["binance"] = now_s * 1000

    async def go():
        for k in range(4):
            await bot.decide_once(now_s * 1000 + 50 * k)
            await asyncio.sleep(0.02)
    asyncio.run(go())
    assert len(broker.orders) == 2 and all(o[3] == 0.99 and o[4] == 10 and o[2] == "U" for o in broker.orders), (broker.orders, j.ev[-4:])
    assert bot.open_windows() == 2 and abs(bot.open_cost() - 2 * 9.9) < 1e-6
    assert all(len(es) == 1 and es[0]["shares"] == 10 for es in bot.entries.values())
    assert bot._settle_wait(now_s) == 900                # the windows end in 10 min: a stop waits for them to settle
    assert bot._settle_wait(now_s - 600) == 0            # ... and does not wait for windows that end later than 14 min: the state file keeps them
    again = LockBot(cfg, _J(), broker=_FakeLive())       # the next start (an autoupdate restart) knows the two positions
    assert sorted(again.entries) == sorted(bot.entries) and again.open_windows() == 2 and abs(again.open_cost() - 19.8) < 1e-6
    assert again.open_windows() == cfg.risk.max_open_entries == 2
