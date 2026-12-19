"""reports/133: the excess of a dollar-budget live FAK purchase is sold at once (execution.excess_sell).

The live FAK BUY spends shares x limit dollars at the resting asks, so a fill far below the cap (the market turned while the order
flew) buys more shares than planned: 12 Dec, 15m Ступени BTC, 158 shares at 0.23 instead of 40, -$38.36 instead of -$9.70
(reports/131). These tests cover the sale of that excess: the broker call (no SDK allowance recovery), the retry while the purchase
settles, the accounting as a negative entry, every stop condition, the configs and the Telegram text.
"""
import asyncio
import math
import os
import time
import types

import pytest

import pmbot.bot.lock as lockmod
from pmbot import notify
from pmbot.bot import alerts
from pmbot.bot.lock import LockBot, PaperTaker, load_lock_config
from pmbot.bot.state import Book, Window
from pmbot.fees import fee_per_share

ROOT = os.path.join(os.path.dirname(__file__), "..")
CFG = os.path.join(ROOT, "config")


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


class LiveEx:
    """Live-like broker: the FAK BUY is a dollar budget filled at `fill_px`; each sale answers from `sells`:
    ("reject", code) / ("fill", price, shares) / ("raise",)."""
    mode = "live"

    def __init__(self, fill_px, sells=(), bal=(0.0, True)):
        self.fill_px, self.sells, self.bal = fill_px, list(sells), bal
        self.sale_calls, self.balance_calls, self.last_reject = [], 0, ""

    async def buy(self, token, key, side, limit, shares):
        got = round(shares * limit, 2) / self.fill_px
        return self.fill_px, got, got * fee_per_share(self.fill_px)

    async def sell(self, token, key, side, floor, shares):
        self.sale_calls.append({"token": token, "floor": floor, "shares": shares})
        act = self.sells.pop(0) if self.sells else ("reject", "fak_not_filled")
        self.last_reject = ""
        if act[0] == "raise":
            raise TimeoutError("no reply")
        if act[0] == "reject":
            self.last_reject = act[1]
            return 0.0, 0.0, 0.0
        q = min(act[2], shares)
        return act[1], q, q * fee_per_share(act[1])

    async def balance_of(self, token):
        self.balance_calls += 1
        return self.bal


SIG = {"side": "D", "limit": 0.91, "ask": 0.91, "p": 0.95}


def _ctx():
    return {"rel": 870.0, "side": "D", "p": 0.95, "p_cl": 0.95, "dist_bp": 2.0, "spot_bp": 2.0, "mv1": 0.0, "mv3": 0.0, "n": 10,
            "m": 48, "sigma_bp": 0.3, "ask": 0.91, "ask_sz": 50.0, "limit": 0.91}


def _bot(tmp_path, broker, cfg="lock15_live.toml", excess=True, left_s=30, bids=None):
    # Reproduce the 40-share order of 12 Dec. The current 5-share ceiling
    # is exercised separately on this same reversal below.
    c = load_lock_config(os.path.join(CFG, cfg), overrides={
        "risk": {"state_file": str(tmp_path / "s.json"), "kill_file": str(tmp_path / "STOP"),
                 "max_request_shares": 0}, "execution": {"excess_sell": excess}})
    j = _J()
    bot = LockBot(c, j, broker=broker, tables=_Tab())
    start = int(time.time()) + left_s - 900
    w = Window(asset="btc", start=start, slug="s", condition_id="c", token_up="u", token_down="d", end=start + 900)
    bot.st.add_window(w)
    bot.st.books["d"] = Book(bids=dict(bids if bids is not None else {0.20: 500.0}), asks={0.23: 500.0})
    return bot, j, w


def _run(bot, w, shares=40):
    async def go():
        await bot._execute(w, dict(SIG), shares, _ctx())
        for _ in range(400):
            if bot.j.of("lock_excess_done") or not bot.j.of("lock_excess"):
                break
            await asyncio.sleep(0.005)
    asyncio.run(go())


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(lockmod, "EXCESS_RETRY_MS", 1)


