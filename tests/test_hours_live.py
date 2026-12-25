"""The live order path of "Часовой порог" (lock.zone = "hour", reports/164 section 7; pmbot/bot/hours.py). Offline: a fake SDK client that only records
dictionaries, temporary state files, one fixed synthetic hour. PREPARED, not started: the owner's word comes first."""
import asyncio
import json
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from pmbot import notify, ops
from pmbot.bot import alerts, hours as H, lock
from pmbot.bot.state import Book
from test_hours import END, J, ROOT, START, decide, market, price

LIVE, PAPER = "config/hour_above_live.toml", "config/hour_above.toml"


class FakeClient:
    """Only builds dictionaries. Never signs or contacts a service."""

    def __init__(self, change=lambda: None, error=None, px=None, trades=()):
        self.change, self.error, self.px, self.trades = change, error, px, trades
        self.posted, self.prepared, self.asked, self.held, self.wallet = [], [], [], 0, "our wallet"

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
        return SimpleNamespace(ok=True, making_amount=f"{usd:.2f}", taking_amount=f"{usd / (self.px or float(order['max_price'])):.4f}", status="matched",
                               order_id="fake")

    async def get_balance_allowance(self, asset_type, token_id):
        assert asset_type == "CONDITIONAL"
        return SimpleNamespace(balance=self.held, allowances={})

    def list_account_trades(self, **kw):
        self.asked.append(kw)
        rows = self.trades() if callable(self.trades) else self.trades

        class Pages:
            async def iter_items(self):
                if isinstance(rows, Exception):
                    raise rows
                for t in rows:
                    yield t
        return Pages()


def trade(token, size, px, side="BUY", status="CONFIRMED", trader_side="TAKER"):
    return SimpleNamespace(asset_id=token, side=side, status=status, size=size, price=px, trader_side=trader_side)


@pytest.fixture
def clock(monkeypatch):
    now = [float(END - 1200)]
    monkeypatch.setattr(time, "time", lambda: now[0])
    monkeypatch.setattr(lock, "PEER_FUSE", True)       # the budget as on the server (conftest.py switches it off for the other bots' files)
    return now


def make(tmp_path, clock, client=None, **over):
    lk = over.pop("lock", {})
    risk = {"state_file": str(tmp_path / "own" / "risk.json"), "kill_file": str(tmp_path / "STOP"), "capital_since": "2026-12-11", **over}
    bot = H.HourBot(lock.load_lock_config(str(ROOT / LIVE), overrides={"risk": risk, "lock": lk}), J())
    assert isinstance(bot.broker, H.HourLiveTaker) and bot.broker.mode == "live"
    bot.broker.b.client = client or FakeClient()
    bot._check_history()                               # what run() does first: the state file and its marker
    for a in bot.cfg.lock.assets:
        price(bot, clock, 100.0, a)
    return bot


def state(bot):
    return json.loads(Path(bot.cfg.risk.state_file).read_text())


async def ladder(bot, clock, **kw):
    w = market(bot, 100.0, **{"yes": 0.40, **kw})
    await decide(bot, clock)
    return w


# ------------------------------------------------------------------------------------------------ config
def test_live_config_is_the_paper_rule_in_its_smallest_size():
    live, paper = lock.load_lock_config(str(ROOT / LIVE)), lock.load_lock_config(str(ROOT / PAPER))
    diff = {k for k in vars(live.lock) if getattr(live.lock, k) != getattr(paper.lock, k)}
    assert diff == {"shares", "max_entries_per_window", "a_min"} and live.lock.a_min * live.lock.shares >= lock.MIN_BUY_USD - 1e-9
    r = live.risk
    assert live.execution.mode == "live" and live.lock.shares == r.max_request_shares == 5 and live.lock.max_entries_per_window == 1
    assert r.max_open_usd == r.peer_open_limit == 12 and r.peer_loss_limit == 40 and r.capital_limit == 0 and r.daily_loss_limit == 15
    assert r.peer_budget == "enforce" and r.peer_state_files == [] and not live.execution.excess_sell


