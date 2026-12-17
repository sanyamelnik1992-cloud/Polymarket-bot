"""Conservative shared loss budget for live lock takers. No exchange calls."""
import json
import math
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass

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


def _contribution(state, day):
    """Never spend a provisional profit. Hold the cost until Gamma resolves.
    A delayed reply to a top-up counts separately from previous fills of that window.
    """
    pnl = _number(state["realized_by_day"].get(day, 0.0))
    dur = state.get("duration")
    holds = []
    for k, fills in state["open"].items():
        if not isinstance(fills, list) or not fills:
            raise ValueError("invalid open position")
        if _day(k, dur) != day:
            continue
        cost = 0.0
        for entry in fills:
            amount, fee = _number(entry["cost"]), _number(entry["fee"])
            if fee < 0 or (amount < 0 and entry.get("sale") is not True):
                raise ValueError("invalid fill")
            cost += amount + fee
        holds.append(max(0.0, cost))
    for k, reserved in state.get("unconfirmed", {}).items():
        if _number(reserved) <= 0:
            raise ValueError("invalid pending amount")
        if _day(k, dur) == day:
            holds.append(reserved)
    return pnl, math.fsum(holds)


def available(own, peers, day, today, limit):
    """Use freshly read atomic snapshots inside reservation_lock. Day is the UTC
    settlement day, which can differ from the day of purchase at midnight.
    """
    states = [own]
    for path in peers:
        with open(path, encoding="utf-8") as f:
            states.append(json.load(f))
    stopped = any(s.get("peer_stop_day") in (today, day) for s in states)
    parts = [_contribution(s, day) for s in states]
    realized = math.fsum(v for v, _ in parts)
    reserved = math.fsum(h for _, h in parts)
    return Budget(realized, reserved, 0.0 if stopped else max(0.0, _number(limit) + realized - reserved), stopped)
