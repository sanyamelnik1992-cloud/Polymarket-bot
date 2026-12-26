"""reports/157 (20 Dec, owner: "если мы улучшим время и нам поможет то давай сделаем"): Ступени (zone "close") decide at once on an
event instead of up to tick_ms (50 ms) later: a new Binance mid or a new Chainlink print of a coin whose closing minute can still
enter, or a new ask of the favoured side at or under the tier price. Only the moment of the decision changes, never the decision.
Why: the windows of the races Ступени lost since 16 Nov won 103 of 106 (better than its own first-order fills, 167 of 178)."""
import asyncio
import datetime as dt
import glob
import os
import sys
import time
from types import SimpleNamespace

import pytest

import pmbot.bot.lock as lockmod
from pmbot.bot import feeds
from pmbot.bot.lock import LockBot, close_wake_cap, load_lock_config
from pmbot.bot.state import Book, State, Window

ROOT = os.path.join(os.path.dirname(__file__), "..")
CFG = os.path.join(ROOT, "config")
STEPS = ("lock15_live.toml", "lock15_tier.toml", "lock15_alt.toml", "lock_1h_tier.toml")


class _J:
    def __init__(self):
        self.ev = []

    def log(self, kind, **kw):
        self.ev.append((kind, kw))

    def of(self, kind):
        return [kw for k, kw in self.ev if k == kind]


class _Tab:
    def surv(self, *a):
        return 0.5


def _bot(tmp_path, name="lock15_live.toml"):
    cfg = load_lock_config(os.path.join(CFG, name), overrides={
        "risk": {"state_file": str(tmp_path / f"{name}.json"), "kill_file": str(tmp_path / "STOP")}})
    mode = cfg.execution.mode
    return LockBot(cfg, _J(), broker=type("B", (), {"mode": mode})(), tables=_Tab())


def _closing_minute(bot, rel=250.0, mid=100.0):
    """One BTC window `rel` s into its closing five minutes (rel 240-299.5 = the closing minute), fresh feeds."""
    now = int(time.time() * 1000)
    start = int(now / 1000 - rel) - (bot.dur - 300)
    w = Window(asset="btc", start=start, slug="btc", condition_id="btc", token_up="u", token_down="d", end=start + bot.dur)
    bot.st.add_window(w)
    px = bot.st.prices["btc"]
    px.bn_hist.append((now - 5, mid))
    px.bn_last_rx = now - 5
    bot.st.feed_alive["binance"] = now
    bot.st.feed_alive["clob"]["btc"] = now
    bot.st.books["u"] = Book(bids={0.95: 10.0}, asks={0.97: 30.0})
    bot.st.books["d"] = Book(bids={0.02: 10.0}, asks={0.05: 30.0})
    return w, now


def _quiet_signal(bot, side="U", p=0.975, why="ask_too_high"):
    """The rule's verdict for the window: no signal, the favoured side and the model p (what decide() hands back)."""
    seen = []

    def fake(w, Tc, K, now, px, cl, bn_now, bn_at_last, **kw):
        seen.append(now)
        return None, {"rel": 250.0, "side": side, "p": p, "why": why, "ask": 0.97, "ask_sz": 30.0, "limit": 0.95}
    bot._directional_signal = fake
    return seen


def test_on_in_the_steps_family_only_and_refused_elsewhere():
    for name in STEPS:
        c = load_lock_config(os.path.join(CFG, name))
        assert c.lock.zone == "close" and c.lock.entry == "taker" and c.lock.close_react is True, name
        assert c.lock.tick_ms == 50, name                                   # the timer stays the fallback
    for path in sorted(glob.glob(os.path.join(CFG, "lock*.toml"))):
        if os.path.basename(path) in STEPS:
            continue
        try:
            c = load_lock_config(path)
        except ValueError:
            continue
        assert c.lock.close_react is False, path
    for name, over in (("lock15_early_live.toml", {}), ("lock_maker.toml", {})):
        with pytest.raises(ValueError, match="close_react"):
            load_lock_config(os.path.join(CFG, name), overrides={"lock": {"close_react": True, **over}})
    with pytest.raises(ValueError, match="close_react"):
        load_lock_config(os.path.join(CFG, "lock15_live.toml"), overrides={"lock": {"entry": "maker", "bn_agree": 0.0}})


def test_the_wake_hooks_exist_only_with_close_react(tmp_path):
    bot = _bot(tmp_path)
    assert bot.close_react and bot._wake is not None
    assert bot.st.on_tick == bot._on_tick and bot.st.on_book == bot._on_book and bot.st.on_cl == bot._on_cl
    for name in ("lock15_early_live.toml", "lock_99_live.toml", "lock_live.toml", "lock_tier.toml"):
        other = _bot(tmp_path, name)
        assert not other.close_react and other._wake is None, name
        assert other.st.on_tick is None and other.st.on_book is None and other.st.on_cl is None, name


