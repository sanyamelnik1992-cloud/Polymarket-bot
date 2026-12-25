"""reports/167: the second opinion of the closing-minute rule (lock.bn_agree, lockmodel.second_opinion). No network, no keys."""
import asyncio
import glob
import math
import os
import time

import pytest

import pmbot.bot.lock as lockmod
from pmbot.bot.lock import LockBot, load_lock_config
from pmbot.bot.state import Window
from pmbot.lockmodel import TW_HI, TW_LO, Tables, prob_up, second_opinion

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TWIN = os.path.join(ROOT, "config", "lock15_tier.toml")
TAB = Tables(os.path.join(ROOT, "config", "lock_tables.npz"))


class J:
    def __init__(self):
        self.ev = []

    def log(self, event, **kw):
        self.ev.append((event, kw))

    def of(self, name):
        return [kw for e, kw in self.ev if e == name]


class Broker:
    mode = "paper"

    def __init__(self):
        self.calls = []

    async def buy(self, token, key, side, limit, shares):
        self.calls.append((key, side, limit, shares))
        return limit, shares, 0.0


def test_second_opinion_is_the_closing_model_on_binances_own_numbers():
    T, sig = 1_000_000 // 300 * 300, 0.5e-4
    flat = {s: 100.04 for s in range(T + 200, T + 300)}
    # second 250: the closing seconds 238..250 are known (the last mid of the second before each), 47 are still to come
    p = second_opinion(TAB, "btc", T, 100.0, T + 250.4, flat, 100.04, sig)
    assert p == pytest.approx(prob_up(TAB, "btc", 13 * 100.04, 47, 100.04, 100.0, sig)) and 0.9 < p < 1
    assert second_opinion(TAB, "btc", T, 100.08, T + 250.4, flat, 100.04, sig) < 0.1       # its own strike above the price: Down
    # a price that turned in the last seconds counts from the mid now, not from the average so far
    assert second_opinion(TAB, "btc", T, 100.0, T + 250.4, flat, 99.95, sig) < p - 0.3
    # a second without a tick takes the one before it; the running second takes the mid now
    holes = {s: v for s, v in flat.items() if s not in (T + 244, T + 249)}
    assert second_opinion(TAB, "btc", T, 100.0, T + 250.4, holes, 100.04, sig) == pytest.approx(p)
    # nothing is guessed: no strike, no sigma, no price, no closing seconds = no opinion
    for args in ((None, flat, 100.04, sig), (100.0, flat, None, sig), (100.0, flat, 100.04, None), (100.0, {}, 100.04, sig)):
        K, mids, mid, s = args
        assert second_opinion(TAB, "btc", T, K, T + 250.4, mids, mid, s) is None
    assert TW_HI - TW_LO == 59


def test_the_loader_takes_it_only_where_it_was_measured():
    assert load_lock_config(TWIN, overrides={"lock": {"bn_agree": 0.9}}).lock.bn_agree == 0.9
    for bad in (0.5, 1.0, -0.1, 1.2):
        with pytest.raises(ValueError):
            load_lock_config(TWIN, overrides={"lock": {"bn_agree": bad}})
    for name in ("lock15_early.toml", "lock_fair.toml", "lock_maker.toml"):      # another zone, a resting bid
        with pytest.raises(ValueError):
            load_lock_config(os.path.join(ROOT, "config", name), overrides={"lock": {"bn_agree": 0.9}})
    on = {"lock15_live.toml", "lock15_tier.toml", "lock15_alt.toml", "lock_1h_tier.toml"}     # reports/167, on the owner's word
    for path in glob.glob(os.path.join(ROOT, "config", "lock*.toml")):
        assert load_lock_config(path).lock.bn_agree == (0.9 if os.path.basename(path) in on else 0.0), path


