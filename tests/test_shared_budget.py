"""Offline shared-risk tests. All files, peers and orders are local test doubles."""
import asyncio
import json
import multiprocessing
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from pmbot import notify
from pmbot.bot import day_budget, lock
from pmbot.bot.state import Window

START = 1797465600  # 17 Dec 00:00 UTC
DAY = "2026-12-17"
KEY = f"btc-{START}"
EMPTY = {"realized_by_day": {}, "open": {}, "duration": 900}


class Broker:
    mode = "live"

    def __init__(self):
        self.calls = []

    async def buy(self, token, key, side, limit, shares):
        self.calls.append((key, shares))
        price = 0.90
        size = round(shares * limit, 2) / price
        return price, size, size * lock.fee_per_share(price)


@pytest.fixture
def account(tmp_path, monkeypatch):
    now = [START+869.05]
    monkeypatch.setattr(lock, "PEER_FUSE", True)
    monkeypatch.setattr(time, "time", lambda: now[0])
    peer = tmp_path / "peer.json"
    peer.write_text(json.dumps(EMPTY))
    # bn_agree 0: these tests are about the order path; the second price (reports/167) has its own in tests/test_lock_second_price.py
    cfg = lock.load_lock_config("config/lock15_live.toml", overrides={"lock": {"bn_agree": 0.0}, "execution": {"cl_feed": "polybolt"}, "risk": {
        "kill_file": str(tmp_path / "STOP"), "state_file": str(tmp_path / "own.json"),
        "peer_state_files": [str(peer)], "peer_budget": "enforce",
        "max_request_shares": 0, "peer_loss_limit": 30.0, "capital_since": "", "min_signal_p": 0.0,
        "capital_limit": 0., "peer_open_limit": 0., "daily_loss_limit": 36.}})
    j = SimpleNamespace(events=[])
    j.log = lambda kind, **kw: j.events.append((kind, kw))
    bot = lock.LockBot(cfg, j, broker=Broker())
    return bot, peer, now


def buy(bot, count=40, start=START, coin="btc"):
    w = Window(coin, start, "slug", "cond", "u", "d", start+900)
    bot.busy.add(w.key)
    bot.pending[w.key] = count * 0.91
    asyncio.run(bot._execute(w, {"side": "U", "p": .935626, "ask": .90, "limit": .91}, count, {}))


def test_btc_17dec_reduced_order_stops_without_charging_hypothetical_loss(account):
    bot, peer, now = account
    buy(bot)
    assert bot.broker.calls == [(KEY, 30)]
    entry = bot.entries[KEY][0]
    assert entry["budget_cut"] == {"requested": 40, "sent": 30}
    assert dict(bot.j.events)["lock_entry"]["budget_fit"] == 30
    assert not bot.pending and not bot._unconfirmed
    bot._settle(KEY, "Down")
    assert bot.day_pnl() == pytest.approx(-27.4911, abs=.001)
    assert bot.risk["peer_stop_day"] == bot.risk["killed_day"] == DAY
    assert bot.risk["kill_streak"] == 1 and not bot.risk["kill_hold"]
    rec = dict(bot.j.events)["peer_stop"]
    assert rec["budget_cut"] and "уменьшения" in notify.event_message("peer_stop", rec, mode="live")
    again = lock.LockBot(bot.cfg, bot.j, broker=Broker())
    assert not again.can_enter()[0]
    now[0] += 86400
    assert again.can_enter()[0]
    buy(again, start=START+86400)
    again._settle(f"btc-{START+86400}", "Down")
    assert again.risk["kill_streak"] == 2 and again.risk["kill_hold"]


def test_resized_win_or_small_partial_loss_does_not_trigger_day_stop(account):
    bot, peer, now = account
    buy(bot)
    bot._settle(KEY, "Up")
    assert bot.can_enter()[0] and not bot.risk.get("killed_day")

    async def tiny_fill(*args):
        return .9, .5, .003

    bot.broker.buy = tiny_fill
    buy(bot, coin="eth")
    bot._settle(f"eth-{START}", "Down")
    assert bot.can_enter()[0] and not bot.risk.get("peer_stop_day")


def test_stale_peer_cache_cannot_release_unsettled_stake(account):
    bot, peer, now = account
    assert bot.can_enter()[0]
    peer.write_text(json.dumps({**EMPTY, "open": {KEY: [{"cost": 24.9, "fee": .15}]},
                                "provisional": {KEY: 100}, "unconfirmed": {KEY: .25}}))
    buy(bot)
    assert not bot.broker.calls and not bot.busy and not bot.pending
    assert dict(bot.j.events)["lock_state"]["why"] == "risk:day_budget"
    peer.write_text(json.dumps({**EMPTY, "realized_by_day": {DAY: 10}}))
    buy(bot)
    assert bot.broker.calls == [(KEY, 40)]


def test_day_of_end_is_used_for_positions_over_midnight(account):
    bot, peer, now = account
    now[0] = START-18
    peer.write_text(json.dumps({**EMPTY, "duration": 3600, "realized_by_day": {"2026-12-16": 100.0},
                                "open": {f"btc-{START-3600}": [{"cost": 10, "fee": .01}],
                                         f"eth-{START-7200}": [{"cost": 60, "fee": 0}]}}))
    buy(bot, start=START-900)
    assert bot.broker.calls == [(f"btc-{START-900}", 20)]


def test_confirmed_sale_is_not_negative_risk(account):
    snapshot = {**EMPTY, "open": {KEY: [{"cost": 10, "fee": .1}, {"cost": -15, "fee": .1, "sale": True}]}}
    assert day_budget.available(snapshot, [], DAY, DAY, 30).room == 30


def test_unknown_order_keeps_daily_reserve_after_expiry_and_reboot(account):
    bot, peer, now = account

    async def timeout(*args):
        raise TimeoutError

    bot.broker.buy = timeout
    buy(bot)
    assert bot._unconfirmed[KEY] == pytest.approx(29.23)
    now[0] = START+1000
    again = lock.LockBot(bot.cfg, bot.j, broker=Broker())
    assert not again.pending and KEY in again._unconfirmed
    buy(again, 5, START+900)
    assert not again.broker.calls
    now[0] = START+86400+820
    asyncio.run(again.decide_once(int(now[0]*1000)))
    assert not again._unconfirmed
    buy(again, 5, START+86400)
    assert len(again.broker.calls)==1


def test_uncertain_reservation_includes_low_price_fee():
    # A cheaper execution buys more shares. Fee at 23c is much higher than at the cap.
    assert day_budget.buy_reserve(40, .91) > 36.4 * (1 + .07 * (1 - .23))
    for limit in (.9, .91, .93, .95, .98, .99, .995):
        for cents in range(0, 5010, 5):
            room=cents/100
            fit=day_budget.fit_buy(40, limit, room)
            assert fit == 0 or (5 <= fit <= 40 and day_budget.buy_reserve(fit, limit) <= room+1e-8)
            if fit<40:
                assert day_budget.buy_reserve(max(5, fit+1), limit) > room-1e-9