@pytest.mark.parametrize("p,cap", [(0.995, 0.98), (0.99, 0.98), (0.975, 0.95), (0.97, 0.95), (0.955, 0.93), (0.95, 0.93),
                                   (0.94, 0.91), (0.93, 0.91), (0.929, None), (0.80, None)])
def test_the_cap_is_the_highest_ask_decide_buys(monkeypatch, p, cap):
    """The wake level of a side is exactly where decide() starts to buy: an ask at the cap is a signal, a tick above is not."""
    c = load_lock_config(os.path.join(CFG, "lock15_live.toml")).lock
    ctx = {"rel": 250.0, "side": "U", "p": p}
    assert close_wake_cap(c, ctx) == cap
    monkeypatch.setattr(lockmod, "decide_state", lambda *a, **k: ("U", p, dict(ctx)))
    args = (c, None, "btc", 0, 100.0, 0, {}, (100.0, 0, 0), 1e-4, 100.0, 100.0, 100.0, 100.0)
    if cap is None:
        assert lockmod.decide(*args, (0.905, 50.0), (0.05, 50.0))[0] is None
        return
    sig, _ = lockmod.decide(*args, (cap, 50.0), (0.05, 50.0))
    assert sig and sig["side"] == "U" and sig["limit"] == pytest.approx(cap)
    sig, why = lockmod.decide(*args, (round(cap + 0.01, 2), 50.0), (0.05, 50.0))
    assert sig is None and why["why"] == "ask_too_high"


def test_no_cap_without_a_side_or_a_probability():
    c = load_lock_config(os.path.join(CFG, "lock15_live.toml")).lock
    for ctx in ({"rel": 250.0}, {"rel": 250.0, "side": "U"}, {"side": "D", "p": None}, {"side": "X", "p": 0.99},
                {"side": "U", "p": True}):
        assert close_wake_cap(c, ctx) is None, ctx
    assert close_wake_cap(c, {"side": "D", "p": 0.995}) == 0.98


def test_a_pass_sets_the_levels_and_each_event_wakes_the_loop(tmp_path):
    bot = _bot(tmp_path)
    w, now = _closing_minute(bot)
    _quiet_signal(bot, side="U", p=0.975)
    asyncio.run(bot.decide_once(now))
    assert bot._caps == {"u": 0.95} and bot._hot == {"btc": 100.0}
    st = bot.j.of("lock_state")[-1]
    assert st["why"] == "ask_too_high" and st["wake"] == "timer"
    # a new ask of the favoured side: only at or under the tier price, never the other side
    for tok, price in (("u", 0.96), ("d", 0.05), ("u", 0.951)):
        bot._on_book(tok, price)
        assert not bot._wake.is_set(), (tok, price)
    bot._on_book("u", 0.95)
    assert bot._wake.is_set() and bot._wake_cause == "book"
    bot._wake.clear()
    bot._wake_cause = None
    # Binance: a size-only update (the same mid) changes nothing, a new mid wakes; a coin without an open closing minute never
    bot._on_tick("btc")
    assert not bot._wake.is_set()
    bot._on_tick("eth")
    assert not bot._wake.is_set()
    bot.st.prices["btc"].bn_hist.append((now + 10, 100.001))
    bot._on_tick("btc")
    assert bot._wake.is_set() and bot._wake_cause == "move"
    bot._wake.clear()
    bot._wake_cause = None
    # Chainlink: a new print of that coin wakes, of another coin not
    bot._on_cl("eth")
    assert not bot._wake.is_set()
    bot._on_cl("btc")
    assert bot._wake.is_set() and bot._wake_cause == "cl"


def test_no_levels_while_the_window_cannot_enter(tmp_path):
    bot = _bot(tmp_path)
    w, now = _closing_minute(bot)
    _quiet_signal(bot)
    bot.can_enter = lambda: (False, "killed")
    asyncio.run(bot.decide_once(now))
    assert bot._caps == {} and bot._hot == {}
    b2 = _bot(tmp_path / "b")
    w2, now2 = _closing_minute(b2)
    _quiet_signal(b2)
    b2.next_try[w2.key] = now2 + 600                   # the pause after a missed FAK (retry_ms): an event cannot buy now
    asyncio.run(b2.decide_once(now2))
    assert b2._caps == {} and b2._hot == {}
    b3 = _bot(tmp_path / "c")
    w3, now3 = _closing_minute(b3, rel=200.0)           # before the closing minute: nothing to watch
    _quiet_signal(b3)
    asyncio.run(b3.decide_once(now3))
    assert b3._caps == {} and b3._hot == {}
    b4 = _bot(tmp_path / "d")
    w4, now4 = _closing_minute(b4)
    _quiet_signal(b4, p=0.80, why="p")                  # not decided: Binance and Chainlink still wake it, no book level
    asyncio.run(b4.decide_once(now4))
    assert b4._caps == {} and b4._hot == {"btc": 100.0}


