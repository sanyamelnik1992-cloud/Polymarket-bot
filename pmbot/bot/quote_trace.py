"""Read-only diagnostics for selected directional buys. No broker or network."""
import asyncio

from .state import now_ms


def watch(state, journal, window, side, decision_ms):
    """Take immutable copies on the feed loop. Defer sorting and logging until the last sample."""
    try:
        loop = asyncio.get_running_loop()
        token = window.token_up if side == 'U' else window.token_down
        key = window.key
        start = loop.time()
        offset = now_ms() - decision_ms
        records = []

        def capture(target):
            try:
                stamp = now_ms()
                row = dict(target_ms=target, elapsed_ms=stamp - decision_ms)
                records.append(row)
                book = state.books.get(token)
                if state.windows.get(key) is not window or not book or not book.last_rx:
                    row['missing'] = True
                else:
                    row.update(age_ms=stamp - book.last_rx, window_tick=window.tick,
                               bids=book.bids.copy(), asks=book.asks.copy())
                if target == 800:
                    for item in records:
                        for name in ('bids', 'asks'):
                            if name in item:
                                levels = item[name]
                                prices = sorted(levels, reverse=name == 'bids')[:5]
                                item[name] = [(p, levels[p]) for p in prices]
                    journal.log('quote_trace', key=key, side=side, decision_ms=decision_ms,
                                samples=records)
            except Exception:
                # A disappearing window or a closed journal cannot affect a live order.
                return

        capture(0)
        for target in (100, 300, 800):
            loop.call_at(start + (target - offset) / 1000, capture, target)
    except Exception:
        return
