"""The process that tells a fall of the price at once (pmbot/bot/watch.py, reports/184)."""
import asyncio
import json
import os
import queue
import sys
import threading
import time

import pytest

import test_traps as t
import test_traps_updown as ud
from pmbot.bot import bookfeed as bf
from pmbot.bot import traps as tb
from pmbot.bot import watch as W
from test_traps import run, steps
from test_traps_updown import resting, settle

LINES = [.30, .24, .21]


def test_a_fall_is_told_once_for_every_line_and_a_flicker_is_not():
    told, wait = [], []
    f = W.Falls(LINES, lambda *a: told.append(a), lambda s, fn, k: wait.append((s, fn, k)))

    def later():
        while wait:
            s, fn, k = wait.pop(0)
            assert s == W.PATIENCE_S
            fn(k)
    f.on_best("a", .55, .60)                                    # the other side: 40 cents
    later()
    assert told == []
    f.on_best("a", .55, .75)                                    # 25 cents for the other side: under the first line
    f.on_best("a", .55, .60)                                    # ... for a moment
    later()
    assert told == []
    f.on_best("a", .55, .75)
    later()
    assert told == [("a", .55, .75)]
    f.on_best("a", .55, .74)                                    # still between the same lines
    later()
    assert len(told) == 1
    f.on_best("a", .55, .78)                                    # under the second one
    f.on_best("a", .55, .87)                                    # and the third one before anybody looked: once
    later()
    assert told[1:] == [("a", .55, .87)]
    f.on_best("a", .55, .69)                                    # back above the first line, down again: told again
    f.on_best("a", .55, .71)
    later()
    assert len(told) == 3
    f.on_best("a", .0, 1.0)                                     # the whole book is gone: both sides
    later()
    assert told[3:] == [("a", .0, 1.0)] * 2
    f.on_best("b", .70, .71)
    f.forget("b")
    later()
    assert len(told) == 5 and "b" not in f.top
    assert f.level(.30) == 0 and f.level(1 - .70) == 0 and f.level(.29) == 1                         # the line itself carries the bid


def test_a_fall_that_comes_with_a_trade_is_told_at_once():
    """26 Dec 2026, 12:12:20.789 UTC, Thai football: a taker takes the best bid of "draw at halftime" (80 cents), nobody is left above 21; 58 ms later 133 shares are sold down to our 20 cents: the bid was
    waiting for the end of its 50 ms of patience (reports/202)."""
    told, wait, now = [], [], [100.0]
    f = W.Falls(LINES, lambda *a: told.append(a), lambda s, fn, k: wait.append((s, fn, k)), mono=lambda: now[0])

    def later():
        while wait:
            s, fn, k = wait.pop(0)
            fn(k)
    f.on_best("a", .55, .60)
    f.on_trade("a")                                             # the trade first, as the exchange sends it
    now[0] += .011
    f.on_best("a", .20, .60)
    assert told == [("a", .20, .60)] and not wait and not f.due
    f.on_best("a", .55, .60)
    now[0] += W.HIT_S
    f.on_best("a", .20, .60)                                    # that trade is an old one: a flicker, until somebody trades again
    assert len(told) == 1 and len(wait) == 1
    now[0] += .02
    f.on_trade("b")                                             # in another market
    assert len(told) == 1
    f.on_trade("a")
    assert told[1:] == [("a", .20, .60)] and not f.due
    later()                                                     # the end of the patience tells nothing new
    assert len(told) == 2
    f.on_trade("a")                                             # trades without a fall
    f.on_best("a", .20, .61)
    assert len(told) == 2 and not wait
    f.on_best("a", .55, .60)
    f.on_best("a", .0, 1.0)                                     # both sides are empty: each is told
    assert told[2:] == [("a", .0, 1.0)] * 2
    f.forget("a")
    assert not f.hit.get("a") and f.hit["b"]


class Fake:
    """The stream of the exchange for follow(): what `script` does at its n-th reading."""
    ws, lag, lag_at = None, .02, 1e18

    def __init__(self, script):
        self.script, self.n, self.ids, self.stats, self.wants, self.on_best = script, 0, {}, {"messages": 7}, [], None

    def want(self, ids):
        self.ids = dict(ids)
        self.wants.append(self.ids)

    def age(self):
        return .1

    def read(self):
        self.n += 1
        self.script(self.n, self)

    def tend(self):
        pass


