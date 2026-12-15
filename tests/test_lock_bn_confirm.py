"""reports/141: the Binance confirmation of the early rule (lock.asset_bn_z). ETH / SOL / XRP of the live early sniper and its paper
twins also need the lead measured on Binance alone, z_bn = ln(S_bn / K_bn) / (sigma_m * sqrt(tau0 + 19.5)) >= 2.7, with K_bn the
mean of the Binance mids of the strike seconds and sigma_m from the 60 s returns of the last hour; the inputs come from a side loop
(REST klines), never from the decision path; a missing input blocks a listed coin; BTC (its band) and every other unit unchanged."""
import asyncio
import glob
import json
import math
import os
import time

import pytest

import pmbot.bot.lock as lockmod
from pmbot.bot.lock import (LockBot, PaperTaker, decide_early, load_lock_config, strike_from_seconds)
from pmbot.bot.state import State, Window
from pmbot.lockmodel import minute_sigma

ROOT = os.path.join(os.path.dirname(__file__), "..")
LIVE = os.path.join(ROOT, "config", "lock15_early_live.toml")
TWIN = os.path.join(ROOT, "config", "lock15_early.toml")
FAMILY = ("lock15_early_live.toml", "lock15_early.toml", "lock15_early_alt.toml", "lock15_early_stop.toml")
WANT = {"eth": 2.7, "sol": 2.7, "xrp": 2.7}


class _J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))

    def of(self, kind):
        return [kw for k, kw in self.ev if k == kind]


# ------------------------------------------------------------------------------------------------ the pure decision
def _inputs(c, lead_cl_bp=60.0):
    """A window 100 s into the zone (tau0 = 138 s): Chainlink 60 bp over the strike at a 1 bp sigma = z 4.8 (the rule wants Up),
    Binance flat (no guard), a seller of Up at 0.99."""
    T = 1_800_000_000
    now = (T + 100) * 1000
    K = 100.0
    v = K * math.exp(lead_cl_bp * 1e-4)
    return dict(c=c, T=T, K=K, now_ms_=now, cl_last=(v, now - 1000, now - 300), sigma=1e-4, bn_now=75000.0,
                bn_at_last=75000.0, bn_1s=75000.0, bn_3s=75000.0, ask_up=(0.99, 100.0), ask_dn=(0.02, 100.0))


def _kbn(lead_bp):
    return 75000.0 * math.exp(-lead_bp * 1e-4)


def test_decide_early_without_the_confirmation_is_unchanged():
    c = load_lock_config(LIVE).lock
    sig, ctx = decide_early(**_inputs(c))
    assert sig and sig["side"] == "U" and sig["ask"] == 0.99
    assert "z_bn" not in ctx and "bn_zmin" not in ctx
    sig2, ctx2 = decide_early(**_inputs(c), bn_k=_kbn(40), bn_sigma=1e-4)          # inputs known, no minimum: journal only
    assert sig2 == sig and ctx2["z_bn"] == pytest.approx(40 / math.sqrt(138 + 19.5), abs=1e-3)
    assert ctx2["lead_bn_bp"] == pytest.approx(40.0, abs=1e-3) and ctx2["sigma_m_bp"] == 1.0