@pytest.mark.parametrize("over", [
    {"lock": {"shares": 6}, "risk": {"max_usd_per_entry": 6}}, {"lock": {"max_entries_per_window": 2}}, {"lock": {"fair_edge": 0.02}},
    {"lock": {"a_min": 0.20}}, {"lock": {"a_max": 0.85}}, {"risk": {"max_open_usd": 21}}, {"risk": {"max_request_shares": 0}},
    {"risk": {"max_request_shares": 6}}, {"risk": {"max_usd_per_entry": 6}}, {"risk": {"peer_budget": "off"}}, {"risk": {"capital_since": ""}},
    {"risk": {"peer_open_limit": 0}}, {"risk": {"peer_open_limit": 21}}, {"risk": {"peer_loss_limit": 41}}, {"risk": {"peer_loss_limit": 0}},
    {"risk": {"capital_limit": 41}}, {"risk": {"daily_loss_limit": 41}}, {"risk": {"hold_streak": 0}}, {"risk": {"peer_state_files": ["data/state/x.json"]}},
    {"risk": {"state_file": "data/state/hour_above_live.json"}}, {"lock": {"assets": ["btc", "sol"]}}, {"execution": {"excess_sell": True}}])
def test_live_caps(over):
    """Real money: anything outside the small first stage does not load."""
    with pytest.raises(ValueError):
        lock.load_lock_config(str(ROOT / LIVE), overrides=over)


# ------------------------------------------------------------------------------------------------ the order path
def test_order_payload_fee_and_reservation(tmp_path, clock):
    client = FakeClient(px=0.40)
    bot = make(tmp_path, clock, client)

    def reserved():
        assert state(bot)["unconfirmed"] and state(bot)["duration"] == 3600             # written before the order leaves
    client.change = reserved
    w = asyncio.run(ladder(bot, clock))
    assert len(client.posted) == 1
    o = client.posted[0]
    cap = float(o["max_price"])
    assert (o["asset_id"], o["side"], o["order_type"]) == (w.token_up, "BUY", "FAK") and 0.44 <= cap <= 0.47 and float(o["amount"]) == pytest.approx(5 * cap)
    e = bot.entries[w.key][0]
    assert e["price"] == 0.40 and e["shares"] == pytest.approx(5 * cap / 0.40, abs=1e-3) and e["cost"] == pytest.approx(5 * cap, abs=1e-3)
    assert e["fee"] == pytest.approx(e["shares"] * 0.01 * 0.4 * 0.6, abs=1e-5)           # the fee of these markets, not the 0.07 of the 15m ones
    assert not bot.pending and not bot._unconfirmed and not bot.busy and "unconfirmed" not in state(bot)
    entry = bot.j.all("lock_entry")[0]
    assert entry["verified_limit"] == cap and entry["budget_room"] == pytest.approx(12.0) and "risk_ms" in entry
    clock[0] += 60
    price(bot, clock, 100.0)
    asyncio.run(decide(bot, clock))
    assert len(client.posted) == 1                                                       # one order a market
    again = make(tmp_path, clock)
    assert again.entries == bot.entries and again._budget(again._risk_snapshot(), [], again.today()).room == pytest.approx(12 - e["cost"] - e["fee"])


@pytest.mark.parametrize("change,reason", [("price", "signal:limit"), ("ask_gone", "signal:no_ask"), ("ask_up", "signal:edge"), ("window", "signal:window_gone"),
                                           ("stale", "stale_before_send"), ("stop", "stopping"), ("same", None)])