def test_the_decision_is_the_same_with_and_without_the_wakes(tmp_path):
    """The switch only moves the moment: the same inputs give the same lock_state records (apart from the wake field and the window's number: the two halves can begin in different seconds)."""
    out = []
    for i, react in enumerate((True, False)):
        cfg = load_lock_config(os.path.join(CFG, "lock15_live.toml"), overrides={
            "lock": {"close_react": react}, "risk": {"state_file": str(tmp_path / f"s{i}.json"), "kill_file": ""}})
        bot = LockBot(cfg, _J(), broker=type("B", (), {"mode": "live"})(), tables=_Tab())
        w, now = _closing_minute(bot)
        _quiet_signal(bot, p=0.975)
        asyncio.run(bot.decide_once(now))
        out.append([{k: v for k, v in kw.items() if k not in ("wake", "key")} for kw in bot.j.of("lock_state")])
    assert out[0] == out[1] and out[0]


def test_the_loop_runs_at_once_on_an_event_and_keeps_a_floor_between_passes(tmp_path):
    bot = _bot(tmp_path)
    seen = []

    async def fake_once(t):
        seen.append((time.time(), bot._cause))
        if len(seen) == 1:
            asyncio.get_running_loop().call_later(0.02, bot._set_wake, "book")
        elif len(seen) == 2:
            bot._set_wake("move")              # an event during the pass: the next one waits for the floor, not the timer
        elif len(seen) == 3:
            asyncio.get_running_loop().call_later(0.02, bot._set_wake, "cl")
        else:
            bot._stop = True
    bot.cfg.lock.tick_ms = 1000
    bot.decide_once = fake_once
    bot._update_sigma = lambda: None
    asyncio.run(asyncio.wait_for(bot.decide_loop(), 5))
    assert [c for _, c in seen] == ["timer", "book", "move", "cl"]
    assert seen[1][0] - seen[0][0] < 0.3 and seen[3][0] - seen[2][0] < 0.3      # not the 1 s timer
    assert seen[2][0] - seen[1][0] >= lockmod.CLOSE_MIN_GAP_S - 1e-3
    assert bot.stats["wake_book"] == 1 and bot.stats["wake_move"] == 1 and bot.stats["wake_cl"] == 1


def _update(ts, value="74200"):
    payload = SimpleNamespace(symbol="BTC/USD", value=value, source="chainlink",
                              timestamp=dt.datetime.fromtimestamp(ts / 1000, dt.timezone.utc))
    return SimpleNamespace(type="update", topic="prices.crypto", payload=payload)


def test_the_price_feed_reports_new_chainlink_prints_only(monkeypatch):
    state = State(["btc"])
    got = []
    state.on_cl = got.append
    events = iter([_update(10000), _update(10000), _update(9000), _update(11000)])
    received = []

    class Stream:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def __aiter__(self):
            for e in events:
                yield e
                received.append(1)

    async def subscribe(specs):
        return Stream()

    monkeypatch.setitem(sys.modules, "polymarket.streams", SimpleNamespace(CryptoPriceSpec=lambda **kw: SimpleNamespace(**kw)))
    times = iter(range(11000, 11010))
    monkeypatch.setattr(feeds, "now_ms", lambda: next(times))
    asyncio.run(feeds.polybolt_feed(state, alive=lambda: len(received) < 4, client=SimpleNamespace(subscribe=subscribe)))
    assert got == ["btc", "btc"]                          # 10000 and 11000; the repeat and the older print are not new


def test_a_failing_hook_never_breaks_the_price_feed(monkeypatch):
    state = State(["btc"])

    def boom(asset):
        raise RuntimeError("hook")
    state.on_cl = boom
    events = iter([_update(10000), _update(11000)])
    received = []

    class Stream:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def __aiter__(self):
            for e in events:
                yield e
                received.append(1)

    async def subscribe(specs):
        return Stream()

    monkeypatch.setitem(sys.modules, "polymarket.streams", SimpleNamespace(CryptoPriceSpec=lambda **kw: SimpleNamespace(**kw)))
    times = iter(range(11000, 11010))
    monkeypatch.setattr(feeds, "now_ms", lambda: next(times))
    asyncio.run(feeds.polybolt_feed(state, alive=lambda: len(received) < 2, client=SimpleNamespace(subscribe=subscribe)))
    assert state.prices["btc"].cl_last[1] == 11000        # both prints were stored