def test_a_weak_binance_lead_is_blocked_after_every_other_check():
    c = load_lock_config(LIVE).lock
    den = math.sqrt(138 + 19.5)
    sig, ctx = decide_early(**_inputs(c), bn_k=_kbn(40), bn_sigma=1e-4, bn_zmin=2.7)       # z_bn 3.19: passes
    assert sig and ctx["z_bn"] == pytest.approx(40 / den, abs=1e-3)
    sig, ctx = decide_early(**_inputs(c), bn_k=_kbn(30), bn_sigma=1e-4, bn_zmin=2.7)       # z_bn 2.39: blocked
    assert sig is None and ctx["why"] == "bn_z" and ctx["z_bn"] == pytest.approx(30 / den, abs=1e-3)
    assert ctx["ask"] == 0.99 and ctx["bn_zmin"] == 2.7       # checked last: a bn_z record is a signal with a seller in the band
    edge = 2.7 * 1e-4 * den * 1e4                                                         # exactly at the minimum: passes
    sig, ctx = decide_early(**_inputs(c), bn_k=_kbn(edge + 1e-6), bn_sigma=1e-4, bn_zmin=2.7)
    assert sig
    sig, ctx = decide_early(**_inputs(c), bn_k=_kbn(-40), bn_sigma=1e-4, bn_zmin=2.7)      # Binance on the other side
    assert sig is None and ctx["why"] == "bn_z" and ctx["z_bn"] < 0
    # the Chainlink checks still come first: no Chainlink signal = the old reason, whatever Binance says
    sig, ctx = decide_early(**_inputs(c, lead_cl_bp=30.0), bn_k=_kbn(80), bn_sigma=1e-4, bn_zmin=2.7)
    assert sig is None and ctx["why"] == "z"
    sig, ctx = decide_early(**{**_inputs(c), "ask_up": (0.97, 100.0)}, bn_k=_kbn(30), bn_sigma=1e-4, bn_zmin=2.7)
    assert sig is None and ctx["why"] == "ask_too_low"


@pytest.mark.parametrize("missing", [{"bn_k": None, "bn_sigma": 1e-4}, {"bn_k": 74700.0, "bn_sigma": None}, {}])
def test_a_listed_coin_without_the_inputs_does_not_enter(missing):
    c = load_lock_config(LIVE).lock
    sig, ctx = decide_early(**_inputs(c), bn_zmin=2.7, **missing)
    assert sig is None and ctx["why"] == "bn_z_na" and "z_bn" not in ctx


# ------------------------------------------------------------------------------------------------ inputs
def test_minute_sigma_and_strike_from_seconds():
    closes = [100.0 * math.exp(1e-3 * (k % 2)) for k in range(61)]           # +-10 bp every minute
    assert minute_sigma(closes, 50) == pytest.approx(1e-3 / math.sqrt(60))
    assert minute_sigma(closes[:40], 50) is None
    T = 1_800_000_000
    by = {s: 10.0 for s in range(T - 70, T - 2)}
    by.update({s: 20.0 for s in range(T - 32, T - 2)})
    assert strike_from_seconds(by, T) == pytest.approx(15.0)
    gap = {s: v for s, v in by.items() if not T - 40 <= s < T - 30}            # 10 missing seconds: forward-filled from T-41
    assert strike_from_seconds(gap, T) == pytest.approx((32 * 10.0 + 28 * 20.0) / 60)
    few = {s: v for s, v in by.items() if not T - 40 <= s < T - 29}            # 11 missing: under 50 seen
    assert strike_from_seconds(few, T) is None
    assert strike_from_seconds({}, T) is None


# ------------------------------------------------------------------------------------------------ configs
def test_the_live_early_family_carries_the_confirmation_and_nobody_else():
    for path in glob.glob(os.path.join(ROOT, "config", "lock*.toml")) + [os.path.join(ROOT, "config", n)
                                                                           for n in ("above.toml", "range.toml", "touch.toml")]:
        if not os.path.exists(path):
            continue
        name = os.path.basename(path)
        assert load_lock_config(path).lock.asset_bn_z == (WANT if name in FAMILY else {}), name
    live = load_lock_config(LIVE).lock
    assert "btc" not in live.asset_bn_z and live.asset_band["btc"] == [0.991, 0.995]    # BTC: its band, no confirmation


@pytest.mark.parametrize("bad", [{"eth": 0}, {"eth": 0.0}, {"eth": 11}, {"eth": True}, {"eth": "2.7"}, {"ada": 2.7}, [2.7]])
def test_bad_confirmation_settings_are_refused(bad):
    with pytest.raises(ValueError, match="asset_bn_z"):
        load_lock_config(LIVE, overrides={"lock": {"asset_bn_z": bad}})


@pytest.mark.parametrize("name", ["lock15_live.toml", "lock_fair.toml", "lock_99_live.toml"])
def test_the_confirmation_is_for_the_early_zone_only(name):
    with pytest.raises(ValueError, match="asset_bn_z"):
        load_lock_config(os.path.join(ROOT, "config", name), overrides={"lock": {"asset_bn_z": {"eth": 2.7}}})