def test_the_rule_is_asked_again_right_before_the_order_leaves(tmp_path, clock, change, reason):
    client = FakeClient(px=0.40)
    bot = make(tmp_path, clock, client)
    w = market(bot, 100.0, yes=0.40)

    def move():
        if change == "price":
            price(bot, clock, 99.98)                                                     # Yes is still cheap, but not at our cap any more
        elif change == "ask_gone":
            bot.st.books[w.token_up].asks.clear()
        elif change == "ask_up":
            bot.st.books[w.token_up] = Book(asks={0.50: 50.0}, bids={0.3: 5.0})
        elif change == "window":
            bot.st.drop_window(w.key)
        elif change == "stale":
            clock[0] += 5
        elif change == "stop":
            Path(bot.cfg.risk.kill_file).write_text("")
    client.change = move
    asyncio.run(decide(bot, clock))
    assert len(client.prepared) == 1 and not bot.busy and not bot.pending and not bot._unconfirmed
    if reason:
        assert not client.posted and not bot.entries and bot.j.all("order_suppressed")[0]["reason"] == reason and "unconfirmed" not in state(bot)
    else:
        assert len(client.posted) == 1 and w.key in bot.entries


def test_a_crumb_of_an_offer_does_not_use_up_the_only_order(tmp_path, clock):
    client = FakeClient(px=0.40)
    bot = make(tmp_path, clock, client)
    w = market(bot, 100.0, yes=0.40, size=2.0)
    bot.st.books[w.token_up].asks[0.60] = 500.0                                          # far above our cap
    asyncio.run(decide(bot, clock))
    assert not client.prepared and any(e["why"] == "thin" and e["depth"] == 2.0 for e in bot.j.all("lock_state"))
    bot.st.books[w.token_up].asks[0.42] = 3.0                                            # 2 + 3 shares within the cap
    asyncio.run(decide(bot, clock))
    assert len(client.posted) == 1 and w.key in bot.entries


def test_a_clean_miss_is_tried_again(tmp_path, clock):
    bot = make(tmp_path, clock)
    calls = []

    async def miss(token, key, side, limit, shares, *, before_post=None):
        assert before_post() is None
        calls.append(limit)
        return 0.0, 0.0, 0.0
    bot.broker.buy = miss
    w = asyncio.run(ladder(bot, clock))
    asyncio.run(decide(bot, clock))
    assert len(calls) == 1 and bot.next_try[w.key] == int(clock[0] * 1000) + 1000 and not bot._unconfirmed
    clock[0] += 1.5
    price(bot, clock, 100.0)
    asyncio.run(decide(bot, clock))
    assert len(calls) == 2


def test_the_open_limit_counts_every_market(tmp_path, clock):
    client = FakeClient(px=0.40)
    bot = make(tmp_path, clock, client)
    for i in range(8):
        market(bot, 100.0 + 0.001 * i, yes=0.40)
    asyncio.run(decide(bot, clock))
    clock[0] += 2
    price(bot, clock, 100.0)
    asyncio.run(decide(bot, clock))
    assert 4 <= len(bot.entries) <= 5 and bot.open_cost() <= 12 and sum(float(o["amount"]) for o in client.posted) <= 12


# ------------------------------------------------------------------------------------------------ an order without an answer
def unknown(tmp_path, clock, **kw):
    client = FakeClient(error=TimeoutError("reply lost"))
    bot = make(tmp_path, clock, client, **kw)
    w = asyncio.run(ladder(bot, clock))
    bot.meta[w.key] = {"token_yes": w.token_up, "token_no": w.token_down, "condition_id": "0xc", "end": END, "k": 100.0}
    assert len(client.posted) == 1 and not bot.entries and 2.2 < bot._unconfirmed[w.key] < 2.7 and bot.next_try[w.key] == float("inf")
    asyncio.run(decide(bot, clock))
    assert len(client.posted) == 1                                                       # never a second order in that market
    return bot, client, w