def test_the_excess_is_sold_once_the_purchase_settles_and_counts_in_the_window(tmp_path):
    """12 Dec: 40 planned at 0.91 = $36.40, filled at 0.23 = 158.26 shares. The sale waits while the exchange says the shares
    are not in the wallet yet, then sells the 118 whole extra shares; the window keeps the planned 40 (+0.26)."""
    br = LiveEx(0.23, sells=[("reject", "not_enough_balance"), ("reject", "not_enough_balance"), ("fill", 0.15, 118)])
    bot, j, w = _bot(tmp_path, br)
    _run(bot, w)
    ex = j.of("lock_excess")[0]
    assert ex["planned"] == 40 and ex["got"] == pytest.approx(158.2609, abs=1e-3) and ex["extra"] == 118 and ex["price"] == 0.23
    assert [c["shares"] for c in br.sale_calls] == [118, 118, 118]
    assert br.sale_calls[0]["floor"] == 0.10            # min(fill 0.23, best bid 0.20) - 0.10
    assert br.balance_calls == 1                         # read once, journalled, never decides
    assert j.of("sale_balance")[0]["approved"] is True
    done = j.of("lock_excess_done")[0]
    assert done["why"] == "sold" and done["sold"] == 118 and done["price"] == 0.15 and done["left"] == 0 and done["tries"] == 3
    es = bot.entries[w.key]
    assert len(es) == 2 and es[1]["sale"] and es[1]["excess"] and es[1]["shares"] == -118 and es[1]["cost"] == pytest.approx(-17.7)
    assert bot.filled(w.key) == pytest.approx(40.2609, abs=1e-3)
    assert bot.stats["excess_sales"] == 1
    # the window lost: -(40.26 x 0.23 + the fees of both trades) instead of -(36.40 + fee)
    bot._settle(w.key, "Up")
    s = j.of("settle")[0]
    buy_fee, sale_fee = 158.2609 * fee_per_share(0.23), 118 * fee_per_share(0.15)
    assert s["pnl"] == pytest.approx(-(36.40 + buy_fee - 17.70 + sale_fee), abs=1e-3)
    r = j.of("lock_excess_result")[0]
    assert r["sold"] == 118 and r["hold_pnl"] == pytest.approx(-38.36, abs=0.01)      # the real loss of 12 Dec
    assert r["saved"] == pytest.approx(17.70 - sale_fee, abs=1e-3)                    # the sale's proceeds after its fee
    assert not j.of("lock_stop_result")


def test_a_won_window_keeps_the_planned_shares(tmp_path):
    br = LiveEx(0.23, sells=[("fill", 0.30, 118)])
    bot, j, w = _bot(tmp_path, br)
    _run(bot, w)
    bot._settle(w.key, "Down")
    s, r = j.of("settle")[0], j.of("lock_excess_result")[0]
    assert s["down"] == pytest.approx(40.2609, abs=1e-3)
    assert r["saved"] < 0                               # holding the lucky excess would have paid more: the price of the cap


def test_a_partial_sale_sells_the_rest_on_the_next_try(tmp_path):
    br = LiveEx(0.23, sells=[("fill", 0.18, 60.5), ("reject", "fak_not_filled"), ("fill", 0.14, 57.5)])
    bot, j, w = _bot(tmp_path, br)
    _run(bot, w)
    assert [c["shares"] for c in br.sale_calls] == [118, 57, 57]     # whole shares: 118 - 60.5 -> 57
    done = j.of("lock_excess_done")[0]
    assert done["why"] == "sold" and done["sold"] == pytest.approx(117.5) and done["left"] == 0
    assert len(j.of("lock_excess_sale")) == 2 and br.balance_calls == 0


@pytest.mark.parametrize("sells, why, calls", [
    ([("raise",)], "error", 1),                          # unknown outcome: never a second order
    ([("reject", "unknown")], "unknown", 1),             # any other refusal: stop
    ([("reject", "pending:delayed")], "pending:delayed", 1),
    ([("reject", "no_allowance")], "no_allowance", 1),   # the exchange's own text: no approval transaction is ever sent
])
def test_the_sale_stops_on_anything_but_settling_or_no_bid(tmp_path, sells, why, calls):
    br = LiveEx(0.23, sells=sells)
    bot, j, w = _bot(tmp_path, br)
    _run(bot, w)
    done = j.of("lock_excess_done")[0]
    assert done["why"] == why and done["sold"] == 0 and len(br.sale_calls) == calls
    assert bot.filled(w.key) == pytest.approx(158.2609, abs=1e-3)     # the position is as bought
    if why == "error":
        assert j.of("order_error")[0]["sale"] is True
    assert w.key not in bot.busy


def test_the_sale_gives_up_after_the_time_limit_and_before_the_end(tmp_path, monkeypatch):
    monkeypatch.setattr(lockmod, "EXCESS_MAX_S", 0.05)
    br = LiveEx(0.23, sells=[("reject", "not_enough_balance")] * 1000)
    bot, j, w = _bot(tmp_path, br)
    _run(bot, w)
    done = j.of("lock_excess_done")[0]
    assert done["why"] == "timeout" and done["last"] == "not_enough_balance" and done["sold"] == 0 and len(br.sale_calls) >= 2
    br2 = LiveEx(0.23, sells=[("fill", 0.15, 118)])
    bot2, j2, w2 = _bot(tmp_path / "end", br2, left_s=1)            # bought 1 s before the end: no order at all
    _run(bot2, w2)
    assert j2.of("lock_excess_done")[0]["why"] == "window_end" and not br2.sale_calls


