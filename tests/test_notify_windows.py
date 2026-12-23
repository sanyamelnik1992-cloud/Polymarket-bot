"""Keep the actual length and size of a market in alerts and trade history."""
import pytest

from pmbot import notify, ops

K="btc-1797465600"  # 17 Dec, 00:00 UTC


@pytest.mark.parametrize("unit,text", [
    ("pmbot-lock-15-live", "00:00–00:15"),
    ("pmbot-lock-15-early-live", "00:00–00:15"),
    ("pmbot-lock-1h-early-live", "00:00–01:00"),
    ("pmbot-lock-4h-early-live", "00:00–04:00"),
    ("pmbot-lock-1d-early-live", "17.12 00:00–18.12 00:00"),
    ("pmbot-lock-99-live", "00:00–00:05"),
])
def test_window_lengths_also_hold_for_old_journals(unit,text):
    rec=dict(key=K,up=.49,down=40.4444,winner="Down",pnl=.123)
    msg=notify.event_message("settle",rec,unit=unit,mode="live")
    assert text in msg and "Up 0.49 · Down 40.4444" in msg
    assert text in notify.event_message("order_pending",{"key":K},unit=unit,mode="live")


def test_recorded_length_beats_config_and_trade_history_shows_both_modes(monkeypatch):
    monkeypatch.setattr(ops, "BOT_UNITS", ["pmbot-lock-15-live", "pmbot-lock-15-early"])
    monkeypatch.setattr(ops, "events_since", lambda *a: [dict(t=1,type="settle",key=K,up=0.79,down=0,
                          winner="Up",pnl=.01,duration=3600)])
    text=notify.format_trades()
    assert text.count("00:00–01:00")==2 and text.count("U0.79/D0")==2
    assert "💰 " in text.splitlines()[-2] and "🧪 " in text.splitlines()[-1]