def test_the_process_follows_what_it_is_told_and_ends_with_the_bot():
    r, w = os.pipe()
    out, now = [], [100.0]

    def script(n, st):
        if n == 1:
            os.write(w, b"+ 0xa y1 n1\n+ 0xb y2 n2\n.\n- 0x")          # half a line: the rest comes later
        if n == 3:
            assert st.ids == {"0xa": ("y1", "n1"), "0xb": ("y2", "n2")}
            st.on_best("0xa", .10, .12)
            st.on_best("0xb", .10, .50)
        if n == 4:
            st.on_best("0xb", .50, .52)                                     # that one was a flicker
        if n == 12:
            assert out[-1] == "F 0xa 0.1 0.12\n"
            os.write(w, b"a\n.\n")
        if n == 16:
            assert st.ids == {"0xb": ("y2", "n2")}
            os.close(w)

    def sleep(s):
        now[0] += .02
    st = Fake(script)
    W.follow(LINES, r, out.append, stream=st, sleep=sleep, mono=lambda: now[0])
    os.close(r)
    assert st.on_trade is not None                              # the trades are wanted too
    assert out[0] == "H 0.10 0.020 0 7\n" and [x for x in out if x[0] == "F"] == ["F 0xa 0.1 0.12\n"] and st.n == 16


def change(cid, *xs):
    return json.dumps({"market": cid, "price_changes": [{"asset_id": t, "price": "0.5", "size": "3", "side": "BUY", "hash": "", "best_bid": b, "best_ask": a, "epoch": "e", "seq": 5} for t, b, a in xs],
                       "timestamp": "1798250675520", "event_type": "price_change"}, separators=(",", ":")).encode()


def test_the_prices_are_read_by_their_places():
    got = []
    A, B = "0x" + "a" * 64, "0x" + "b" * 64
    st = W.Stream(lambda *a: got.append(a))
    st.want({A: ("111", "222"), B: ("333", "444")})
    st.message(change(A, ("111", "0.23", "0.24"), ("222", "0.76", "0.77")))
    st.message(change(A, ("111", "0.23", "0.24"), ("222", "0.76", "0.77")))                             # nothing new
    st.message(change(B, ("444", "0.1", "0.2"), ("333", "0.8", "0.9")))                                 # the other order
    st.message(change(A, ("222", "0.99", "1"), ("111", "", "0.01")))                                    # nobody bids
    st.message(change(A, ("111", "0.0005", "0.0015")))
    st.message(change(A, ("222", "0.5", "0.6")))                                                        # not a word about our token
    st.message(change("0x" + "c" * 64, ("111", "0.5", "0.6")))                                          # not our market
    st.message(b"PONG")
    assert got == [(A, .23, .24), (B, .8, .9), (A, .0, .01), (A, .0005, .0015)] and not st.stats["parsed"]
    book = {"market": A, "asset_id": "111", "timestamp": "1", "event_type": "book", "bids": [{"price": "0.1", "size": "1"}, {"price": "0.4", "size": "1"}], "asks": [{"price": "0.6", "size": "1"}]}
    st.message(json.dumps([book, {**book, "asset_id": "222"}, {**book, "market": B, "asset_id": "333", "bids": [], "asks": []}]).encode())
    assert got[4:] == [(A, .4, .6), (B, 0.0, 1.0)]
    st.message(change(A, ("111", "0.0005", "0.0015")))                                                  # the same text as before the book: told again
    assert got[-1] == (A, .0005, .0015)
    st.message(b'{"event_type": "price_change", "market": "' + A.encode() + b'", "price_changes": [{"asset_id": "111", "best_bid": "0.3", "best_ask": "0.4"}]}')      # the exchange writes it another way: the parser
    assert got[-1] == (A, .3, .4) and st.stats["parsed"] == 1
    st.want({B: ("333", "444")})
    st.message(change(A, ("111", "0.9", "0.95")))
    assert len(got) == 8 and A.encode() not in st.last


def trade(cid, token):
    return json.dumps({"market": cid, "asset_id": token, "price": "0.8", "size": "99", "fee_rate_bps": "0", "side": "BUY", "timestamp": "1798287140847", "event_type": "last_trade_price", "transaction_hash": ""},
                      separators=(", ", ":")).encode()