def test_unknown_answer_bought(tmp_path, clock):
    bot, client, w = unknown(tmp_path, clock)
    client.trades = lambda: [trade(w.token_up, 5.0, 0.41), trade(w.token_up, 99, 0.5, status="FAILED"), trade(w.token_up, 0.6, 0.40),
                             trade(w.token_up, 1, .4, side="SELL"), trade(w.token_up, 70, .4, trader_side="MAKER")]
    assert asyncio.run(bot._resolve_unknown(w.key)) is True
    assert client.asked == [{"asset_id": t, "market": "0xc", "maker_address": "our wallet"} for t in (w.token_up, w.token_down)]
    es = bot.entries[w.key]
    assert len(es) == 1 and es[0]["side"] == "U" and es[0]["shares"] == 5.6 and es[0]["cost"] == pytest.approx(5 * .41 + .6 * .4)
    assert not bot._unconfirmed and not bot.pending and state(bot)["open"][w.key] == es and "unconfirmed" not in state(bot)
    assert bot.j.all("unknown_resolved")[0]["bought"] == {"U": 5.6} and bot.j.all("fill")[0]["size"] == 5.6
    bot._provisional_close(w.key, 99.0)
    bot._settle(w.key, "Down")
    assert bot.day_pnl() == pytest.approx(-es[0]["cost"] - es[0]["fee"], abs=1e-4)
    asyncio.run(decide(bot, clock))
    assert len(client.posted) == 1


def test_unknown_answer_never_costs_more_than_its_budget(tmp_path, clock):
    """The list may give the price of the order instead of the prices it met: the dollars of the order are the ceiling."""
    bot, client, w = unknown(tmp_path, clock)
    room = bot._unconfirmed[w.key]
    client.trades = lambda: [trade(w.token_up, 11.0, 0.47)]
    asyncio.run(bot._resolve_unknown(w.key))
    assert bot.entries[w.key][0]["cost"] == pytest.approx(room) and bot.entries[w.key][0]["shares"] == 11.0


def test_unknown_answer_in_raw_units(tmp_path, clock):
    """The exchange's documentation shows sizes in millionths of a share, the old engine sent shares: both are read."""
    bot, client, w = unknown(tmp_path, clock)
    client.trades = lambda: [trade(w.token_up, "5610000", "0.41")]
    assert asyncio.run(bot._resolve_unknown(w.key)) is True and bot.entries[w.key][0]["shares"] == 5.61
    assert bot.entries[w.key][0]["cost"] == pytest.approx(5.61 * .41)


def test_an_empty_list_is_not_believed_while_the_wallet_holds_the_shares(tmp_path, clock):
    bot, client, w = unknown(tmp_path, clock)
    client.held = 5_610_000
    with pytest.raises(ValueError, match="does not show"):
        asyncio.run(bot._resolve_unknown(w.key, release=True))
    assert bot._unconfirmed and not bot.entries


def test_unknown_answer_nothing_bought(tmp_path, clock):
    bot, client, w = unknown(tmp_path, clock)
    assert asyncio.run(bot._resolve_unknown(w.key)) is False and bot._unconfirmed and state(bot)["unconfirmed"]      # once is not enough
    assert asyncio.run(bot._resolve_unknown(w.key, release=True)) is True
    assert not bot.entries and not bot._unconfirmed and not bot.pending and "unconfirmed" not in state(bot)
    assert bot._budget(bot._risk_snapshot(), [], bot.today()).room == pytest.approx(12.0)
    asyncio.run(decide(bot, clock))
    assert len(client.posted) == 1 and bot.next_try[w.key] == float("inf")


def test_a_restart_within_the_hour_does_not_buy_that_market_again(tmp_path, clock):
    bot, client, w = unknown(tmp_path, clock)
    again = make(tmp_path, clock, FakeClient(px=0.40))
    w2 = market(again, 100.0, yes=0.40)
    asyncio.run(decide(again, clock))
    assert w2.key == w.key and not again.entries and not again.broker.b.client.prepared and again._unconfirmed


@pytest.mark.parametrize("answers,looks,left", [
    (["error"] * 9, 3, True),                          # a list that cannot be read changes nothing
    (["", ""], 2, False),                              # nothing found, twice in a row: the money is free again
    (["error", "", "error", ""], 3, True),             # after 3 looks in the time of this test: still waiting for the second empty answer
    (["", "bought"], 2, False)])