def make(tmp_path, monkeypatch, agree=0.9, lead_bp=3.0, opening=True, side="U", name="s", now=None, model_p=0.96):
    """The 15m twin in the closing minute (window second 250 of the last five minutes) with one BTC signal; Binance `lead_bp` above its own
    opening average all through the closing minute. Returns (bot, window, now ms)."""
    cfg = load_lock_config(TWIN, overrides={"lock": {"bn_agree": agree}, "execution": {"cl_feed": "polybolt"},
                                            "risk": {"state_file": str(tmp_path / f"{name}.json"), "kill_file": ""}})
    bot = LockBot(cfg, J(), broker=Broker(), tables=TAB)
    now = now or int(time.time() * 1000)
    start = now // 1000 - 850
    w = Window(asset="btc", start=start, slug="btc", condition_id="c", token_up="u", token_down="d", end=start + 900)
    bot.st.add_window(w)
    px, base = bot.st.prices["btc"], 90_000.0
    wob = lambda s: 1 + 0.4e-4 * math.sin(s * 1.7)                      # noqa: E731  a calm market: ~0.4 bp a second
    if opening:
        px.bn_sec_mid.update({s: base * wob(s) for s in range(start - 70, start + 5)})
    level = base * (1 + lead_bp * 1e-4)
    px.bn_sec_mid.update({s: level * wob(s) for s in range(now // 1000 - 400, now // 1000)})
    for s in range(now // 1000 - 1000, now // 1000):                     # 15 min of history: the sigma is trusted
        bot.bn_sig["btc"].on_print(s, level * wob(s))
    px.on_binance(level, now - 20)
    bot.st.feed_alive["binance"] = now

    def fake_decide(c, tables, asset, *a, **kw):
        return {"side": side, "limit": 0.93, "ask": 0.92, "p": model_p}, {"rel": 250.0, "side": side, "p": model_p, "ask": 0.92}
    monkeypatch.setattr(lockmod, "decide", fake_decide)
    return bot, w, now


async def one_pass(bot, now):
    await bot.decide_once(now)
    await asyncio.sleep(0.02)


def test_a_signal_is_bought_only_when_binance_alone_agrees(tmp_path, monkeypatch):
    # Binance 3 bp above its own opening average: both sources say Up
    bot, w, now = make(tmp_path, monkeypatch, name="a")
    asyncio.run(one_pass(bot, now))
    e = bot.j.of("lock_entry")
    assert len(bot.broker.calls) == 1 and len(e) == 1 and e[0]["p_bn"] >= 0.9
    # Binance at its opening average: the first source is alone, no order, and the journal says what was refused
    bot, w, now = make(tmp_path, monkeypatch, lead_bp=0.05, name="b")
    asyncio.run(one_pass(bot, now))
    s = bot.j.of("lock_state")
    assert not bot.broker.calls and not bot.busy and not bot.pending and s[-1]["why"] == "bn_agree"
    assert 0.0 < s[-1]["p_bn"] < 0.9 and s[-1]["ask"] == 0.92 and s[-1]["side"] == "U" and s[-1]["p"] == 0.96
    # the other side of the same market
    bot, w, now = make(tmp_path, monkeypatch, lead_bp=3.0, side="D", name="c")
    asyncio.run(one_pass(bot, now))
    assert not bot.broker.calls and bot.j.of("lock_state")[-1]["p_bn"] < 0.1
    bot, w, now = make(tmp_path, monkeypatch, lead_bp=-3.0, side="D", name="d")
    asyncio.run(one_pass(bot, now))
    assert len(bot.broker.calls) == 1 and bot.j.of("lock_entry")[0]["p_bn"] >= 0.9


def test_no_binance_strike_is_no_entry_and_off_changes_nothing(tmp_path, monkeypatch):
    bot, w, now = make(tmp_path, monkeypatch, opening=False, name="a")            # started inside the window: the opening minute is unknown
    asyncio.run(one_pass(bot, now))
    assert not bot.broker.calls and bot.j.of("lock_state")[-1]["why"] == "bn_agree_na" and bot.j.of("lock_state")[-1]["p_bn"] is None
    for i, kw in enumerate(({"opening": False}, {"lead_bp": 0.05}, {"lead_bp": 3.0, "side": "D"})):      # off (every config today):
        bot, w, now = make(tmp_path, monkeypatch, agree=0.0, name=f"off{i}", **kw)                       # bought as before, p_bn only written
        asyncio.run(one_pass(bot, now))
        assert len(bot.broker.calls) == 1 and "p_bn" in bot.j.of("lock_entry")[0]


def test_the_check_is_repeated_right_before_a_live_order_is_posted(tmp_path, monkeypatch):
    bot, w, now = make(tmp_path, monkeypatch, name="a")
    monkeypatch.setattr(lockmod, "now_ms", lambda: now)
    sig, ctx = {"side": "U", "limit": 0.93, "ask": 0.92, "p": 0.96}, {}
    monkeypatch.setattr(bot, "strike", lambda *a: 90_000.0)
    assert bot._recheck_buy(w, sig, 0.93, ctx) is None and ctx["verified_p"] == 0.96
    bot.st.prices["btc"].on_binance(89_950.0, now - 5)                            # Binance fell 8 bp while the order was being signed
    assert bot._recheck_buy(w, sig, 0.93, {}) == "signal:bn_agree"


def test_a_restart_inside_the_window_keeps_binances_opening_average(tmp_path, monkeypatch):
    bot, w, now = make(tmp_path, monkeypatch, name="s")
    K = bot.bn_strike(w.key, "btc", w.start)
    bot.bn_strikes["btc-1000"] = 1.0                                              # a window long over is not carried on
    bot._save_state()
    again = LockBot(bot.cfg, J(), broker=Broker(), tables=TAB)
    assert again.bn_strikes == {w.key: K} and again.bn_sig["btc"].sigma() == pytest.approx(bot.bn_sig["btc"].sigma())
    assert again.bn_strike(w.key, "btc", w.start) == K                            # without a second of Binance history of its own


def test_binance_sigma_is_fed_once_per_completed_second_and_starts_over_after_an_outage(tmp_path, monkeypatch):
    bot, w, now = make(tmp_path, monkeypatch, name="s")
    o, n, sec = bot.bn_sig["btc"], bot.bn_sig["btc"].n, now // 1000 - 1
    bot._update_sigma()
    assert (o.n, o.last_sec) == (n, sec)                                          # nothing new
    mids = bot.st.prices["btc"].bn_sec_mid
    mids.update({sec + 1: 90_030.0, sec + 3: 90_030.0})                           # a second without a tick is a zero return
    bot._update_sigma()
    bot._update_sigma()
    assert bot.bn_sig["btc"] is o and (o.n, o.last_sec) == (n + 3, sec + 3)
    mids[sec + 3 + 301] = 91_000.0                                                # five minutes without Binance: the move of the hole is no return
    bot._update_sigma()
    o = bot.bn_sig["btc"]
    assert o.n == 0 and o.last_sec == sec + 304 and bot._second_opinion(w, w.start + 600, now, bot.st.prices["btc"], 90_030.0, "U") is None
    early = load_lock_config(os.path.join(ROOT, "config", "lock15_early.toml"), overrides={"risk": {"state_file": str(tmp_path / "e.json")}})
    assert LockBot(early, J(), broker=Broker()).bn_sig == {}                      # other rules do not pay for it


def test_a_silent_coin_has_a_strike_an_outage_has_none(tmp_path, monkeypatch):
    """XRP often has no tick for some seconds: its price stood still, as the ticks of the other coins on the same connection prove."""
    bot, w, now = make(tmp_path, monkeypatch, name="s")
    T, xrp, btc = now // 1000 - 5000, bot.st.prices["xrp"].bn_sec_mid, bot.st.prices["btc"].bn_sec_mid
    xrp.update({T - 80: 2.0, T - 50: 2.1})                                        # two ticks in the opening minute, one before it
    assert bot.bn_strike("xrp-1", "xrp", T) is None                               # nobody ticked: the connection was down
    btc.update({s: 90_000.0 for s in range(T - 62, T - 13)})                      # 49 seconds of the connection
    assert bot.bn_strike("xrp-1", "xrp", T) is None
    btc[T - 13] = 90_000.0
    assert bot.bn_strike("xrp-1", "xrp", T) == pytest.approx((12 * 2.0 + 48 * 2.1) / 60)


def test_the_hourly_report_lists_what_the_second_opinion_did(capsys):
    from scripts.report_journal import missed_report, second_opinion_report
    ev = [{"type": "start", "config": {"lock": {"theta": 0.9}}},
          {"type": "lock_entry", "key": "btc-1", "p_bn": 0.95}, {"type": "settle", "key": "btc-1", "pnl": 0.4},
          {"type": "lock_entry", "key": "eth-1", "p_bn": 0.8}, {"type": "settle", "key": "eth-1", "pnl": -4.6},
          {"type": "lock_entry", "key": "sol-1", "p_bn": None},
          {"type": "lock_state", "key": "xrp-1", "why": "bn_agree", "side": "D", "p": 0.94, "ask": 0.9, "p_bn": 0.71, "rel": 251.0},
          {"type": "lock_state", "key": "xrp-1", "why": "binance_against", "side": "D", "p": 0.94}]
    missed_report(ev)
    second_opinion_report(ev)
    out = capsys.readouterr().out
    assert "1  вторая цена (Binance) не подтвердила" in out and "bn_agree: xrp-1 D p 0.94 ask 0.9 p_bn 0.71" in out
    rows = {ln.split()[0] + ln.split()[1]: ln for ln in out.splitlines() if "/" in ln and "входов" not in ln}
    assert rows[">=0.90"].split()[2:] == ["1", "/", "1", "/", "0", "/", "+0.40"]
    assert rows["<0.90"].split()[2:] == ["1", "/", "1", "/", "1", "/", "-4.60"]


def test_the_hourly_report_says_why_an_order_was_dropped_before_sending(capsys):
    """24 - 25 Dec: the live steps had three signals in 21 h, two were dropped by the second look and the report did not say why."""
    from scripts.report_journal import lock_orders

    lock_orders([dict(type="order_suppressed", key="btc-1", reason="signal:limit", verified_p=.96, verified_ask=.95, verified_limit=.93)])
    out = capsys.readouterr().out
    assert "sent 0  filled 0" in out and "dropped before sending: 1  {'signal:limit': 1}" in out
    assert "btc-1: signal:limit  p 0.96  ask 0.95  limit 0.93" in out
    lock_orders([dict(type="order_suppressed", key="eth-2", reason="signal:shock"), dict(type="order_suppressed", key="eth-3", reason=None)])
    out = capsys.readouterr().out
    assert "{'signal:shock': 1, '?': 1}" in out and "eth-3: ?" in out
    lock_orders([dict(type="status")])
    assert capsys.readouterr().out == ""