# ------------------------------------------------------------------------------------------------ the bot
def _bot(tmp_path, cfg_path=TWIN, assets=("eth", "btc"), state="s.json"):
    """A paper early bot 100 s into the zone of a 15m window per coin: Chainlink 60 bp over the strike (z 4.8), Binance flat
    at 75000, a seller of Up at 0.99 (BTC 0.993, its band)."""
    cfg = load_lock_config(cfg_path, overrides={"risk": {"state_file": str(tmp_path / state), "kill_file": ""},
                                                "execution": {"mode": "paper"}})
    j = _J()
    st = State(cfg.lock.assets)
    bot = LockBot(cfg, j, broker=PaperTaker(st, exec_ms=0))
    bot.st = st
    now_s = int(time.time())
    start = now_s - 700
    ws = {}
    for a in assets:
        w = Window(asset=a, start=start, slug="s" + a, condition_id="c" + a, token_up="tu" + a, token_down="td" + a,
                   end=start + 900)
        st.add_window(w)
        bot.strikes[w.key] = 100.0
        st.books["tu" + a].asks = {0.993 if a == "btc" else 0.99: 500.0}          # BTC buys only in its band 0.991-0.995
        st.books["tu" + a].bids = {0.97: 300.0}
        st.books["td" + a].asks = {0.02: 300.0}
        ws[a] = w
    return bot, j, ws, now_s * 1000