def test_the_list_is_asked_until_it_is_clear(tmp_path, clock, monkeypatch, answers, looks, left):
    bot, client, w = unknown(tmp_path, clock)
    real, slept, said = asyncio.sleep, [], iter(answers)

    def rows():
        if len(client.asked) % 2 == 0:                                                   # the second token of the same look
            return []
        a = next(said)
        if a == "error":
            client.asked.append("failed")                                                # that look never asks for the second token
            raise RuntimeError("503")
        return [trade(w.token_up, 5.0, 0.42)] if a else []
    client.trades = rows

    async def fast(s):
        slept.append(s)
        clock[0] += s
        if len(slept) >= 6:
            bot._stop = True
        await real(0)
    monkeypatch.setattr(H.asyncio, "sleep", fast)
    asyncio.run(bot.unknown_loop())
    assert slept == [H.UNKNOWN_EVERY_S] * 6 and len(client.asked) == 2 * looks           # the first look 90 s after it was seen, then every 30 s
    assert bool(bot._unconfirmed) is left and len(bot.j.all("unknown_check_error")) == answers[:looks].count("error")
    assert bool(bot.entries) is ("bought" in answers) and len(client.posted) == 1


def test_unknown_answer_after_a_restart_and_the_end(tmp_path, clock, monkeypatch):
    """A restart loses the market's tokens: they come from Gamma again, and the late position is settled like any other."""
    bot, client, w = unknown(tmp_path, clock)
    clock[0] = END + 400
    again = make(tmp_path, clock, FakeClient(trades=lambda: [trade("1", 5.0, 0.42)]))
    assert again._unconfirmed == bot._unconfirmed and not again.pending and not again.meta
    ev = {"markets": [{"groupItemTitle": "100", "slug": "m", "conditionId": "0xc", "question": "Bitcoin above 100 on December 11, 12PM ET?",
                       "clobTokenIds": '["1","2"]', "outcomes": '["Yes","No"]', "outcomePrices": '["1","0"]', "acceptingOrders": False, "closed": True,
                       "endDate": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(END)), "feeSchedule": {"rate": 0.01}}]}
    asked = []
    monkeypatch.setattr(H, "fetch_event", lambda slug: asked.append(slug) or ev)
    assert asyncio.run(again._resolve_unknown(w.key)) is True
    assert asked == [H.hour_slug("btc", END)] and again.entries[w.key][0]["shares"] == 5.0 and not again._unconfirmed
    monkeypatch.setattr(H, "fetch_resolution_close", lambda a, e: 101.0)

    async def go():
        try:
            await asyncio.wait_for(again.settle_loop(), 0.3)
        except asyncio.TimeoutError:
            pass
    asyncio.run(go())
    assert not again.entries and again.j.all("settle")[0]["winner"] == "Up" and again.day_pnl() == pytest.approx(5 - 2.1 - 5 * 0.01 * 0.42 * 0.58, abs=1e-3)


# ------------------------------------------------------------------------------------------------ the money of the test
def lose(bot, w, clock, end):
    clock[0] = end + 70.0
    bot._provisional_close(w.key, 99.0)
    bot._settle(w.key, "Down")


def test_the_test_money_counts_from_the_start_and_runs_out_for_good(tmp_path, clock):
    """Wins raise what can be lost (no trailing stop); $40 below the start nothing is bought any more, neither the next day nor after a restart."""
    bot = make(tmp_path, clock)
    bot.risk["realized_by_day"] = {"2026-12-01": -500.0, "2026-12-11": 30.0}             # before capital_since: not this test's
    assert bot.can_enter() == (True, "")
    n, day, end, said = 0, 0, END, []
    while True:
        clock[0] = end - 1200.0
        bot = make(tmp_path, clock, FakeClient(px=0.40)) if day else bot                 # every day a restart
        bot.broker.b.client = FakeClient(px=0.40)
        for a in ("btc", "eth"):
            price(bot, clock, 100.0, a)
        ws = [market(bot, 100.0 + 0.001 * i, yes=0.40, end=end) for i in range(5)]
        asyncio.run(decide(bot, clock))
        got = [w for w in ws if w.key in bot.entries]
        if not got:
            break
        n += len(got)
        for w in got:
            lose(bot, w, clock, end)
        said += bot.j.all("capital_stop")
        end += 86400
        day += 1
        assert day < 30
    total = sum(v for d, v in bot.risk["realized_by_day"].items() if d >= "2026-12-11")
    assert -40 <= total < -38.8 and n > 20                                               # +30 first, then ~$70 of losses: 70 = 30 + 40
    assert bot.can_enter() == (False, "test_over") and not bot.j.all("capital_stop") and [e["basis"] for e in said] == ["start"]          # said once
    msg = notify.event_message("capital_stop", said[0], unit="pmbot-hour-above-live", mode="live")
    assert "деньги теста закончились" in msg and "потерял" in msg and "Остальных ботов это не касается" in msg and "capital_stop" in alerts.ALERT_TYPES