@pytest.mark.parametrize("content", [None, "{", "[]", "{}", '{"open":{},"realized_by_day":{"2026-12-17": "nan"}}',
                                      '{"realized_by_day":{},"open":{"unknown":[{"cost":1,"fee":1}]}}'])
def test_no_buy_when_peer_missing_or_corrupt(account, content):
    bot, peer, now = account
    if content is None:
        peer.unlink()
    else:
        peer.write_text(content)
    buy(bot)
    assert not bot.broker.calls and not bot.busy and not bot.pending
    assert "budget_error" in dict(bot.j.events)


def test_peer_latch_after_cached_check_blocks_dispatch(account):
    bot, peer, now = account
    assert bot.can_enter()[0]
    peer.write_text(json.dumps({**EMPTY, "peer_stop_day": DAY}))
    buy(bot)
    assert not bot.broker.calls


def test_emergency_stop_during_reservation_clears_before_exchange(account, monkeypatch):
    bot, peer, now = account
    save = bot._save_state

    def emergency():
        save()
        Path(bot.cfg.risk.kill_file).touch()

    monkeypatch.setattr(bot, "_save_state", emergency)
    buy(bot)
    assert not bot.broker.calls and not bot._unconfirmed
    assert not json.loads(Path(bot.cfg.risk.state_file).read_text()).get("unconfirmed")


def test_observation_only_preserves_original_order(account):
    bot, peer, now = account
    bot.cfg.risk.peer_budget = "observe"
    buy(bot)
    assert bot.broker.calls == [(KEY, 40)]
    assert dict(bot.j.events)["lock_entry"]["budget_fit"] == 30


def test_simultaneous_entry_skips_instead_of_blocking_event_loop(account):
    bot, peer, now = account
    with day_budget.reservation_lock(peer):
        buy(bot)
    assert not bot.broker.calls and not bot.busy and not bot.pending
    assert bot.stats["budget_contention"] == 1


def _independent_order(own, peer, sync):
    sync.wait(timeout=20)
    for _ in range(200):
        try:
            with day_budget.reservation_lock(own):
                b = day_budget.available(EMPTY, [peer], DAY, DAY, 30)
                n = day_budget.fit_buy(40, .91, b.room)
                if n:
                    # Make the race visible if the files are mistakenly locked separately.
                    time.sleep(.02)
                    state={**EMPTY, "unconfirmed": {KEY: day_budget.buy_reserve(n, .91)}}
                    tmp=own.with_suffix(".tmp")
                    tmp.write_text(json.dumps(state))
                    os.replace(tmp, own)
                return
        except BlockingIOError:
            time.sleep(.005)
    raise RuntimeError("could not reserve budget")