def test_the_kill_file_blocks_the_sale(tmp_path):
    br = LiveEx(0.23, sells=[("fill", 0.15, 118)])
    bot, j, w = _bot(tmp_path, br)
    # STOP arrives while the buy is in flight. A pre-existing STOP suppresses the buy itself.
    buy = br.buy
    async def stop_during_buy(*args):
        (tmp_path / "STOP").write_text("")
        return await buy(*args)
    br.buy = stop_during_buy
    _run(bot, w)
    assert j.of("lock_excess_done")[0]["why"] == "kill_file" and not br.sale_calls


def test_no_sale_without_the_flag_in_paper_or_for_a_small_excess(tmp_path):
    for i, (br, excess) in enumerate(((LiveEx(0.23, sells=[("fill", 0.15, 118)]), False),     # flag off
                                      (LiveEx(0.85, sells=[("fill", 0.85, 2)]), True))):     # 42.8 shares: 2 extra
        bot, j, w = _bot(tmp_path / str(i), br, excess=excess)
        _run(bot, w)
        assert j.of("lock_entry") and not j.of("lock_excess") and not br.sale_calls
    bot, j, w = _bot(tmp_path / "paper", None)
    bot.broker = PaperTaker(bot.st, exec_ms=0)          # paper fills never exceed the order
    bot.st.books["d"].asks = {0.23: 500.0}
    _run(bot, w)
    assert j.of("lock_entry")[0]["shares"] == 40 and not j.of("lock_excess")


def test_floor_follows_the_book_and_never_goes_below_a_cent(tmp_path):
    bot, j, w = _bot(tmp_path, LiveEx(0.23))
    assert bot._excess_floor("d", 0.23) == 0.10
    bot.st.books["d"].bids = {0.60: 10.0}               # the market came back: the fill price is the reference
    assert bot._excess_floor("d", 0.23) == 0.13
    bot.st.books["d"].bids = {}
    assert bot._excess_floor("d", 0.05) == 0.01


def test_live_configs_sell_the_excess_and_their_twins_keep_the_rule():
    for name in ("lock15_live.toml", "lock15_early_live.toml", "lock_99_live.toml"):
        c = load_lock_config(os.path.join(CFG, name))
        assert c.execution.mode == "live" and c.execution.excess_sell, name
    for name in ("lock15_tier.toml", "lock15_early.toml", "lock_99.toml"):
        c = load_lock_config(os.path.join(CFG, name))
        assert c.execution.mode == "paper" and not c.execution.excess_sell, name


def test_live_broker_sells_without_the_sdk_allowance_recovery():
    """place_market_order would answer "allowance is not enough" with an on-chain approval: the sale signs and posts itself."""
    from pmbot.bot.live import TakerLiveBroker

    class _Rej(Exception):
        def __init__(self, msg, status):
            super().__init__(msg)
            self.status = status

    class C:
        def __init__(self, script):
            self.script, self.created, self.posted = list(script), [], 0

        async def create_market_order(self, **kw):
            self.created.append(kw)
            return object()

        async def post_order(self, signed):
            self.posted += 1
            r = self.script.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        async def place_market_order(self, **kw):
            raise AssertionError("the sale must not use place_market_order")

    def ok(making, taking, status="matched"):
        return types.SimpleNamespace(ok=True, making_amount=making, taking_amount=taking, order_id="0xabc", status=status)

    j = _J()
    c = C([ok("118", "17.7"), ok("17.7", "118"), _Rej("no orders found to match with FAK order", 400),
           _Rej("not enough balance / allowance", 400), _Rej("not enough balance / allowance: the allowance is not enough", 400),
           types.SimpleNamespace(ok=False, code="not_enough_balance", message="x"), ok("0", "0", status="delayed"),
           TimeoutError("no reply")])
    b = TakerLiveBroker(5.0, journal=j, client=c)
    r = asyncio.run(b.place_fak_sell("tok", "btc-1", "D", 0.13, 118.0))
    assert r["size"] == 118 and r["price"] == pytest.approx(0.15) and b.last_reject == ""
    assert c.created[0] == {"asset_id": "tok", "side": "SELL", "shares": "118", "min_price": "0.13", "order_type": "FAK"}
    r = asyncio.run(b.place_fak_sell("tok", "btc-1", "D", 0.13, 118.0))          # swapped fields are read back the right way
    assert r["size"] == 118 and r["price"] == pytest.approx(0.15) and j.of("sale_filled")[-1]["swapped"] is True
    for code in ("fak_not_filled", "not_enough_balance", "no_allowance", "not_enough_balance", "pending:delayed"):
        assert asyncio.run(b.place_fak_sell("tok", "btc-1", "D", 0.13, 118.0)) is None and b.last_reject == code
    with pytest.raises(TimeoutError):
        asyncio.run(b.place_fak_sell("tok", "btc-1", "D", 0.13, 118.0))
    assert j.of("sale_failed") and len(j.of("sale_rejected")) == 4 and j.of("sale_pending")
    assert not any(k in ("order_rejected", "order_failed") for k, _ in j.ev)    # a sale never raises the BUY alerts