def test_day_stop_and_two_in_a_row(tmp_path, clock):
    bot = make(tmp_path, clock)
    bot.risk["realized_by_day"] = {bot.today(): -15.5}
    assert bot.can_enter() == (False, "killed") and not bot._stop                        # goes on at 00:00 UTC
    clock[0] += 86400
    assert bot.can_enter() == (True, "")
    bot.risk["realized_by_day"][bot.today()] = -15.5
    assert bot.can_enter() == (False, "killed") and bot._stop                            # the second day in a row: a human starts it
    assert make(tmp_path, clock).killed_for_good()


def test_a_lost_state_file_refuses_to_start(tmp_path, clock):
    bot = make(tmp_path, clock)
    Path(bot.cfg.risk.state_file).unlink()
    with pytest.raises(RuntimeError, match="missing live risk history"):
        make(tmp_path, clock)


def test_nothing_is_bought_before_the_first_day(tmp_path, clock):
    bot = make(tmp_path, clock, capital_since="2026-12-12")
    asyncio.run(ladder(bot, clock))
    assert not bot.entries and not bot.broker.b.client.prepared and bot.stats["skipped_risk"] == 1


# ------------------------------------------------------------------------------------------------ upkeep
def test_markets_need_a_known_fee(tmp_path, clock):
    bot = make(tmp_path, clock)
    ok = {"end": END, "fee_rate": 0.01}
    assert bot._tradable(ok) and not bot._tradable({**ok, "fee_rate": None}) and not bot._tradable({**ok, "fee_rate": 0.05})


def test_every_market_stays_in_the_clients_memory(tmp_path, clock, monkeypatch):
    bot = make(tmp_path, clock)
    clock[0] = END - 3000.0
    ws, calls, real = [market(bot, 100.0 + i, yes=0.5) for i in range(3)], [], asyncio.sleep

    async def warm(token):
        calls.append((token, clock[0]))
        return None if len(calls) == 1 else 40.0

    async def fast(s):
        clock[0] += s
        if clock[0] > END - 3000 + 1300:
            bot._stop = True
        await real(0)
    bot.broker.prewarm = warm
    monkeypatch.setattr(H.asyncio, "sleep", fast)
    asyncio.run(bot.prewarm_loop())
    times = {w.token_up: [round(t - (END - 3000)) for tok, t in calls if tok == w.token_up] for w in ws}
    first = calls[0][0]
    assert times.pop(first) == [0, 30, 631, 1232] and list(times.values()) == [[0, 601, 1202]] * 2       # a failed look-up is repeated after 30 s


def test_run_checks_the_history_and_waits_for_an_answer(tmp_path, monkeypatch):
    clock_ = [float(END - 1200)]
    monkeypatch.setattr(H, "HourLiveTaker", H.HourLiveTaker)
    bot = make(tmp_path, clock_)
    seen = []

    async def above_run(self):
        self.busy.add("k")
        seen.append(sorted(t.get_coro().__name__ for t in asyncio.all_tasks() if t.get_coro().__name__.endswith("_loop")))

        async def answer():
            await asyncio.sleep(0.25)
            self.risk["realized_by_day"]["2026-12-24"] = 1.0
            self.busy.discard("k")
        self._bg.add(asyncio.get_running_loop().create_task(answer()))
    monkeypatch.setattr(H.AboveBot, "run", above_run)
    asyncio.run(asyncio.wait_for(bot.run(), 5))
    assert seen == [["prewarm_loop", "unknown_loop", "warm_loop"]] and not bot.busy and state(bot)["realized_by_day"] == {"2026-12-24": 1.0}
    paper = H.HourBot(lock.load_lock_config(str(ROOT / PAPER), overrides={"risk": {"state_file": str(tmp_path / "p.json")}}), J())
    asyncio.run(asyncio.wait_for(paper.run(), 5))
    assert seen[1] == []                                                                 # the paper bot starts none of them