def test_two_processes_cannot_spend_same_allowance(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    sync = ctx.Barrier(2)
    a,b = tmp_path/"a.json", tmp_path/"b.json"
    for f in (a,b):
        f.write_text(json.dumps(EMPTY))
    processes = [ctx.Process(target=_independent_order, args=(own, peer, sync)) for own,peer in ((a,b),(b,a))]
    for p in processes:
        p.start()
    try:
        for p in processes:
            p.join(timeout=24)
            assert p.exitcode == 0
    finally:
        for p in processes:
            if p.is_alive():
                p.terminate()
                p.join()
    assert day_budget.available(json.loads(a.read_text()), [b], DAY, DAY, 30).reserved == pytest.approx(29.23)


@pytest.mark.parametrize("record", [
    {}, [], {"open": {}, "realized_by_day": {DAY: float("nan")}},
    {"open": {}, "realized_by_day": {}, "duration": 300},
    {"open": {}, "realized_by_day": {}, "unconfirmed": {KEY: -1}},
])
def test_semantically_invalid_own_data_prevents_start(account, record):
    bot, peer, _ = account
    Path(bot.cfg.risk.state_file).write_text(json.dumps(record))
    with pytest.raises(RuntimeError, match="invalid live risk state"):
        lock.LockBot(bot.cfg, bot.j, broker=Broker())


@pytest.mark.parametrize("bad", [("NaN", "0"), ("-1","2"), ("0","Infinity"), ("300", "0")])
def test_impossible_broker_amounts_are_never_counted_as_fills(bad):
    from pmbot.bot.live import TakerLiveBroker

    async def invalid(*args, **kwargs):
        return SimpleNamespace(ok=True, making_amount=bad[0], taking_amount=bad[1],
                               status="matched", order_id="test")

    b = TakerLiveBroker(40, client=SimpleNamespace(place_market_order=invalid, create_market_order=invalid, post_order=invalid))
    with pytest.raises(ValueError):
        asyncio.run(b.place_fak_sell("u", KEY, "U", .9, 10))
    if bad[1] != "0" or bad[0] == "NaN":
        with pytest.raises(ValueError):
            asyncio.run(b.place_fak("u", KEY, "U", .91, 10))


def test_day_budget_line_and_telegram_settlement(account, monkeypatch):
    from pmbot import ops
    bot, peer, now = account
    buy(bot)
    monkeypatch.setattr(ops, "load_toml", lambda cfg: {"risk": vars(bot.cfg.risk)})
    line = ops.shared_budget_line([{"config":"demo"}])
    assert "−30$" in line and "в резерве 27.49$" in line and "остаток 2.51$" in line
    bot.meta[KEY]={"_fee_schedule": {"rate": .05,"exponent": 1}}
    bot._settle(KEY, "Down")
    assert "общая пауза" in ops.shared_budget_line([{"config": "demo"}])
    settlement = dict(bot.j.events)["settle"]
    assert settlement["settlement_day"] == DAY
    msg=notify.event_message("settle", settlement, unit="pmbot-lock-15-live", mode="live")
    assert "с 40 до 30 акций" in msg and "−27.44$" in msg and "−27.49$" in msg


def test_all_live_peers_use_the_same_scope():
    files = [f for f in Path("config").glob("lock*live.toml") if "peer_loss_limit =" in f.read_text()]
    risks = [lock.load_lock_config(str(f)).risk for f in files]
    paths = {r.state_file for r in risks}
    assert len(paths)==6
    for r in risks:
        assert set(r.peer_state_files) == paths - {r.state_file}
        # reports/154 (19 Dec, REAL MONEY, owner: "сделай 2 пункта по красоте и запусти"): the shared day limit 25 and open limit 32
        # (were 10.70), the -$40 drawdown unchanged; requests: Ступени 15, the slow 1h / 4h / 1d units 10, the early 15m and L99 5
        want = {"lock15_live.json": 15, "lock_1h_early_live.json": 10, "lock_4h_early_live.json": 10, "lock_1d_early_live.json": 10}
        assert r.peer_budget == "enforce" and r.peer_loss_limit == 32.0       # 25 first, 32 the same day (reports/154)
        assert r.max_request_shares == want.get(Path(r.state_file).name, 5)
        assert r.capital_limit == 40.0 and r.peer_open_limit == 32.0
        assert r.capital_since == "2026-12-18"
        primary = Path(r.state_file).name == "lock15_live.json"
        assert r.profit_only == (Path(r.state_file).name == "lock_99_live.json")
        assert r.min_signal_p == (.93 if primary else 0.0)


def test_invalid_mode_never_disables_risk_silently():
    with pytest.raises(ValueError,match="peer_budget"):
        lock.load_lock_config("config/lock15_live.toml", overrides={"risk": {"peer_budget": "typo"}})


@pytest.mark.parametrize("elapsed,reason", [(2, "stale_before_send"), (31, "entry_expired")])
def test_slow_disk_does_not_send_an_expired_decision(account, monkeypatch, elapsed, reason):
    bot, peer, now = account
    save = bot._save_state
    started = int(now[0]*1000)

    def stalled():
        save()
        now[0] += elapsed

    monkeypatch.setattr(bot, "_save_state", stalled)
    w=Window("btc",START,"slug","cond","u","d",START+900)
    asyncio.run(bot._execute(w, {"side":"U","p":.935626,"ask":.90,"limit":.91},40,{"t_dec":started}))
    assert not bot.broker.calls
    assert dict(bot.j.events)["order_suppressed"]["reason"] == reason
    assert not bot._unconfirmed and not bot.pending


@pytest.mark.parametrize("raises", [False, True])
def test_live_stops_if_settlement_task_dies(account, monkeypatch, raises):
    bot, peer, now = account
    calls=[]

    async def start():
        calls.append("start")

    async def stop():
        calls.append("stop")

    async def interrupted(*args, **kwargs):
        await asyncio.Event().wait()

    async def settle():
        if raises:
            raise RuntimeError("deliberate settlement failure")

    bot.broker.start=start
    bot.broker.stop=stop
    bot.feeds={}
    monkeypatch.setattr(lock,"freeze_gc",lambda:0)
    for name in ("rtds_feed","polybolt_feed","binance_feed"):
        monkeypatch.setattr(lock,name,interrupted)
    for name in ("_refreeze","discover_loop","decide_loop","status_loop","strike_check_loop","lag_loop","warm_loop"):
        monkeypatch.setattr(bot,name,interrupted)
    monkeypatch.setattr(bot,"settle_loop",settle)
    with pytest.raises(RuntimeError,match="deliberate settlement failure" if raises else "settlement loop exited"):
        asyncio.run(asyncio.wait_for(bot.run(),timeout=8))
    assert calls == ["start","stop"] and bot._stop
    assert not bot.broker.calls and "final" in dict(bot.j.events)


class FakeSinglePost:
    """Only build a dictionary. Never sign or contact a service."""
    def __init__(self, change=lambda: None, error=None):
        self.change, self.error = change, error
        self.prepared, self.posted = [], []

    async def create_market_order(self, **params):
        self.prepared.append(params)
        self.change()
        return params

    async def place_market_order(self, **params):
        raise AssertionError("unexpected allowance recovery")

    async def post_order(self, order):
        self.posted.append(order)
        if self.error:
            raise self.error
        return SimpleNamespace(ok=True, making_amount="27.30", taking_amount="30.3333",
                               status="matched", order_id="fake")


def use_single_post(bot, client):
    bot.broker = lock.LiveTaker(40, bot.j)
    bot.broker.b.client = client


def test_exact_buy_payload_no_allowance_recovery(account):
    bot, _, now = account
    client = FakeSinglePost(lambda: now.__setitem__(0, now[0] + .1))
    use_single_post(bot, client)
    buy(bot)
    assert client.posted == client.prepared == [dict(asset_id="u", side="BUY", amount="27.30",
                            max_spend=f"{lock.fak_budget(30,.91):.2f}", max_price="0.91", order_type="FAK")]
    assert bot.entries[KEY][0]["shares"] == 30.3333
    assert dict(bot.j.events)["lock_entry"]["prepare_ms"] in (99, 100, 101)
    assert not bot.pending and not bot._unconfirmed


@pytest.mark.parametrize("exc_type", [TimeoutError, ValueError])
def test_local_buy_preparation_cannot_lock_future_budget(account, exc_type):
    bot, _, _ = account

    def failed():
        assert json.loads(Path(bot.cfg.risk.state_file).read_text())["unconfirmed"][KEY] > 27.3
        raise exc_type("metadata could include private details")

    client = FakeSinglePost(failed)
    use_single_post(bot, client)
    buy(bot)
    assert len(client.prepared) == 1 and not client.posted
    assert not bot.entries and not bot.pending and not bot._unconfirmed and not bot.busy
    assert not json.loads(Path(bot.cfg.risk.state_file).read_text()).get("unconfirmed")
    assert not bot.stats["orders"] and not bot.stats["missed"]
    assert bot.next_try[KEY] == float("inf")
    event = dict(bot.j.events)["order_suppressed"]
    assert event["reason"] == "prepare_failed" and event["err"] == exc_type.__name__
    assert "private details" not in str(bot.j.events)
    again = lock.LockBot(bot.cfg, bot.j, broker=Broker())
    assert not again._unconfirmed and not again.pending
    buy(again, coin="eth")
    assert again.broker.calls == [(f"eth-{START}", 30)]


def test_timeout_after_submission_still_blocks_retry_and_keeps_reservation(account):
    bot, _, _ = account
    client = FakeSinglePost(error=TimeoutError("reply lost"))
    use_single_post(bot, client)
    buy(bot)
    assert len(client.prepared) == len(client.posted) == 1
    assert bot.pending and bot._unconfirmed[KEY] > 27.3
    assert bot.stats["orders"] == bot.stats["missed"] == 1
    again = lock.LockBot(bot.cfg, bot.j, broker=Broker())
    assert again._unconfirmed == bot._unconfirmed and again.next_try[KEY] == float("inf")
    assert "order_suppressed" not in dict(bot.j.events)


def setup_decision(account, early=False):
    bot, peer, now = account
    if early:
        cfg = lock.load_lock_config("config/lock15_early_live.toml", overrides={"risk": {
            "kill_file": bot.cfg.risk.kill_file, "state_file": bot.cfg.risk.state_file, "peer_state_files": [str(peer)]}})
        bot = lock.LockBot(cfg, bot.j, broker=Broker())
    bot.cfg.risk.capital_since = DAY
    bot.cfg.risk.peer_loss_limit = bot.cfg.risk.peer_open_limit = 10.70
    bot.cfg.risk.capital_limit = 40
    bot.cfg.risk.max_request_shares = 5
    bot.cfg.risk.min_signal_p = 0 if early else .95
    w = Window("btc", START, "slug", "cond", "u", "d", START + 900, tick=.001)
    bot.st.add_window(w)
    bot.strikes[KEY] = 100.
    ts = (bot.anchor(w.start) + (150 if early else 240)) * 1000
    now[0] = ts / 1000 + .8
    px = bot.st.prices["btc"]
    for offset in range(-15, 1):
        t = ts + offset * 1000
        px.on_chainlink(100.50 if early else 100.05, t, t+750)
        px.on_binance(100., t-10)
    px.on_binance(100., ts+500)
    bot.st.feed_alive["binance"] = ts + 500
    bot.st.feed_alive["clob"]["btc"] = ts + 785
    bot.st.books["u"].asks = {(.993 if early else .90): 50}
    bot.st.books["d"].asks = {.01: 50}
    if early:
        h = bot.hsig["btc"]
        h.last_sec, h.last_v = ts // 1000, 100.5
        h.buckets = {h.last_sec // 60: [3600 * 1e-8, 3600]}
    else:
        v = bot.sig["btc"]
        v.num, v.den, v.n = (.5e-4)**2, 1., 5000
    return bot, now, px


async def run_decision(bot):
    await bot.decide_once(lock.now_ms())
    await asyncio.sleep(0)  # _execute runs in a new task. Our fake SDK never suspends.


class SmallSinglePost(FakeSinglePost):
    async def post_order(self, order):
        self.posted.append(order)
        return SimpleNamespace(ok=True, making_amount=order["amount"], taking_amount="5.001",
                               status="matched", order_id="fake")


@pytest.mark.parametrize("change,expected", [
    ("new_strike", "min_signal_p"), ("weaker", "min_signal_p"), ("reversal", "binance_against"),
    ("ask_falls", "ask_too_low"), ("no_ask", "no_ask"), ("gone", "window_gone"),
    ("early_falls", "ask_too_low"), ("early_spike", "binance_against"),
    ("unchanged", None), ("improves", None), ("early_ok", None)])
def test_recheck_live_signal_after_sdk_wait(account, change, expected):
    bot, now, px = setup_decision(account, change.startswith("early"))

    def move():
        now[0] += .02
        if change == "new_strike":
            bot.published[KEY] = 100.0025  # 0.25 bp is below the separate mismatch block
        elif change in ("weaker", "reversal", "improves", "early_spike"):
            mid = {"weaker": 99.997, "reversal": 99.985, "improves": 100.001, "early_spike": 99.98}[change]
            px.on_binance(mid, lock.now_ms()-1)
        elif change in ("ask_falls", "early_falls"):
            bot.st.books["u"].asks = {(.99 if bot.early else .23): 40}
        elif change == "no_ask":
            bot.st.books["u"].asks = {}
        elif change == "gone":
            bot.st.drop_window(KEY)

    client = SmallSinglePost(move)
    use_single_post(bot, client)
    asyncio.run(run_decision(bot))
    assert len(client.prepared) == 1
    assert not bot.pending and not bot.busy and not bot._unconfirmed
    assert not json.loads(Path(bot.cfg.risk.state_file).read_text()).get("unconfirmed")
    if expected:
        assert not client.posted and not bot.entries and not bot.stats["orders"]
        assert dict(bot.j.events)["order_suppressed"]["reason"] == "signal:" + expected
        assert bot.next_try.get(KEY, 0) != float("inf")
    else:
        assert len(client.posted) == 1 and KEY in bot.entries and bot.stats["orders"] == 1
        entry = dict(bot.j.events)["lock_entry"]
        assert entry["verified_p"] >= .95
        assert entry["verified_ask"] == entry["ask"]
        assert 0 <= entry["risk_ms"] <= entry["queue_ms"]
        assert entry["prepare_ms"] in (19, 20, 21) and entry["post_ms"] == 0


def test_tier_drop_does_not_send_high_cap_and_allows_new_valid_entry(account):
    bot, now, px = setup_decision(account)
    # A 0.25 bp change takes this example below 97% but keeps it above 95%.
    for sec in px.cl_by_sec:
        px.cl_by_sec[sec] = 100.065
    px.cl_last = (100.065, *px.cl_last[1:])
    client = SmallSinglePost(lambda: bot.published.update({KEY: 100.0025}))
    use_single_post(bot, client)
    asyncio.run(run_decision(bot))
    assert client.prepared[0]["max_price"] == "0.95"
    assert not client.posted and not bot.pending and not bot._unconfirmed
    assert dict(bot.j.events)["order_suppressed"]["reason"] == "signal:limit"
    now[0] += .05
    asyncio.run(run_decision(bot))
    assert len(client.posted) == 1 and client.posted[0]["max_price"] == "0.93"
    assert KEY in bot.entries and bot.stats["orders"] == 1


def test_local_recheck_failure_cannot_hold_the_budget_or_expose_exception(account, monkeypatch):
    bot, _, _ = setup_decision(account)
    client = SmallSinglePost()
    use_single_post(bot, client)

    def fail(*args):
        raise ValueError("untrusted value")

    monkeypatch.setattr(bot, "_recheck_buy", fail)
    asyncio.run(run_decision(bot))
    assert len(client.prepared) == 1 and not client.posted
    assert not bot.pending and not bot._unconfirmed and not bot.entries
    assert bot.next_try[KEY] == float("inf")
    assert "untrusted value" not in str(bot.j.events)
    assert dict(bot.j.events)["order_suppressed"]["reason"] == "check_failed"
    assert not json.loads(Path(bot.cfg.risk.state_file).read_text()).get("unconfirmed")


def test_shock_read_back_ignores_cached_value_just_before_post(account, monkeypatch):
    bot, _, _ = setup_decision(account)
    values = iter([0., 12.])
    monkeypatch.setattr(lock, "shock_from_samples", lambda *args: next(values))
    client = SmallSinglePost()
    use_single_post(bot, client)
    asyncio.run(run_decision(bot))
    assert len(client.prepared) == 1 and not client.posted
    assert not bot.pending and not bot._unconfirmed and KEY in bot.guard_t
    assert dict(bot.j.events)["order_suppressed"]["reason"] == "signal:shock"


def test_balance_refusal_cannot_change_approval_or_retry(account):
    bot, _, _ = account
    refusal = RuntimeError("not enough balance / allowance")
    refusal.status = 400
    client = FakeSinglePost(error=refusal)
    use_single_post(bot, client)
    buy(bot)
    buy(bot)
    assert len(client.prepared) == len(client.posted) == 1
    assert KEY not in bot.entries and bot._unconfirmed[KEY] > 27.30
    assert bot.next_try[KEY] == float("inf")


@pytest.mark.parametrize("block", ["stopping", "kill", "strike", "stale_before_send", "entry_expired",
                                   "peer_stop", "day_budget", "budget_error"])
def test_refuse_buy_if_conditions_change_while_awaiting_sdk(account, block):
    bot, peer, now = account

    def change():
        saved = json.loads(Path(bot.cfg.risk.state_file).read_text())
        assert saved["unconfirmed"][KEY] > 27.3
        if block == "stopping":
            bot._stop = True
        elif block == "kill":
            Path(bot.cfg.risk.kill_file).touch()
        elif block == "strike":
            bot.strike_bad.add(KEY)
        elif block == "stale_before_send":
            now[0] += 2
        elif block == "entry_expired":
            now[0] = START + 900.
        elif block == "peer_stop":
            peer.write_text(json.dumps({**EMPTY, "peer_stop_day": DAY}))
        elif block == "day_budget":
            peer.write_text(json.dumps({**EMPTY, "realized_by_day": {DAY:-5}}))
        elif block == "budget_error":
            peer.write_text("{")

    client = FakeSinglePost(change)
    use_single_post(bot, client)
    w = Window("btc", START, "slug", "cond", "u", "d", START+900)
    bot.busy.add(KEY)
    sig = {"side": "U", "p": .935626, "limit": .91, "ask": .90}
    asyncio.run(bot._execute(w, sig, 40, dict(t_dec=lock.now_ms(), bn_age_ms=5, cl_age_ms=10)))
    assert len(client.prepared) == 1 and not client.posted
    assert not bot.entries and not bot.pending and not bot._unconfirmed and not bot.busy
    assert not json.loads(Path(bot.cfg.risk.state_file).read_text()).get("unconfirmed")
    assert bot.stats["orders"] == 0
    assert dict(bot.j.events)["order_suppressed"]["reason"] == ("stopping" if block == "kill" else block)


def test_stop_between_sale_preparation_and_post(account):
    bot, _, _ = account
    client = FakeSinglePost(lambda: Path(bot.cfg.risk.kill_file).touch())
    use_single_post(bot, client)
    w = Window("btc", START, "slug", "cond", "u", "d", START+900)
    asyncio.run(bot._sell_excess(w, "U", "u", 10, .62, lock.now_ms()))
    assert len(client.prepared) == 1 and client.prepared[0]["side"] == "SELL"
    assert not client.posted and not bot.busy
    assert dict(bot.j.events)["lock_excess_done"]["why"] == "kill_file"


@pytest.fixture
def small_account(account):
    """Reproduce the 17 December share ceiling before the additional capital and signal filters."""
    old, peer, now = account
    cfg = lock.load_lock_config("config/lock15_live.toml", overrides={"execution": {"cl_feed": "polybolt"}, "risk": {
        "state_file": old.cfg.risk.state_file, "peer_state_files": [str(peer)], "kill_file": old.cfg.risk.kill_file,
        "peer_loss_limit": 5., "capital_since": "", "min_signal_p": 0.0, "max_request_shares": 5,
        "capital_limit": 0., "peer_open_limit": 0., "daily_loss_limit": 36.}})
    return lock.LockBot(cfg, old.j, broker=Broker()), peer, now


def test_dynamic_fit_from_40_to_five_preserves_old_stop(small_account):
    bot, peer, now = small_account
    # Historical reduction solely due to remaining room, not the fixed request size.
    bot.cfg.risk.max_request_shares = 40
    buy(bot)
    assert bot.broker.calls == [(KEY, 5)]
    b = day_budget.available(bot._risk_snapshot(), [peer], DAY, DAY, 5)
    assert 4.5 < b.reserved < 5 and b.room < .5
    bot.meta[KEY] = {"_fee_schedule": {"rate": .05, "exponent": 1}}
    bot._settle(KEY, "Down")
    result = dict(bot.j.events)["settle"]
    assert result["market_pnl"] == pytest.approx(-4.57275, abs=.0001)
    assert bot.risk["peer_stop_day"] == bot.risk["killed_day"] == DAY
    assert not bot.can_enter()[0]
    now[0] += 86400
    assert bot.can_enter()[0]
    buy(bot, start=START+86400)
    bot._settle(f"btc-{START+86400}", "Down")
    assert bot.risk["kill_hold"] and bot.risk["kill_streak"] == 2
    now[0] += 86400
    assert not bot.can_enter()[0]


@pytest.mark.parametrize("price,profit,expected", [
    (.90, 0, 5), (.91, 0, 5), (.93, 0, 5), (.95, 0, 0), (.995, 0, 0), (.995, .5, 5),
    (.91, -1, 0), (.91, 100, 5), (.99, 100, 5)])
def test_day_and_request_limits_apply_together(small_account, price, profit, expected):
    bot, peer, now = small_account
    peer.write_text(json.dumps({**EMPTY, "realized_by_day": {DAY: profit}}))
    ctx = {}
    n = bot._reserve_buy(KEY, 40, price, ctx)
    assert n == expected and ctx["requested_shares"] == 5
    if n:
        assert day_budget.buy_reserve(n, price) <= 5 + profit + 1e-8
    else:
        assert not bot.pending and not bot._unconfirmed


@pytest.mark.parametrize("invalid", [-1, 4, 5.5, True, "5"])
def test_bad_request_ceiling_refused(invalid):
    with pytest.raises(ValueError, match="max_request_shares"):
        lock.load_lock_config("config/lock15_live.toml", overrides={"risk":{"max_request_shares":invalid}})


EPOCH = "2026-12-18"
NEXT = "2026-12-19"
T0 = START + 86400


def current(bot, peer, config="lock15_live", *, legacy=True):
    risk = {"state_file": bot.cfg.risk.state_file, "kill_file": bot.cfg.risk.kill_file, "peer_state_files": [str(peer)]}
    if legacy:  # pre-owner allowance, preserve tests of the old $5 permanent budget
        risk.update(capital_limit=0., peer_open_limit=0., peer_loss_limit=5., profit_only=config!="lock15_live")
    else:       # the 17 Dec numbers these mechanics were written for; reports/154 raised the live ones (test_19dec_* below)
        risk.update(peer_loss_limit=10.70, peer_open_limit=10.70, max_request_shares=5)
        if config == "lock15_live":
            risk.update(daily_loss_limit=9.)
    if config == "lock15_live":
        risk["min_signal_p"] = .95        # the floor these mechanics were written for; live is 0.93 since reports/167
    cfg = lock.load_lock_config(f"config/{config}.toml", overrides={"risk": risk})
    return lock.LockBot(cfg, bot.j, broker=Broker())


def try_current(bot, start=T0, p=.96, limit=.93):
    w = Window("btc", start, "slug", "cond", "u", "d", start + 900)
    bot.busy.add(w.key)
    bot.pending[w.key] = 40 * limit
    asyncio.run(bot._execute(w, {"side": "U", "p": p, "ask": .90, "limit": limit}, 40, {}))
    return w.key


@pytest.mark.parametrize("p", [.935626, .9499999, None, "0.97", float('nan'), True, 1.05])
def test_capital_rejects_night_btc_and_invalid_signals_before_reserving(account, p):
    prev, peer, now = account
    now[0] += 86400
    bot = current(prev, peer)
    try_current(bot, p=p, limit=.91)
    assert not bot.broker.calls and not bot.busy and not bot.pending and not bot._unconfirmed
    assert dict(bot.j.events)["order_suppressed"]["reason"] == "min_signal_p"


def test_capital_is_not_reloaded_at_midnight_or_on_restart(account, monkeypatch):
    from pmbot import ops
    prev, peer, now = account
    bot = current(prev, peer)
    try_current(bot, start=START)
    assert not bot.broker.calls  # before the effective date
    now[0] += 86400
    key = try_current(bot, p=.95)
    assert bot.broker.calls == [(key, 5)]
    bot._settle(key, "Down")
    assert -5 < bot.day_pnl() < -4.5
    now[0] += 86400
    for _ in range(2):
        bot = current(bot, peer)
        assert bot.can_enter()[0]  # the day stop has lifted
        try_current(bot, start=T0+86400)
        b = bot._budget(bot._risk_snapshot(), [peer], NEXT)
        assert 0 < b.room < .5 and b.realized == 0 and b.capital_realized < -4.5
        assert not bot.broker.calls and not bot.pending
    monkeypatch.setattr(ops, "load_toml", lambda cfg: {"risk": vars(bot.cfg.risk)})
    line = ops.shared_budget_line([{"config": "demo"}])
    assert EPOCH in line and "без сброса" in line and "не хватает" in line


def test_unacknowledged_live_purchase_stays_reserved_across_utc_rollover(account):
    prev, peer, now = account
    now[0] += 86400
    bot = current(prev, peer)
    async def unknown(*args):
        raise TimeoutError
    bot.broker.buy = unknown
    key = try_current(bot)
    assert bot._unconfirmed[key] == 4.99
    now[0] += 86400 * 8
    asyncio.run(bot.decide_once(lock.now_ms()))
    bot._save_state()
    again = current(bot, peer)
    assert again._unconfirmed == {key: 4.99}
    try_current(again, start=T0+86400*8)
    assert not again.broker.calls and not again.pending
    budget = again._budget(again._risk_snapshot(), [peer], again.today())
    assert budget.room == pytest.approx(.01) and budget.capital_reserved == 4.99 and budget.reserved == 0


@pytest.mark.parametrize("pnl,open_usd,ok", [(0, 0, False), (5.30, 0, False), (5.31, 0, True),
                                            (6, 1, False), (10, 1, True)])
def test_secondary_strategy_requires_confirmed_profit_after_reserves(account, pnl, open_usd, ok):
    prev, peer, now = account
    now[0] += 2 * 86400
    # Early prices also require a profit today to fit the daily fee reserve.
    peer.write_text(json.dumps({**EMPTY, "realized_by_day": {DAY: 1000, EPOCH: pnl-.5, NEXT: .5},
                    "provisional": {KEY: 1000}, "open": {f"btc-{T0}": [{"cost": open_usd, "fee": 0}]}}))
    bot = current(prev, peer, "lock15_early_live")
    assert bot.cfg.risk.profit_only
    assert bot._reserve_buy(f"eth-{T0+86400}", 5, .99, {}) == (5 if ok else 0)


def test_capital_live_ownership_checked_again_after_sdk_prepare(account):
    prev, peer, now = account
    now[0] += 2 * 86400
    bot = current(prev, peer)
    def change():
        peer.write_text(json.dumps({**EMPTY, "realized_by_day": {EPOCH: -.1}}))
    client = FakeSinglePost(change)
    use_single_post(bot, client)
    try_current(bot, start=T0+86400)
    assert client.prepared and not client.posted and not bot._unconfirmed
    assert dict(bot.j.events)["order_suppressed"]["reason"] == "day_budget"


def test_future_settlement_and_invalid_history_cannot_fund_prior_epoch(account):
    prev, peer, now = account
    now[0] += 86400
    for when, value in [(NEXT, 200.0), ("bad-date", 200.0), (EPOCH, float('nan'))]:
        peer.write_text(json.dumps({**EMPTY, "realized_by_day": {when: value}}))
        bot = current(prev, peer)
        try_current(bot)
        assert not bot.broker.calls and not bot._unconfirmed
        assert "budget_error" in dict(bot.j.events)


def test_missing_capital_history_blocks_start_before_sdk(account):
    prev, peer, now = account
    bot = current(prev, peer)
    with pytest.raises(RuntimeError, match="missing live risk history"):
        asyncio.run(bot.run())


@pytest.mark.parametrize("fields", [{"capital_since": True}, {"capital_since": "2026-13-01"}, {"capital_since": "20261218"},
                                    {"capital_since": "", "profit_only": True}, {"min_signal_p": float("nan")},
                                    {"min_signal_p": 1.1}, {"min_signal_p": .1}])
def test_capital_bad_settings_fail_closed(fields):
    with pytest.raises(ValueError):
        lock.load_lock_config("config/lock15_live.toml", overrides={"risk": fields})


def test_no_repeat_daily_allowance_across_two_dates_and_peers():
    # A late slot ending at tomorrow's midnight still draws from the same capital.
    own = {**EMPTY, "realized_by_day": {DAY: 888, EPOCH: 1.25},
           "open": {f"btc-{T0}": [{"cost": 4.6, "fee": .05}]},
           "provisional": {f"btc-{T0}": 500}}
    b = day_budget.available(own, [], NEXT, EPOCH, 5, since=EPOCH)
    assert b.capital_realized == 1.25 and b.capital_reserved == pytest.approx(4.65)
    assert b.room == pytest.approx(1.6) and not b.overdrawn and b.reserved == 0
    assert day_budget.fit_buy(5, .93, b.room) == 0
    with pytest.raises(ValueError):
        day_budget.available({**own, "realized_by_day": {NEXT: 10}}, [], NEXT, EPOCH, 5, since=EPOCH)


def test_consumed_daily_earnings_and_prior_days_are_not_double_counted():
    x = {**EMPTY, "realized_by_day": {EPOCH: 3, NEXT: 2}}
    b = day_budget.available(x, [], NEXT, NEXT, 5, since=EPOCH)
    assert b.room == 7 and b.capital_realized == 5
    p = day_budget.available(x, [], NEXT, NEXT, 5, since=EPOCH, profit_only=True)
    assert p.room == 5 and not p.overdrawn
    assert day_budget.fit_buy(5, .99, p.room) == 0
    with pytest.raises(ValueError):
        day_budget.available(x, [], NEXT, NEXT, 5, profit_only=True)


def test_five_share_plan_preserves_room_after_one_loss_then_stops(account):
    base, peer, now = account
    now[0] += 86400
    bot = current(base, peer, legacy=False)
    k = try_current(bot)
    assert bot.broker.calls == [(k, 5)] and "budget_cut" not in bot.entries[k][0]
    assert dict(bot.j.events)["lock_entry"]["requested_shares"] == 5
    bot._settle(k, "Down")
    loss = -bot.day_pnl()
    assert 4.65 < loss < 4.70 and bot.can_enter() == (True, "")
    assert not bot.risk["killed_day"] and not bot.risk["peer_stop_day"]
    now[0] += 900
    bot = current(bot, peer, legacy=False)
    b = bot._budget(bot._risk_snapshot(), [peer], EPOCH)
    assert b.room == pytest.approx(10.70-loss) and b.capital_room == pytest.approx(40-loss)
    k = try_current(bot, start=T0+900)
    assert bot.broker.calls == [(k, 5)]
    bot._settle(k, "Down")
    assert bot.can_enter() == (False, "killed")
    assert bot._budget(bot._risk_snapshot(), [peer], EPOCH).room < 2
    try_current(bot, start=T0+1800)
    assert len(bot.broker.calls) == 1
    now[0] += 86400
    bot = current(bot, peer, legacy=False)
    assert bot.can_enter()[0]
    b = bot._budget(bot._risk_snapshot(), [peer], NEXT)
    assert b.room == 10.70 and b.capital_room == pytest.approx(40-2*loss)


@pytest.mark.parametrize("name,dur", [("lock15_early_live", 900), ("lock_1h_early_live", 3600),
                                      ("lock_4h_early_live", 14400), ("lock_1d_early_live",86400)])
def test_each_early_can_enter_without_a_previous_profit(account, name, dur):
    base, peer, now = account
    now[0] += 86400
    bot = current(base, peer, name, legacy=False)
    assert not bot.cfg.risk.profit_only
    ctx = {}
    assert bot._reserve_buy(f"sol-{T0+900-dur}", 5, .99, ctx) == 5
    assert ctx["capital_room"] == 40 and bot._budget(bot._risk_snapshot(), [peer], EPOCH).room == pytest.approx(5.39)


def test_shared_open_cap_spans_midnight_and_profitable_days(account):
    base, peer, now = account
    now[0] += 86400
    peer.write_text(json.dumps({**EMPTY, "realized_by_day": {EPOCH: 45},
                                "open": {f"sol-{T0}": [{"cost": 4.95, "fee": .004}]},
                                "unconfirmed": {f"xrp-{T0+86400-900}": 5.31}}))
    bot = current(base, peer, legacy=False)
    for d in [EPOCH, NEXT]:
        b = bot._budget(bot._risk_snapshot(), [peer], d)
        assert b.capital_reserved == pytest.approx(10.264)
        assert b.room == pytest.approx(.436) and not b.overdrawn
    assert bot._reserve_buy(f"btc-{T0+86400-900}", 5, .93, {}) == 0
    now[0] += 86400
    assert bot._reserve_buy(f"btc-{T0+86400}", 5, .93, {}) == 0
    assert not bot._unconfirmed


def test_shared_drawdown_tracks_combined_closes_and_never_grants_another_allowance(account, monkeypatch):
    from pmbot import ops
    base, peer, now = account
    now[0] += 7*86400
    bot = current(base, peer, legacy=False)
    # The combined closes are 7, 1, -8, -17, -25 and -29. No prior losses or
    # large pre-epoch gains can reset or increase the allowance.
    bot.risk["realized_by_day"] = {DAY: 900, EPOCH: 18, NEXT: -8, "2026-12-20": -9, "2026-12-21": -9}
    peer.write_text(json.dumps({**EMPTY, "realized_by_day": {
        DAY: -1000, EPOCH: -11, NEXT: 2, "2026-12-22": -8, "2026-12-23": -4}}))
    bot._save_state()
    for _ in range(2):
        bot = current(bot, peer, legacy=False)
        b = bot._budget(bot._risk_snapshot(), [peer], bot.today())
        assert b.capital_peak == 7 and b.capital_realized == -29 and b.capital_room == b.room == 4
        assert bot.can_enter()[0] and bot._reserve_buy(f"btc-{int(now[0])-860}", 5, .93, {}) == 0
        monkeypatch.setattr(ops, "load_toml", lambda cfg: {"risk": vars(bot.cfg.risk)})
        line = ops.shared_budget_line([{"config": "test"}])
        assert "−10.7$" in line and "−40$" in line and "запас 4.00$" in line and "+7.00$" in line
        now[0] += 86400


def test_cross_day_unconfirmed_occupies_risk_and_survives_restart(account):
    base, peer, now = account
    now[0] += 86400
    bot = current(base, peer, legacy=False)

    async def unknown(*args):
        raise TimeoutError

    bot.broker.buy = unknown
    k = try_current(bot)
    assert bot._unconfirmed == {k: 4.99}
    now[0] += 86400 * 9
    bot = current(bot, peer, legacy=False)
    assert bot._unconfirmed == {k: 4.99}
    b = bot._budget(bot._risk_snapshot(), [peer], bot.today())
    assert b.capital_room == pytest.approx(35.01) and b.room == pytest.approx(5.71)
    assert bot._reserve_buy(f"eth-{T0+86400*9}", 5, .99, {}) == 5
    assert bot._reserve_buy(f"sol-{T0+86400*9}", 5, .99, {}) == 0


def test_pending_peer_risk_over_limit_cancels_prepared_order(account):
    base, peer, now = account
    now[0] += 86400
    bot = current(base, peer, legacy=False)
    def change():
        peer.write_text(json.dumps({**EMPTY, "unconfirmed": {f"sol-{T0}": 5.31, f"eth-{T0}": 5.31}}))
    client = FakeSinglePost(change)
    use_single_post(bot, client)
    try_current(bot)
    assert client.prepared and not client.posted and not bot._unconfirmed
    assert dict(bot.j.events)["order_suppressed"]["reason"] == "day_budget"


@pytest.mark.parametrize("name", ["capital_limit", "peer_open_limit"])
@pytest.mark.parametrize("bad", [True, -1, float("nan"), float("inf"), "40"])
def test_invalid_risk_amount_is_never_an_off_switch(name, bad):
    with pytest.raises(ValueError, match=name):
        lock.load_lock_config("config/lock15_live.toml", overrides={"risk": {name: bad}})
    with pytest.raises(ValueError):
        day_budget.available(EMPTY, [], EPOCH, EPOCH, 10.70, **{name.replace("peer_", ""): bad}, since=EPOCH)


def test_stale_oracle_backlog_is_rechecked_between_preparation_and_post(account):
    bot, _, now = account
    client = FakeSinglePost(lambda: now.__setitem__(0, now[0] + .25))
    use_single_post(bot, client)
    w = Window("btc", START, "slug", "cond", "u", "d", START+900)
    bot.busy.add(KEY)
    sig = {"side": "U", "p": .98, "limit": .91, "ask": .90}
    ctx = dict(t_dec=lock.now_ms(), bn_age_ms=5, cl_age_ms=10, oracle_age_ms=3500)
    asyncio.run(bot._execute(w, sig, 5, ctx))
    assert len(client.prepared) == 1 and not client.posted
    assert not bot.entries and not bot.pending and not bot._unconfirmed and not bot.busy
    assert dict(bot.j.events)["order_suppressed"]["reason"] == "stale_before_send"


def test_trace_does_not_order_again(account):
    bot, now, px = setup_decision(account)
    client = SmallSinglePost(lambda: None)
    use_single_post(bot, client)

    async def run():
        await run_decision(bot)
        assert len(client.posted) == 1
        await asyncio.sleep(.85)
        events = dict(bot.j.events)
        assert events['quote_trace']['decision_ms'] == events['lock_entry']['decision_ms']
        assert len(events['quote_trace']['samples']) == 4
        assert len(client.posted) == 1

    asyncio.run(run())


def live_now(bot, peer, config="lock15_live", state=None, peers=None):
    """The live numbers of 19 Dec (reports/154) with local files only."""
    risk = {"state_file": state or bot.cfg.risk.state_file, "kill_file": bot.cfg.risk.kill_file,
            "peer_state_files": [str(p) for p in (peers or [peer])]}
    cfg = lock.load_lock_config(f"config/{config}.toml", overrides={"risk": risk})
    return lock.LockBot(cfg, bot.j, broker=Broker())


def test_19dec_fifteen_share_steps_entry_and_its_loss_keep_the_fleet_trading(account):
    """reports/154 (19 Dec, REAL MONEY, owners: "сделай 2 пункта по красоте и запусти", "если ты уверен ... делай"): with the live numbers
    a 15-share Ступени entry fits an empty day; its loss (-$14) stops neither the fleet (shared day 32) nor Ступени (personal 16); a
    10-share slow entry still fits after it, and so does the next full 15-share Ступени entry; that second loss ends Ступени's day
    (-$28 < -$16), not the fleet's (-$28 > -$32)."""
    base, peer, now = account
    now[0] += 86400
    bot = live_now(base, peer)
    r = bot.cfg.risk
    assert (r.max_request_shares, r.peer_loss_limit, r.peer_open_limit, r.capital_limit, r.daily_loss_limit) == (15, 32., 32., 40., 16.)
    k = try_current(bot)                                     # the signal asks 40: the ceiling sends 15
    assert bot.broker.calls == [(k, 15)] and "budget_cut" not in bot.entries[k][0]
    bot._settle(k, "Down")
    loss = -bot.day_pnl()
    assert 13.9 < loss < 14.1 and bot.can_enter() == (True, "")
    assert not bot.risk["killed_day"] and not bot.risk["peer_stop_day"]
    slow_state = Path(bot.cfg.risk.state_file).with_name("slow.json")
    slow_state.write_text(json.dumps({**EMPTY, "duration": 3600}))
    slow = live_now(bot, peer, "lock_1h_early_live", state=str(slow_state), peers=[bot.cfg.risk.state_file, peer])
    assert slow._reserve_buy(f"sol-{T0}", 10, .99, {}) == 10          # 32 - 14 = 18 left: a 10-share slow entry ($10.61) fits
    slow._unconfirmed.clear()
    slow._save_state()
    bot = live_now(bot, peer)
    k2 = try_current(bot, start=T0+900)
    assert bot.broker.calls == [(k2, 15)] and "budget_cut" not in bot.entries[k2][0]    # 32 - 14 = 18 >= $14.94: the full size
    bot._settle(k2, "Down")
    assert -32 < bot.day_pnl() < -16 and bot.can_enter() == (False, "killed")
    assert not bot.risk["peer_stop_day"] and "peer_stop" not in dict(bot.j.events)      # the rest of the fleet trades on
    assert not [e for e in bot.j.events if e[0].startswith("capital_stop")]
    # at the old $25 the same second entry would have been cut to what was left of it
    assert day_budget.fit_buy(15, .93, 25 - loss) < 15


def test_19dec_drawdown_stop_sends_one_message_for_the_fleet(account, tmp_path):
    """reports/154 (owner: the -$40 stop must not be silent): once the fleet's realized result is $40 below its best UTC close since
    18 Dec, so that even an empty book of positions leaves no room for 5 shares, the first unit journals `capital_stop` (one Telegram
    message) and creates a marker next to the state files; every other unit then journals `capital_stop_seen` (no message)."""
    from pmbot.bot import alerts
    base, peer, now = account
    now[0] += 4 * 86400                                                # 21 Dec 00:14 UTC
    own = Path(base.cfg.risk.state_file)
    own.write_text(json.dumps({**EMPTY, "realized_by_day": {"2026-12-18": 5., "2026-12-19": -36.}}))
    peer.write_text(json.dumps({**EMPTY, "realized_by_day": {"2026-12-20": -4.}}))
    bot = live_now(base, peer)
    key = f"btc-{START + 4 * 86400}"
    ctx = {}
    assert bot._reserve_buy(key, 15, .93, ctx) == 0 and ctx["capital_room"] == 0
    stops = [e for e in bot.j.events if e[0].startswith("capital_stop")]
    assert [e[0] for e in stops] == ["capital_stop"]
    rec = stops[0][1]
    assert rec["limit"] == 40 and rec["drawdown"] == 40 and rec["peak"] == 5 and rec["total"] == -35 and rec["since"] == "2026-12-18"
    assert (tmp_path / ".capital_stop-2026-12-18-40").exists()
    bot._reserve_buy(key, 15, .93, {})                                  # again: no second record from this process
    assert len([e for e in bot.j.events if e[0].startswith("capital_stop")]) == 1
    slow_state = tmp_path / "slow.json"
    slow_state.write_text(json.dumps({**EMPTY, "duration": 3600}))
    slow = live_now(bot, peer, "lock_1h_early_live", state=str(slow_state), peers=[own, peer])
    assert slow._reserve_buy(f"sol-{START + 4 * 86400}", 10, .99, {}) == 0
    assert [e[0] for e in bot.j.events if e[0].startswith("capital_stop")] == ["capital_stop", "capital_stop_seen"]
    text = notify.event_message("capital_stop", rec, unit="pmbot-lock-15-live", mode="live")
    assert "лимит просадки −40$" in text and "40.00$" in text and "ни в 00:00 UTC" in text and "2026-12-18" in text
    assert "capital_stop" in alerts.ALERT_TYPES and "capital_stop" in alerts.LIVE_ONLY
    assert "capital_stop_seen" not in alerts.ALERT_TYPES


def test_19dec_drawdown_alert_never_breaks_a_buy(account, monkeypatch):
    base, peer, now = account
    now[0] += 86400
    bot = live_now(base, peer)
    monkeypatch.setattr(lock.day_budget, "buy_reserve", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")), raising=True)
    bot._capital_alert(SimpleNamespace(capital_realized=-50., capital_peak=0.), .93)     # a fault is only logged
    assert not [e for e in bot.j.events if e[0].startswith("capital_stop")]