def _pass(bot, now):
    for a in {w.asset for w in bot.st.windows.values()}:
        px, t_s = bot.st.prices[a], int(now // 1000)
        v = 100.0 * math.exp(60e-4)
        px.cl_by_sec[t_s - 1] = v
        px.cl_last = (v, (t_s - 1) * 1000, now - 300)
        last = px.bn_hist[-1][0] if px.bn_hist else -1
        for k in range(40):
            ts = now - 4000 + k * 100
            if ts > last:
                px.bn_hist.append((ts, 75000.0))
        bot.st.feed_alive["binance"] = now
        bot.st.feed_alive["clob"][a] = now
        h = bot.hsig[a]
        h.last_sec, h.last_v = t_s - 1, v
        h.buckets = {(t_s - 1) // 60: [3600 * 1e-8, 3600]}

    async def go():
        await bot.decide_once(now)
        await asyncio.sleep(0.01)
    asyncio.run(go())


def test_the_bot_blocks_a_weak_binance_lead_and_takes_a_strong_one(tmp_path):
    bot, j, ws, now = _bot(tmp_path)
    assert bot.bn_z_on
    eth, btc = ws["eth"].key, ws["btc"].key
    _pass(bot, now)                                         # no Binance inputs yet: ETH waits, BTC (not listed) is unchanged
    assert not bot.entries.get(eth) and bot.entries.get(btc)
    assert [r["why"] for r in j.of("lock_state") if r["key"] == eth] == ["bn_z_na"]
    for a in ("eth", "btc"):
        bot.bn_msig[a] = (1e-4, time.time())
    bot.bn_strikes[eth] = _kbn(20)                          # z_bn 1.6: blocked
    _pass(bot, now + 1000)
    assert not bot.entries.get(eth)
    st = [r for r in j.of("lock_state") if r["key"] == eth][-1]
    assert st["why"] == "bn_z" and st["z_bn"] == pytest.approx(20 / math.sqrt(137 + 19.5), abs=0.01) and st["ask"] == 0.99
    bot.bn_strikes[eth] = _kbn(40)                          # z_bn 3.2: the entry
    _pass(bot, now + 2000)
    assert bot.entries.get(eth)
    ent = [r for r in j.of("lock_entry") if r["key"] == eth][0]
    assert ent["z_bn"] == pytest.approx(40 / math.sqrt(136 + 19.5), abs=0.01) and ent["bn_zmin"] == 2.7
    bot.bn_msig["eth"] = (1e-4, time.time() - lockmod.BN_Z_MAX_AGE_S - 1)       # a stale sigma is no sigma
    assert bot.bn_msigma("eth") is None and bot.bn_msigma("btc") == 1e-4


def test_units_without_the_setting_never_start_the_side_loop(tmp_path):
    for name in ("lock_1h_early.toml", "lock15_live.toml"):
        cfg = load_lock_config(os.path.join(ROOT, "config", name),
                               overrides={"risk": {"state_file": str(tmp_path / (name + ".json")), "kill_file": ""},
                                          "execution": {"mode": "paper"}})
        bot = LockBot(cfg, _J(), broker=PaperTaker(State(cfg.lock.assets), exec_ms=0))
        assert not bot.bn_z_on


def test_the_side_loop_fetches_the_sigma_and_a_strike_the_bot_missed(tmp_path, monkeypatch):
    bot, j, ws, now = _bot(tmp_path, assets=("eth", "sol"))
    calls = {"m": [], "s": []}
    closes = [75000.0 * math.exp(1e-3 * (k % 2)) for k in range(61)]

    def fake_minutes(asset, n):
        calls["m"].append((asset, n))
        if asset == "xrp":
            raise RuntimeError("REST down")
        return closes

    def fake_seconds(asset, t0, n):
        calls["s"].append((asset, t0, n))
        return {s: 74800.0 for s in range(t0, t0 + n)}

    monkeypatch.setattr(lockmod, "fetch_minute_closes", fake_minutes)
    monkeypatch.setattr(lockmod, "fetch_second_closes", fake_seconds)
    monkeypatch.setattr(lockmod, "BN_Z_LOOP_S", 0.0)
    eth, sol = ws["eth"].key, ws["sol"].key
    start = ws["eth"].start
    mids = bot.st.prices["sol"].bn_sec_mid                 # SOL: the bot saw its strike seconds itself, no request
    for s in range(start - 70, start - 2):
        mids[s] = 150.0
    n = {"k": 0}

    def alive():
        n["k"] += 1
        return n["k"] <= 2
    bot.alive = alive
    asyncio.run(bot.bn_confirm_loop())
    assert {a for a, _ in calls["m"]} == {"btc", "eth", "sol", "xrp"} and all(k == lockmod.BN_Z_MINUTES for _, k in calls["m"])
    assert bot.bn_msigma("eth") == pytest.approx(1e-3 / math.sqrt(60)) and bot.bn_msigma("xrp") is None   # one coin's failure only
    assert len(calls["m"]) == 4                            # the second pass does not refetch within BN_Z_REFRESH_S
    assert calls["s"] == [("eth", start - 70, 68)]          # ETH asked once, SOL taken from the bot's own seconds
    assert bot.bn_strikes[eth] == pytest.approx(74800.0) and bot.bn_strikes[sol] == pytest.approx(150.0)
    assert [r["src"] for r in j.of("bn_strike") if r.get("src")] == ["klines"]
    bot._save_state()                                      # a restart inside the window keeps both strikes
    d = json.load(open(tmp_path / "s.json"))
    assert set(d["bn_strikes"]) == {eth, sol}
    bot2, _, _, _ = _bot(tmp_path, assets=())
    assert bot2.bn_strikes == {eth: pytest.approx(74800.0), sol: pytest.approx(150.0)}


def test_the_side_loop_leaves_a_window_alone_outside_its_useful_time(tmp_path, monkeypatch):
    bot, j, ws, now = _bot(tmp_path, assets=("eth",))
    asked = []
    monkeypatch.setattr(lockmod, "fetch_minute_closes", lambda a, n: [])
    monkeypatch.setattr(lockmod, "fetch_second_closes", lambda a, t0, n: asked.append(a) or {})
    monkeypatch.setattr(lockmod, "BN_Z_LOOP_S", 0.0)
    w = ws["eth"]
    w.start = int(time.time()) - 900 + 30                 # the closing minute: too late to be of use
    n = {"k": 0}
    bot.alive = lambda: (n.__setitem__("k", n["k"] + 1) or n["k"] <= 1)
    asyncio.run(bot.bn_confirm_loop())
    assert asked == [] and not bot.bn_msig
