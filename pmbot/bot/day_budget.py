"""Conservative shared loss budget for live lock takers. No exchange calls."""
import json
import math
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from ..config import CRYPTO_FEE_RATE


def buy_reserve(shares, price):
    """Reserve a worst case for the BUY, not the SDK's estimate at the cap.

    FAK buys are specified in dollars. At a better fill, p * (1-p) times
    the number of shares may cost more than at the cap. The fee in dollars
    is at most the notional times the fee rate. Round up and allow a cent.
    """
    usd = round(shares * price, 2)
    return (math.ceil(usd * (1 + CRYPTO_FEE_RATE) * 100 - 1e-9) + 1) / 100


def fit_buy(want, price, room):
    """Never raise the intended share count or send a resized order below five shares."""
    if not (math.isfinite(room) and math.isfinite(want) and want > 0 and 0 < price <= 1):
        return 0
    if buy_reserve(want, price) <= room + 1e-9:
        return want
    lo, hi = 0, math.floor(want)
    while lo < hi:
        n = (lo + hi + 1) // 2
        if buy_reserve(n, price) <= room + 1e-9:
            lo = n
        else:
            hi = n - 1
    return lo if lo >= 5 else 0


@contextmanager
def reservation_lock(state_file):
    """All six configs share the same state directory. Never wait behind a slow peer."""
    import fcntl
    path = os.path.join(os.path.dirname(os.path.realpath(state_file)), ".lock-day-budget")
    with open(path, "a", encoding="utf-8") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("invalid dollar amount")
    return value


def _day(key, duration):
    if duration not in (300, 900, 3600, 14400, 86400):
        raise ValueError("unknown duration for open position")
    end = int(key.rsplit("-", 1)[1]) + duration
    return time.strftime("%Y-%m-%d", time.gmtime(end))


@dataclass(frozen=True)
class Budget:
    realized: float
    reserved: float
    room: float
    stopped: bool
    capital_realized: float = 0.0
    capital_reserved: float = 0.0
    overdrawn: bool = False
    capital_peak: float = 0.0
    capital_room: float = 0.0


def _contribution(state, day, since, today, closes, hold_all):
    """Never spend a provisional profit. Hold the cost until Gamma resolves.
    A delayed reply to a top-up counts separately from previous fills of that window.
    """
    pnl = _number(state["realized_by_day"].get(day, 0.0))
    total = []
    if since:
        for d, v in state["realized_by_day"].items():
            if date.fromisoformat(d).isoformat() != d or d > today:
                raise ValueError("invalid settlement date")
            if d >= since:
                total.append(_number(v))
                if d < today:
                    closes.setdefault(d, []).append(v)
    dur = state.get("duration")
    holds, outstanding = [], []

    def reserve(d, amount):
        if d == day:
            holds.append(amount)
        if hold_all or (since and d >= since):
            outstanding.append(amount)

    for k, fills in state["open"].items():
        if not isinstance(fills, list) or not fills:
            raise ValueError("invalid open position")
        d = _day(k, dur)
        cost = 0.0
        for entry in fills:
            amount, fee = _number(entry["cost"]), _number(entry["fee"])
            if fee < 0 or (amount < 0 and entry.get("sale") is not True):
                raise ValueError("invalid fill")
            cost += amount + fee
        reserve(d, max(0.0, cost))
    for k, reserved in state.get("unconfirmed", {}).items():
        if _number(reserved) <= 0:
            raise ValueError("invalid pending amount")
        reserve(_day(k, dur), reserved)
    return pnl, math.fsum(holds), math.fsum(total), math.fsum(outstanding)


def available(own, peers, day, today, limit, *, since="", profit_only=False, capital_limit=0., open_limit=0.):
    """Use freshly read atomic snapshots inside reservation_lock. Day is the UTC
    settlement day, which can differ from the day of purchase at midnight.
    """
    if profit_only and not since:
        raise ValueError("profit-only entries require a fixed start date")
    if _number(capital_limit) < 0 or _number(open_limit) < 0 or ((capital_limit or open_limit) and not since):
        raise ValueError("shared capital and open limits require a fixed start date and nonnegative amounts")
    if not isinstance(since, str) or (since and date.fromisoformat(since).isoformat() != since):
        raise ValueError("invalid start date")
    states = [own]
    for path in peers:
        with open(path, encoding="utf-8") as f:
            states.append(json.load(f))
    stopped = any(s.get("peer_stop_day") in (today, day) for s in states)
    closes = {}
    parts = [_contribution(s, day, since, today, closes, bool(open_limit)) for s in states]
    realized, reserved, total, outstanding = map(math.fsum, zip(*parts))
    room = _number(limit) + realized - reserved
    peak = capital_room = 0.
    if since:
        # Lock in the highest combined close of prior UTC settlement dates.
        # Sum peers BEFORE finding the peak. Intraday gains are not a new close.
        # Legacy profiles without a separate capital limit keep their fixed basis.
        if capital_limit:
            balance = 0.
            for d in sorted(closes):
                balance += math.fsum(closes[d])
                peak = max(peak, balance)
        stopped = stopped or today < since or day < since
        capital_room = (capital_limit or limit) + total - peak - outstanding
        room = min(room, capital_room)
        if profit_only:
            room = min(room, total - outstanding)
        if open_limit:
            # No rollover at midnight, even for earlier unresolved purchases.
            room = min(room, open_limit - outstanding)
    return Budget(realized, reserved, 0.0 if stopped else max(0.0, room), stopped,
                  total, outstanding, room < -1e-8, peak, max(0., capital_room))