def test_the_trades_of_both_tokens_are_heard_and_books_that_say_nothing_new_are_not_read(monkeypatch):
    got, hits = [], []
    A, B = "0x" + "a" * 64, "0x" + "b" * 64
    st = W.Stream(lambda *a: got.append(a), on_trade=hits.append)
    st.want({A: ("111", "222"), B: ("333", "444")})
    assert st.tokens(st.ids.values()) == ["111", "333", "222", "444"]                                   # the first ones first: the books come in this order
    st.message(trade(A, "111"))
    st.message(trade(B, "444"))
    st.message(trade("0x" + "c" * 64, "555"))                                                           # not our market
    st.message(b"[" + trade(A, "222") + b"]")
    assert hits == [A, B, A] and st.stats["trades"] == 3 and got == []

    def book(cid, token, n):
        return {"market": cid, "asset_id": token, "timestamp": "1", "event_type": "book", "bids": [{"price": "0.1", "size": "1"}] * n, "asks": [{"price": "0.6", "size": "1"}]}
    read, real = [], json.loads
    monkeypatch.setattr(W.json, "loads", lambda m: (read.append(len(m)), real(m))[1])
    one = lambda *x: json.dumps(x[0] if len(x) == 1 else list(x), separators=(",", ":")).encode()       # noqa: E731
    st.message(one(book(A, "222", 200), book(B, "444", 200)))                                           # a long list, second tokens only
    st.message(one(book(B, "444", 200)))
    assert not read and got == []
    st.message(one(book(B, "333", 200), book(A, "222", 200)))                                           # where the first ones end and the second ones begin
    st.message(one(book(A, "111", 200)))
    assert len(read) == 2 and got == [(B, .1, .6), (A, .1, .6)]
    st.message(one(book(A, "222", 2)))                                                                  # a short one is read and says nothing
    assert len(read) == 3 and len(got) == 2
    plain = W.Stream(lambda *a: got.append(a))                                                          # without patience nobody wants the trades
    plain.want({A: ("111", "222")})
    plain.message(trade(A, "111"))
    assert plain.tokens(plain.ids.values()) == ["111"] and not plain.stats["trades"]