def test_telegram_text_and_alert_lists():
    assert "lock_excess_done" in alerts.ALERT_TYPES and "lock_excess_done" in alerts.LIVE_ONLY
    rec = {"key": "btc-1797044400", "side": "D", "extra": 118, "sold": 118, "price": 0.15, "left": 0, "why": "sold",
           "last": "", "buy_price": 0.23, "mode": "live"}
    t = notify.event_message("lock_excess_done", rec, unit="pmbot-lock-15-live", mode="live")
    assert "✂️" in t and "118" in t and "0.15" in t and "0.23" in t and "💰" in t and "Не продано" not in t
    rec = {**rec, "sold": 0, "price": None, "left": 118, "why": "timeout", "last": "not_enough_balance"}
    t = notify.event_message("lock_excess_done", rec, unit="pmbot-lock-15-live", mode="live")
    assert "Не продано 118" in t and "блокчейне" in t


def test_run_report_shows_the_sold_excess(tmp_path):
    """runs/<unit>.txt (scripts/report_journal.py) lists the sold excess and what it did against holding."""
    import contextlib
    import importlib.util
    import io
    spec = importlib.util.spec_from_file_location("rj", os.path.join(ROOT, "scripts", "report_journal.py"))
    rj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rj)
    br = LiveEx(0.23, sells=[("reject", "not_enough_balance"), ("fill", 0.15, 118)])
    bot, j, w = _bot(tmp_path, br)
    _run(bot, w)
    bot._settle(w.key, "Up")
    ev = [{"type": k, **kw} for k, kw in j.ev]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rj.excess_report(ev)
    text = out.getvalue()
    assert "1 fills bought 118 shares more than planned" in text
    assert "extra 118 bought at 0.23, sold 118 at 0.15 (sold" in text and "settled: 1 windows" in text
    with contextlib.redirect_stdout(io.StringIO()) as quiet:
        rj.excess_report([{"type": "lock_entry", "key": "btc-1"}])
    assert quiet.getvalue() == ""

def test_stop_after_queueing_suppresses_buy_and_frees_reservation(tmp_path):
    br = LiveEx(0.23)
    bot, j, w = _bot(tmp_path, br)
    bot.busy.add(w.key)
    bot.pending[w.key] = 36.40
    (tmp_path / "STOP").touch()
    _run(bot, w)
    assert j.of("order_suppressed")[0]["reason"] == "kill_file"
    assert not bot.busy and not bot.pending and not bot.entries and not bot.stats["orders"]
    assert not j.of("fill") and not br.sale_calls


@pytest.mark.parametrize("cap", [5, 15])
def test_dec12_reversal_with_current_request_ceiling(tmp_path, cap):
    """The 12 Dec reversal (a 0.91 FAK filled at 0.23) under a request ceiling: 5 (the early sniper, L99; Ступени 17-19 Dec) and 15
    (Ступени since reports/154). The dollar budget of the capped order buys more shares, the whole extra ones are sold."""
    if cap == 15:
        assert load_lock_config(os.path.join(CFG, "lock15_live.toml")).risk.max_request_shares == cap
    budget = cap * 0.91
    extra = math.floor(budget / .23 - cap + 1e-9)                # 14 at 5, 44 at 15
    br = LiveEx(0.23, sells=[("fill", 0.15, extra)])
    bot, j, w = _bot(tmp_path, br)
    bot.cfg.risk.max_request_shares = cap
    _run(bot, w)
    ex = j.of("lock_excess")[0]
    assert ex["planned"] == cap and ex["extra"] == extra
    assert ex["got"] == pytest.approx(budget / .23, abs=.0001)
    assert [call["shares"] for call in br.sale_calls] == [extra]
    assert bot.entries[w.key][0]["cost"] == pytest.approx(budget)
    assert bot.open_cost() < cap
