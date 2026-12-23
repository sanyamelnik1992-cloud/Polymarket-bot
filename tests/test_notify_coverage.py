"""Telegram income report from final live settlements only. No wallet or network access."""
import pytest

from pmbot import notify, ops

START = 1797552000
BTC = f"btc-{START}"
STEPS = "pmbot-lock-15-live"
EARLY = "pmbot-lock-15-early-live"
PAPER = "pmbot-lock-15-early"


def row(key=BTC, pnl=0.8, estimate=1., duration=900):
    return dict(type="settle", key=key, pnl=pnl, market_pnl=estimate, duration=duration, winner="Up")


def test_sum_same_market_before_counting_wins_different_expiries_stay_separate():
    closed = [(STEPS, row(estimate=-4.9)), (EARLY, row(estimate=1.9)),
              ("pmbot-lock-1h-early-live", row(estimate=4.5, duration=3600)), (STEPS, row("sol-5", estimate=0.))]
    s = notify._live_coverage(closed)
    assert s["market"] and (s["wins"], s["losses"], s["flat"]) == (1, 1, 1)
    assert s["plus"] == 4.5 and s["minus"] == 3. and s["ratio"] == 1.5
    assert s["net"] == 1.5


def test_same_key_without_recorded_duration_uses_actual_units(monkeypatch):
    monkeypatch.setattr(ops, "unit_config", lambda unit: unit)
    monkeypatch.setattr(ops, "load_toml", lambda path: {"lock": {"duration": 900 if path == STEPS else 3600}})
    s = notify._live_coverage([(STEPS, row(estimate=-2., duration=None)), ("other", row(duration=None))])
    assert s["plus"] == 1. and s["minus"] == 2. and s["ratio"] == .5


@pytest.mark.parametrize("missing", [None, float('nan'), float('inf'), "0.99", True])
def test_use_same_protective_basis_for_whole_period_if_rate_missing(missing):
    closed = [(STEPS, row(estimate=missing, pnl=-2.)), (EARLY, row("eth-1", pnl=1., estimate=10.))]
    s = notify._live_coverage(closed)
    assert not s["market"] and s["net"] == -1. and s["ratio"] == .5


def test_missing_net_cannot_silently_hide_a_loss():
    assert notify._live_coverage([]) is None
    assert notify._live_coverage([(STEPS, row(estimate=None, pnl=None)), (EARLY, row("eth-1"))]) is None


def test_tiny_entries_and_zero_losses():
    closed = [(STEPS, row(estimate=.049505)), (EARLY, row("eth-1", estimate=.000001))]
    s = notify._live_coverage(closed)
    assert s["wins"] == 2 and s["losses"] == 0 and s["ratio"] is None
    assert s["net"] == pytest.approx(.049506)
    assert "убытков пока нет" in notify._coverage_text(s, "Проба")
    only_loss = notify._live_coverage([(STEPS, row(estimate=-.0001))])
    assert only_loss["ratio"] == 0 and "−0.0001$" in notify._coverage_text(only_loss, "Проба")


def test_trades_uses_full_period_and_filters_paper_before_last_ten(monkeypatch):
    monkeypatch.setattr(notify.time, "time", lambda: START + 3600)
    monkeypatch.setattr(ops, "BOT_UNITS", [STEPS, EARLY, PAPER])
    monkeypatch.setattr(ops, "bot_paths", lambda u: (u, "", "paper" if u == PAPER else "live"))
    events = {STEPS: [dict(row("btc-1797465600", estimate=-4), t=START-5)],
              EARLY: [dict(row(estimate=2), t=START)],
              PAPER: [dict(row(f"test-{i}", pnl=19., estimate=500.), t=START+30+i) for i in range(15)]}
    calls = []

    def read(unit, since, kind):
        calls.append((unit, since, kind))
        return events[unit]

    monkeypatch.setattr(ops, "events_since", read)
    s = notify.format_trades()
    assert s.count("U0") == 0 and s.count("+19.00$") == 10
    assert "72 ч" in s and "Сегодня" in s and "0.50$ на 1$ потерь" in s
    assert "+2.00$" in s and "−4.00$" in s and "−2.00$" in s and "убытков пока нет" in s
    assert "500.00$" not in s and "по ставкам рынков" in s
    assert s.count("<b>") == s.count("</b>") and len(s) < 3800
    assert calls == [(u, START + 3600 - 3*86400, "settle") for u in ops.BOT_UNITS]


def test_no_paper_or_empty_history_reported_as_live(monkeypatch):
    monkeypatch.setattr(ops, "BOT_UNITS", [PAPER])
    monkeypatch.setattr(ops, "bot_paths", lambda u: (u, "", "paper"))
    monkeypatch.setattr(ops, "events_since", lambda *a: [dict(row(), t=START)])
    assert "72 ч" not in notify.format_trades()
    monkeypatch.setattr(ops, "events_since", lambda *a: [])
    assert notify.format_trades() == "сделок пока нет"
