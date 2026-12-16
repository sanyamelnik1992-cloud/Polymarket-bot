"""The public v2 value of positions is separate from spendable collateral."""
import json

import pytest

from pmbot import ops
from scripts.wallet_balance import position_values


def test_v2_positions_follow_cursor_keep_filter_and_count_claim_once(tmp_path, monkeypatch):
    rows = [{"token_id": "a", "current_value": "2.50", "redeemable": False},
            {"token_id": "b", "current_value": 0.79, "redeemable": True}]
    def api(url, params):
        assert url.endswith("/v2/positions")
        assert params["user"] == "demo" and params["status"] == "OPEN"
        if not params.get("cursor"):
            return {"data": rows[:1], "pagination": {"has_more": True, "next_cursor": "page2"}}
        assert params["cursor"] == "page2"
        return {"data": rows, "pagination": {"has_more": False, "next_cursor": None}}

    result = position_values("demo", api)
    assert result == {"positions_value": 3.29, "redeemable_value": .79}
    wallet = tmp_path / "wallet.json"
    monkeypatch.setattr(ops, "WALLET_FILE", str(wallet))
    wallet.write_text(json.dumps(dict(t=12, usd=100, **result)))
    assert "100.00$ + позиции ≈ 3.29$, из них к погашению 0.79$" in ops.wallet_line()
    wallet.write_text(json.dumps(dict(t=13, usd=102, positions_error="KeyError")))
    assert "102.00$, оценка позиций недоступна" in ops.wallet_line()


@pytest.mark.parametrize("bad", [None, -1, "nan", "inf"])
def test_position_value_errors_are_not_silent_zero(bad):
    row = {"token_id": "1", "current_value": bad, "redeemable": False}
    with pytest.raises((TypeError, ValueError)):
        position_values("demo", lambda *a: {"data": [row], "pagination": {"has_more": False}})


@pytest.mark.parametrize("cursor", [None, "loop"])
def test_partial_balance_not_reported(cursor):
    with pytest.raises(ValueError):
        position_values("demo", lambda *a: {"data": [], "pagination": {"has_more": True, "next_cursor": cursor}})