def server(handler):
    """A real WebSocket server of the library on this computer."""
    from websockets.sync.server import serve
    s = serve(handler, "127.0.0.1", 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"ws://127.0.0.1:{s.socket.getsockname()[1]}/ws/market"


def reading(ws, n):
    out, t = [], time.monotonic() + 10
    while len(out) < n and time.monotonic() < t:
        out += ws.read()
        time.sleep(.002)
    return out


def test_a_connection_of_our_own():
    said = queue.Queue()
    big = "x" * 3_000_000

    def handler(ws):
        said.put(ws.recv())                                     # 300 kilobytes of token numbers
        ws.send("small")
        ws.send(["in ", "three ", "pieces"])
        ws.send("y" * 200)
        ws.send(big)
        said.put(ws.ping().wait(5))                             # a ping gets its pong
        for _ in range(3000):
            ws.send("z")
        said.put(ws.recv())
        ws.close()
    s, url = server(handler)
    try:
        ws = W.Line(url)
        ask = json.dumps({"assets_ids": [str(10 ** 76 + i) for i in range(4000)], "type": "market"})
        ws.send(ask)
        got = reading(ws, 4)
        assert said.get(timeout=5) == ask and got == [b"small", b"in three pieces", b"y" * 200, big.encode()]
        assert reading(ws, 3000) == [b"z"] * 3000 and said.get(timeout=5) is True
        ws.send("PING")
        assert said.get(timeout=5) == "PING"
        with pytest.raises(ConnectionError):
            for _ in range(500):
                ws.read()
                time.sleep(.01)
        ws.close()
        ws.close()
    finally:
        s.shutdown()
    with pytest.raises(OSError):
        W.Line(url, timeout=1)


def test_the_stream_asks_again_after_a_lost_connection_and_when_the_list_changes():
    now, lines = [1000.0], []

    class L:
        def __init__(self):
            if len(lines) == 1:
                lines.append(None)
                raise ConnectionError("refused")
            self.sent, self.inbox, self.closed = [], [], False
            lines.append(self)

        def send(self, x):
            self.sent.append(x if x == "PING" else json.loads(x))

        def read(self):
            x, self.inbox = self.inbox, []
            if x and isinstance(x[0], Exception):
                raise x[0]
            return x

        def close(self):
            self.closed = True
    got = []
    st = W.Stream(lambda *a: got.append(a), connect=L, mono=lambda: now[0], wall=lambda: 1798250676.0)
    A, B = "0x" + "a" * 64, "0x" + "b" * 64
    st.tend()
    assert not lines and st.age() == 0                          # nothing to follow: no connection
    st.want({A: ("1", "2")})
    assert st.age() > 1e5
    st.tend()
    assert lines[0].sent == [{"assets_ids": ["1"], "type": "market"}] and st.age() == 0
    lines[0].inbox = [change(A, ("1", "0.5", "0.6"))]
    st.read()
    assert got == [(A, .5, .6)] and st.lag == pytest.approx(.48, abs=.01)
    st.want({A: ("1", "2"), B: ("3", "4")})
    st.tend()
    assert len(lines[0].sent) == 1                              # not for every market apart: once a second
    now[0] += 1
    st.tend()
    st.want({B: ("3", "4")})
    now[0] += 1
    st.tend()
    assert lines[0].sent[1:] == [{"assets_ids": ["3"], "operation": "subscribe"}, {"assets_ids": ["1"], "operation": "unsubscribe"}]
    now[0] += 8
    st.tend()
    assert lines[0].sent[-1] == "PING"
    lines[0].inbox = [ConnectionError("closed")]
    st.read()
    st.read()
    assert st.ws is None and lines[0].closed and st.stats["lost"] == 1 and st.age() > 1e5
    st.tend()
    assert len(lines) == 1                                      # it waits a little
    now[0] += 5
    st.tend()
    assert lines[1] is None and st.stats["lost"] == 2
    now[0] += 10
    st.on_trade = lambda i: None                                # with the trades: both tokens
    st.tend()
    assert lines[2].sent == [{"assets_ids": ["3", "4"], "type": "market"}]
    st.want({A: ("1", "2")})
    now[0] += 1
    st.tend()
    assert lines[2].sent[1:] == [{"assets_ids": ["1", "2"], "operation": "subscribe"}, {"assets_ids": ["3", "4"], "operation": "unsubscribe"}]
    now[0] += W.SILENT_S + 1
    st.tend()
    assert st.ws is None and lines[2].closed                    # a connection that says nothing for so long is dead


FAKE = """import sys,os
print("env", len([k for k in os.environ if "KEY" in k or k == "SECRET"]), flush=True)
for l in sys.stdin:
    a = l.split()
    if a[0] == "+": print("F", a[1], "0.1", "0.2", flush=True); print("H 0.0 0.01 1 5", flush=True)
    if a[0] == "-": sys.exit(1)
"""


def test_the_bot_hears_the_process_and_starts_it_again(tmp_path, monkeypatch):
    p = tmp_path / "fake.py"
    p.write_text(FAKE)
    monkeypatch.setenv("SECRET", "x")
    monkeypatch.setenv("POLY_KEY", "x")

    async def go():
        got, words = [], []
        w = W.Watch(LINES, lambda *a: got.append(a), cmd=[sys.executable, str(p)])
        line = w.line
        w.line = lambda raw: (words.append(raw.split()), line(raw))
        w.want({"0xa": ("y", "n")})                             # before it runs
        assert not w.ok()
        real, naps = asyncio.sleep, []

        async def nap(s):
            naps.append(s)
            await real(min(s, .02))
        monkeypatch.setattr(W.asyncio, "sleep", nap)
        task = asyncio.create_task(w.run())

        async def until(f):
            for _ in range(500):
                if f():
                    return
                await real(.01)
            raise AssertionError("never")
        await until(lambda: got)
        await until(w.ok)
        assert got == [("0xa", .1, .2)] and words[0] == ["env", "0"]                                 # no key of the bot in there
        w.want({"0xa": ("y", "n")})                             # nothing new: nothing is said
        w.want({"0xb": ("y2", "n2")})                           # this one dies of it
        await until(lambda: w.stats["starts"] == 2 and len(got) > 1)
        assert got[-1][0] == "0xb" and 2.0 in naps
        await until(w.ok)
        w.mono = lambda t0=w.mono(): t0 + 100                   # and now it says nothing for a long time
        assert not w.ok()
        w.want({"0xb": ("y2", "n2")})
        assert w.stats["hung"] == 1
        await until(lambda: w.stats["starts"] == 3)
        w.stop = True
        await w.end()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert w.proc is None and w.report()["starts"] == 3
    run(go())


def test_the_real_process_starts_answers_and_ends(tmp_path):
    """python -m pmbot.bot.watch itself, with nothing to follow."""
    async def go():
        w = W.Watch(LINES, lambda *a: None)
        task = asyncio.create_task(w.run())
        for _ in range(1500):
            if w.beat[0] > 0:
                break
            await asyncio.sleep(.01)
        assert w.beat[1:4] == (0.0, 0.0, 0) and not w.ok()      # it is alive, but there is nothing it could hear
        p, w.stop = w.proc, True
        p.stdin.close()                                         # the bot is gone
        await asyncio.wait_for(p.wait(), 10)
        assert p.returncode == 0
        await asyncio.wait_for(task, 5)
    run(go())


def test_without_patience_the_first_word_counts(monkeypatch):
    """The short markets of coins: nobody holds a taker's order back there, 50 ms are half of what we have (reports/200)."""
    told = []
    f = W.Falls(LINES, lambda *a: told.append(a), None, 0)
    f.on_best("a", .55, .60)
    f.on_best("a", .55, .75)
    assert told == [("a", .55, .75)]
    f.on_best("a", .55, .76)
    assert len(told) == 1 and not f.due
    f.on_best("a", .55, .60)                                    # a flicker: told, and told again
    f.on_best("a", .55, .87)
    assert told[1:] == [("a", .55, .87)]
    f.on_best("a", .10, .87)                                    # both sides
    assert told[2:] == [("a", .10, .87)]

    out, now = [], [0.0]
    r, w = os.pipe()
    try:
        class St:
            ws, ids, lag, lag_at, stats, n, on_trade = None, {}, 0.0, -1e18, {"messages": 0}, 0, 1

            def read(self):
                self.n += 1
                if self.n == 3:
                    self.on_best("0xa", .10, .30)
                    os.close(w)

            def want(self, ids):
                self.ids = ids

            def tend(self):
                pass

            def age(self):
                return 0.0
        os.write(w, b"+ 0xa 1 2\n.\n")
        st = St()
        W.follow(LINES, r, out.append, stream=st, sleep=lambda s: None, mono=lambda: now[0], patience=0.0)
        assert st.on_trade is None                                                                   # nothing to be hurried: only the first tokens, as before
        assert [x for x in out if x[0] == "F"] == ["F 0xa 0.1 0.3\n"]                                # no time has passed on its clock
    finally:
        os.close(r)
    seen = []
    monkeypatch.setattr(W, "follow", lambda lines, *a, **kw: seen.append((lines, kw)))
    monkeypatch.setattr(W.sys, "stdin", t.types.SimpleNamespace(fileno=lambda: 0))
    W.main(["p0", "0.3", "0.24"])
    W.main(["0.3"])
    assert seen == [([.3, .24], {"patience": 0.0, "tape": None}), ([.3], {"patience": W.PATIENCE_S, "tape": None})]


def test_the_bot_of_the_short_markets_as_it_runs(tmp_path):
    c = tb.load_config(ud.LIVE, live_flag=True)
    c.state_file, c.kill_file, c.journal_dir = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j")
    b = tb.Traps(c, t.J(), broker=object.__new__(tb.PaperTraps), get=None)
    assert isinstance(b.feed, bf.PollFeed) and b.feed.every == .25 and not b.fast
    assert b.watch.cmd[-4:] == ["p0", "0.21", "0.24", "0.3"] and b.lines() == [.21, .24, .3]


# ------------------------------------------------------------------------------------------------ the bot
def slow(tmp_path, **kw):
    """The bot of the short markets with the feed and the patience of the one during games."""
    b, ck, cl, j = ud.make(tmp_path, **kw)
    b.c.poll_s, b.c.pull_s, b.c.watch, b.fast = .5, .6, True, False
    b.watch = W.Watch([d + b.c.gap - .02 for d, _ in b.rungs], b.on_fall)
    f = bf.PollFeed(b.on_best, .5, mono=lambda: ck.t)
    f.ids = {c: tuple(m["tok"]) for c, m in b.M.items()}
    f.set = f._set
    f.top = b.feed.top
    b.feed = f
    return b, ck, cl, j


def test_a_fall_pulls_the_bids_and_an_older_answer_does_not_bring_them_back(tmp_path):
    async def go():
        b, ck, cl, j = slow(tmp_path)
        cid = "0xhype-updown-5m-1"
        assert b.watch.cmd[-4:] == ["p0.05", "0.3", "0.24", "0.21"]
        await settle(b, ck)
        assert len(cl.open) == 6
        b.tell_watch(ck.t)
        assert b.watch.ids == {cid: tuple(b.M[cid]["tok"])}
        calls, real = [], cl.cancel_orders

        async def count(order_ids):
            calls.append(len(order_ids))
            return await real(order_ids=order_ids)
        cl.cancel_orders = count
        b.on_fall(cid, .24, .56)                                # Up at 24 cents carries the bids at 6 and 3 cents
        for _ in range(10):
            await asyncio.sleep(0)
        assert [x[:2] for x in resting(cl)] == [("d", .03), ("d", .06), ("d", .12), ("u", .03), ("u", .06)] and b.stats["fast_pulls"] == 1
        b.on_fall(cid, .10, .12)
        b.on_fall(cid, .05, .12)                                # told twice, pulled once, in one request
        for _ in range(10):
            await asyncio.sleep(0)
        assert {x[0] for x in resting(cl)} == {"d"} and calls == [1, 2] and b.feed.top[cid] == (.05, .12)
        b.feed._post = lambda tokens: {x: (.50, .52) for x in tokens}                                # an answer that was asked for before the fall
        b.feed.word[cid] = ck.t + 1
        await b.feed.round()
        assert b.feed.top[cid] == (.05, .12)
        ck.t += 2                                               # and one asked for after it: the price is back, so is the bid after its three quiet seconds
        await b.feed.round()
        assert b.feed.top[cid] == (.50, .52)
        await steps(b, 5)
        assert {x[0] for x in resting(cl)} == {"d"}
        await settle(b, ck, n=6)
        assert len(cl.open) == 6
        b.feed.want({})
        assert not b.feed.word
        ck.t += 61
        b.M.clear()
        b.tell_watch(ck.t)
        assert b.watch.ids == {}
    run(go())


def test_a_fall_while_the_order_is_on_its_way(tmp_path):
    async def go():
        b, ck, cl, j = slow(tmp_path)
        real, gate = cl.post_order, asyncio.Event()

        async def post(signed):
            r = await real(signed)
            await gate.wait()
            return r
        cl.post_order = post
        ck.t += 5
        b.step()
        ck.t += 4
        b.step()
        while not any(v["asset_id"][0] == "u" for v in cl.open.values()):
            await asyncio.sleep(.01)
        b.tell_watch(ck.t)
        assert list(b.watch.ids) == ["0xhype-updown-5m-1"]                                           # followed while the first order is still on its way
        b.on_fall("0xhype-updown-5m-1", .10, .12)
        assert b.stats["fast_pulls"] == 0
        gate.set()
        for _ in range(8):
            await steps(b, 5)                                   # no time passes: it does not wait its 0.6 seconds
        assert {x[0] for x in resting(cl)} == {"d"} and not any(x.busy for x in b.sides.values())
    run(go())


def test_the_markets_with_bids_first_then_the_best_of_the_list(tmp_path, monkeypatch):
    async def go():
        b, ck, cl, j = slow(tmp_path)
        cid = "0xhype-updown-5m-1"
        for i in range(5):
            b.M[f"m{i}"] = {**b.M[cid], "cid": f"m{i}"}
        b.order = [(f"m{i}", s, r) for i in range(5) for s in (0, 1) for r in (1, 2)] + [("gone", 0)]
        b.at_work = lambda: {"m4"}
        monkeypatch.setattr(tb, "WATCHED", 3)
        b.tell_watch(ck.t)
        assert list(b.watch.ids) == ["m4", "m0", "m1"]
        b.at_work = lambda: {"m1", "m2", "m3", "m4", cid}
        b.tell_watch(ck.t)
        assert set(b.watch.ids) == {"m1", "m2", "m3", "m4", cid}                                     # none with a bid is left out
        monkeypatch.setattr(tb, "WATCHED", 100)
        b.tell_watch(ck.t)
        assert set(b.watch.ids) == {"m0", "m1", "m2", "m3", "m4", cid}
    run(go())


def test_a_score_moves_many_markets_and_they_go_in_a_few_requests(tmp_path):
    async def go():
        b, ck, cl, j = slow(tmp_path, windows=tuple((0, 300) for _ in range(1)))
        ks, sent = [("c", 0, i) for i in range(120)], []

        async def pull(k):
            sent.append(len(k))
        b._pull, b._gone = pull, list(ks)
        b._pull_fallen()
        for _ in range(3):
            await asyncio.sleep(0)
        assert sent == [20] * 6 and b._gone == []
    run(go())


def test_only_the_bot_that_asks_the_prices_has_it(tmp_path):
    live = tb.load_config(os.path.join(t.ROOT, "config", "traps_ingame_live.toml"), live_flag=True)
    assert live.traps.watch and live.traps.poll_s and live.traps.pull_s
    text = open(os.path.join(t.ROOT, "config", "traps_wide_live.toml")).read()
    p = tmp_path / "x.toml"
    p.write_text(text.replace("[traps]", "[traps]\nwatch = true", 1))
    with pytest.raises(ValueError, match="watch"):
        tb.load_config(str(p), live_flag=True)
    assert json.dumps(W.Watch(LINES, None).report())                                                 # it goes into the journal


TELLS = """import os,sys,time
for l in sys.stdin:
    a = l.split()
    if a[0] == "+":
        print("H 0.0 0.01 1 5", flush=True)
        while not os.path.exists(sys.argv[1]): time.sleep(.01)
        print("F", a[1], "0.10", "0.12", flush=True)
"""


def test_the_whole_run_with_the_process_beside_it(tmp_path, monkeypatch):
    """Start, bids, a fall that only the process tells, the bids come back when the asked prices are still high, stop: nothing is left, neither a bid nor the process."""
    p = tmp_path / "tells.py"
    p.write_text(TELLS)
    monkeypatch.setattr(tb, "SETTLE_S", .2)
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 900))
    page = {"events": [t.game("nba-a-b", ("games", "nba"), start=iso, ms=[t.gm(1, start=iso.replace("T", " ").replace("Z", "+00"))])], "next_cursor": None}
    cfg = tb.load_config(os.path.join(t.ROOT, "config", "traps_ingame.toml"))
    c = cfg.traps
    c.poll_s, c.pull_s, c.watch, c.tags, c.universe_every_s, c.rungs = .1, .6, True, ["games"], 60.0, [[.12, 4.0], [.06, 10.0], [.03, 10.0]]
    cfg.state_file, cfg.kill_file, cfg.journal_dir = str(tmp_path / "s" / "risk.json"), str(tmp_path / "STOP"), str(tmp_path / "j")

    async def go():
        j = t.J()
        b = tb.Traps(cfg, j, broker=tb.PaperTraps(cfg.live, max_bids=100, per_token=3, journal=j, delay_s=0), get=lambda url, q=None: page)
        assert isinstance(b.feed, bf.PollFeed) and b.watch is not None
        b.watch.cmd = [sys.executable, str(p), str(tmp_path / "fall")]
        b.feed._post = lambda tokens: {x: (.50, .52) for x in tokens}
        task = asyncio.create_task(b.run())

        async def until(f, s=8):
            end = time.monotonic() + s
            while not f():
                assert time.monotonic() < end, (dict(b.stats), b.watch.report(), j.of("trap_error"))
                await asyncio.sleep(.005)
        await until(lambda: len(b.broker.orders) == 6)                                               # 12, 6 and 3 cents on both sides
        (tmp_path / "fall").write_text("now")
        await until(lambda: b.stats["fast_pulls"] == 3)                                              # Up at 10 cents
        await until(lambda: len(b.broker.orders) == 3 and {o.side for o in b.broker.orders.values()} == {"D"})
        await until(lambda: len(b.broker.orders) == 6)                                               # the prices asked after it say 50 cents: they are back
        assert b.watch.report()["falls"] == 1
        proc = b.watch.proc
        b._stop = True
        await asyncio.wait_for(task, 10)
        assert not b.broker.orders and b.watch.proc is None and proc.returncode is not None and not b.stats["step_error"]
        assert j.of("status")[-1]["watch"]["falls"] == 1
    run(go())


