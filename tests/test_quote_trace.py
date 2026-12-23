from types import SimpleNamespace

import pytest

from pmbot.bot import quote_trace
from pmbot.bot.state import Book, Window


@pytest.mark.parametrize("side", ["U", "D"])
def test_ladder_and_times(monkeypatch, side):
    pending, logs = [], []
    loop = SimpleNamespace(time=lambda: 100, call_at=lambda *a: pending.append(a))
    monkeypatch.setattr(quote_trace.asyncio, "get_running_loop", lambda: loop)
    clock = [1007]
    monkeypatch.setattr(quote_trace, "now_ms", lambda: clock[0])
    w = Window("btc", 1, "", "", "yes", "no", tick=.001)
    b = Book({.91: 4, .9: 5}, {i/100: i for i in range(99, 92, -1)}, 1004)
    st = SimpleNamespace(windows={w.key:w}, books={"yes" if side == "U" else "no": b})
    j = SimpleNamespace(log=lambda kind, **kw: logs.append((kind, kw)))
    quote_trace.watch(st, j, w, side, 1000)
    assert not logs
    assert [p[0] for p in pending] == pytest.approx([100.093, 100.293, 100.793])
    b.asks[.93] = 1
    for _, f, target in pending:
        clock[0] = 1002 + target
        if target == 300:
            b.clear()
        if target == 800:
            b.last_rx = 1801
            st.windows.clear()
        f(target)
    kind, data = logs[0]
    assert kind == "quote_trace" and data['decision_ms'] == 1000 and data['side'] == side
    a, b1, c, d = data['samples']
    assert a['asks'][0] == (.93, 93) and len(a['asks']) == 5 and a['bids'][0] == (.91, 4)
    assert a['age_ms'] == 3 and a['window_tick'] == .001
    assert b1['asks'][0] == (.93, 1) and b1['elapsed_ms'] == 102
    assert c['missing'] and d['missing']


def test_trace_is_optional():
    assert quote_trace.watch(None, None, None, 'D', 1) is None