def test_the_start_asks_nothing_about_the_second_contract(tmp_path, clock, monkeypatch):
    bot = make(tmp_path, clock)

    async def start(self):
        return True
    monkeypatch.setattr(lock.LiveTaker, "start", start)
    monkeypatch.setattr(H.DailyLiveTaker, "neg_risk_allowed", lambda self: 1 / 0)
    assert asyncio.run(bot.broker.start()) is True


# ------------------------------------------------------------------------------------------------ wiring
def test_the_unit_is_installed_but_not_started():
    u = "pmbot-hour-above-live"
    text, inst = (ROOT / "deploy" / f"{u}.service").read_text(), (ROOT / "deploy" / "install_units.sh").read_text()
    assert f"--config {LIVE} --live" in text and "Nice=" not in text
    assert u in ops.BOT_UNITS and notify.BOTS[u][1] == "Часовой порог"
    for f in ("install_units.sh", "autoupdate.sh"):
        assert re.search(rf"(?m)^ *for u in pmbot-5m .* {u} ", (ROOT / "deploy" / f).read_text()), f
    for name in ("START_ONCE", "AUTOSTART", "RESUME_ONCE", "RETIRED", "PAUSED"):
        got = re.search(rf'(?m)^{name}="([^"]*)"', inst)
        assert not got or u not in [e.split("@")[0] for e in got.group(1).split()], name
    text = notify.limits(u)
    assert "5 акций" in text and "в рынке до 12$" in text and "−40$" in text and "−$15" in text
    m = notify.event_message("peer_stop", dict(limit=40, wallet_day=-39.0), unit=u, mode="live")
    assert "Остальных ботов это не касается" in m and "Живые боты вместе" not in m


def test_status_line_of_the_test_money(tmp_path, clock, monkeypatch):
    bot = make(tmp_path, clock, FakeClient(px=0.40))
    asyncio.run(ladder(bot, clock))
    from dataclasses import asdict
    monkeypatch.setattr(ops, "load_toml", lambda p: {"lock": asdict(bot.cfg.lock), "risk": asdict(bot.cfg.risk), "execution": {"mode": "live"}})
    s = {"config": "x"}
    line = ops.own_budget_line(s)
    assert "итог +0.00$" in line and "из 12$" in line and "до остановки теста 40.00$" in line and ops.shared_budget_line([s]) == ""
    bot.risk["realized_by_day"] = {bot.today(): 20.0}
    bot._save_state()
    assert "до остановки теста 60.00$" in ops.own_budget_line(s)
    bot.risk["realized_by_day"] = {bot.today(): -39.2}
    bot._save_state()
    assert "тест остановлен по потерям" in ops.own_budget_line(s)


def test_an_answer_that_never_gets_clear_is_not_asked_for_every_30_seconds(tmp_path, clock, monkeypatch):
    bot, client, w = unknown(tmp_path, clock)
    client.trades, real, t0 = RuntimeError("503"), asyncio.sleep, clock[0]

    async def fast(s):
        clock[0] += s
        if clock[0] > t0 + 3 * 3600:
            bot._stop = True
        await real(0)
    monkeypatch.setattr(H.asyncio, "sleep", fast)
    asyncio.run(bot.unknown_loop())
    n = len(bot.j.all("unknown_check_error"))
    assert 118 + 11 <= n <= 118 + 13 and bot._unconfirmed                                # an hour of looks every 30 s, then every 10 min