def test_what_the_process_hears_is_written_down_an_hour_a_file(tmp_path):
    A, B = "0x" + "a" * 64, "0x" + "b" * 64
    ck = {"wall": 1798290000.0, "mono": 0.0}                         # 26 Dec 2026, 13:00:00 UTC
    tape = W.Tape(str(tmp_path / "tape"), wall=lambda: ck["wall"], mono=lambda: ck["mono"])
    got = []
    st = W.Stream(lambda *a: got.append(a), connect=lambda: None, on_trade=lambda i: got.append(i))
    st.tape = tape
    st.want({A: ("111", "112"), B: ("222", "223")})
    st.message(change(A, ("111", "0.3", "0.4"), ("112", "0.6", "0.7")))
    st.message(change(A, ("111", "0.3", "0.4"), ("112", "0.6", "0.7")))      # nothing new at the top of the book
    st.message(change(B, ("222", "0.1", "0.2"), ("223", "0.8", "0.9")))
    st.message(trade(A, "112"))
    tape.flush()                                                     # the first second is not over
    f = tmp_path / "tape" / "2026122613.csv"
    assert not f.exists()
    ck["mono"] = 1.1
    tape.flush()
    rows = [x.split(",") for x in f.read_text().splitlines()]
    assert [r[0] for r in rows] == ["M", "Q", "M", "Q", "T"] and rows[0][2:] == ["1", A, "111", "112"]
    assert rows[1][1].isdigit() and rows[1][2:] == ["1798290000000", "1", "0.3", "0.4"] and rows[3][3:] == ["2", "0.1", "0.2"]
    assert rows[4] == ["T", "1798287140847", "1798290000000", "1", "1", "BUY", "0.8", "99"] and got[-1] == A
    ck.update(wall=1798293601.0, mono=3700.0)
    old = tmp_path / "tape" / "2026122200.csv"
    old.write_text("")
    os.utime(old, (1798293601 - 4 * 86400,) * 2)
    tape.flush()                                                     # the hour is over: the next words open a new file, and the markets get their numbers again
    st.message(change(A, ("111", "0.31", "0.4"), ("112", "0.6", "0.69")))
    ck["mono"] = 3702.0
    tape.flush()
    assert not old.exists() and (tmp_path / "tape" / "2026122614.csv").read_text().split("\n")[0].startswith("M,") and len(f.read_text().splitlines()) == 5


def test_a_tape_that_cannot_write_stops_and_the_falls_are_told(tmp_path):
    A = "0x" + "a" * 64
    (tmp_path / "x").write_text("a file, not a folder")
    ck = {"mono": 0.0}
    tape, got = W.Tape(str(tmp_path / "x"), mono=lambda: ck["mono"]), []
    st = W.Stream(lambda *a: got.append(a), connect=lambda: None)
    st.tape = tape
    st.want({A: ("111", "112")})
    st.message(change(A, ("111", "0.3", "0.4")))
    ck["mono"] = 2.0
    tape.flush()
    assert tape.off and not tape.out
    st.message(change(A, ("111", "0.2", "0.4")))
    tape.flush()
    assert not tape.out and [x[1] for x in got] == [.3, .2]


def test_only_the_bot_during_games_writes_down_what_it_hears(tmp_path):
    root = os.path.join(t.ROOT, "config")
    c = tb.load_config(os.path.join(root, "traps_ingame_live.toml"), live_flag=True)
    assert c.traps.tape == "data/watch-ingame"
    b = tb.Traps(c, t.J(), broker=tb.PaperTraps(c.live, journal=t.J(), clock=t.Clock()), clock=t.Clock(), get=None)
    assert b.watch.cmd[2:5] == ["pmbot.bot.watch", "tdata/watch-ingame", "p0.05"]
    for x in ("mid", "top", "updown"):
        assert not tb.load_config(os.path.join(root, f"traps_{x}_live.toml"), live_flag=True).traps.tape
    text = open(os.path.join(root, "traps_ingame_live.toml")).read()
    for bad in ("/etc/x", "data/../x", "../data", "data/"):
        p = tmp_path / "x.toml"
        p.write_text(text.replace('tape = "data/watch-ingame"', f'tape = "{bad}"'))
        with pytest.raises(ValueError, match="tape"):
            tb.load_config(str(p), live_flag=True)
