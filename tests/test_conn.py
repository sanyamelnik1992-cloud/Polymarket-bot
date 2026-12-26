"""The exchange ends a connection after 10 000 requests: the orders move to a new one in time (pmbot/bot/conn.py), and a line that breaks for a moment is no message to the phone (pmbot/bot/alerts.py)."""
import asyncio
import types

import h2.config
import h2.connection
import h2.events
import httpx
import pytest

from pmbot.bot import conn
from pmbot.bot.alerts import TelegramAlerts
from pmbot.bot.conn import FreshTransport, keep_fresh

LIVE = "config/traps_ingame_live.toml"


class Exchange:
    """An HTTP/2 server (no TLS) that ends every connection after `most` requests, the last ones unanswered, as the exchange does."""

    def __init__(self, most):
        self.most, self.per, self.server = most, [], None      # per: requests of each connection

    async def __aenter__(self):
        self.server = await asyncio.start_server(self.talk, "127.0.0.1", 0)
        self.url = f"http://127.0.0.1:{self.server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *a):
        self.server.close()

    async def talk(self, r, w):
        c, i, over = h2.connection.H2Connection(h2.config.H2Configuration(client_side=False, header_encoding="utf-8")), len(self.per), []
        self.per.append(0)
        c.initiate_connection()
        w.write(c.data_to_send())

        async def answer(sid, wait):
            await asyncio.sleep(wait)
            if not over:
                c.send_headers(sid, [(":status", "200"), ("content-length", "2")])
                c.send_data(sid, b"ok", end_stream=True)
                w.write(c.data_to_send())
        jobs = []
        try:
            while data := await r.read(65536):
                for e in c.receive_data(data):
                    if isinstance(e, h2.events.RequestReceived) and not over:
                        self.per[i] += 1
                        if self.per[i] >= self.most:
                            over.append(1)
                            c.close_connection(last_stream_id=e.stream_id)
                        else:
                            jobs.append(asyncio.create_task(answer(e.stream_id, .25 if dict(e.headers)[":path"] == "/slow" else .001)))
                w.write(c.data_to_send())
                if over:
                    await asyncio.sleep(0.02)
                    break
        except (ConnectionError, h2.exceptions.H2Error):
            pass
        for t in jobs:
            t.cancel()
        w.close()


def h2c():
    return httpx.AsyncHTTPTransport(http1=False, http2=True)


async def many(client, n, parallel=5):
    """n requests, `parallel` at a time -> the errors."""
    bad, gate = [], asyncio.Semaphore(parallel)

    async def one():
        async with gate:
            try:
                assert (await client.get("/order")).text == "ok"
            except httpx.HTTPError as e:
                bad.append(str(e))
    await asyncio.gather(*(one() for _ in range(n)))
    return bad


def test_what_happens_without_it():
    async def go():
        async with Exchange(200) as x, httpx.AsyncClient(base_url=x.url, transport=h2c()) as c:
            bad = await many(c, 450)
            assert bad and all("ConnectionTerminated error_code:0" in e for e in bad)         # the message of 26 Dec, once per order that was under way
    asyncio.run(go())


def test_the_connection_is_changed_before_the_exchange_ends_it():
    async def go():
        async with Exchange(200) as x:
            f = FreshTransport(h2c, most=80, linger_s=2.0, hello=lambda: httpx.Request("GET", x.url + "/time"))      # (.2 was over before the 200 requests on the busy server: 26 Dec, 06:08 UTC)
            async with httpx.AsyncClient(base_url=x.url, transport=f) as c:
                assert await many(c, 900) == []
                assert f.turns >= 5 and max(x.per) < 200 and sum(x.per) >= 900 + f.turns
                slow = asyncio.create_task(c.get("/slow"))         # under way on the connection that is given up meanwhile
                await asyncio.sleep(.02)
                t, old = f.turns, f.inner
                assert await many(c, 200) == [] and f.turns > t and f.inner is not old
                assert (await slow).text == "ok"
                assert old in f._old.values()
                for _ in range(100):
                    if not f._old:
                        break
                    await asyncio.sleep(.1)
                assert not f._old                                  # closed once everything on it had its answer
    asyncio.run(go())


def test_no_hello_is_no_harm():
    async def go():
        async with Exchange(200) as x:
            def hello():
                raise RuntimeError("no such page")
            f = FreshTransport(h2c, most=80, linger_s=.5, hello=hello)
            async with httpx.AsyncClient(base_url=x.url, transport=f) as c:
                assert await many(c, 400) == [] and f.turns >= 2 and max(x.per) < 200
    asyncio.run(go())


def test_the_library_of_the_exchange_gets_it(monkeypatch):
    lib = pytest.importorskip("polymarket.clients._transport")
    async def go():
        side = lib.AsyncTransport(base_url="https://clob.example")
        side._client = old = httpx.AsyncClient(base_url="https://clob.example", timeout=lib._DEFAULT_TIMEOUT, trust_env=False)
        f = await keep_fresh(types.SimpleNamespace(_ctx=types.SimpleNamespace(secure_clob=side)))
        assert isinstance(f, FreshTransport) and side._client is not old and old.is_closed and side._client._transport is f
        assert side._client.timeout == lib._DEFAULT_TIMEOUT and str(side._client.base_url) == "https://clob.example" and f.most == conn.MOST == 9000
        assert str(f.hello().url) == "https://clob.example/time"
        await side.close()
        for odd in (types.SimpleNamespace(), types.SimpleNamespace(_ctx=None), types.SimpleNamespace(_ctx=types.SimpleNamespace(secure_clob=types.SimpleNamespace(_client=1, _base_url="https://x")))):
            assert await keep_fresh(odd) is None                   # a library that looks different stays as it is
        async with httpx.AsyncClient(proxy="http://127.0.0.1:9", trust_env=False) as px:
            assert await keep_fresh(types.SimpleNamespace(_ctx=types.SimpleNamespace(secure_clob=types.SimpleNamespace(_client=px, _base_url="https://x")))) is None and not px.is_closed
    asyncio.run(go())


def test_the_orders_of_the_library_survive_the_end_of_a_connection():
    """The real class of the library, its real error, against the server above."""
    lib = pytest.importorskip("polymarket.clients._transport")
    from polymarket.errors import TransportError
    async def go():
        async with Exchange(200) as x:
            for fresh in (False, True):
                side = lib.AsyncTransport(base_url=x.url)
                side._client = httpx.AsyncClient(base_url=x.url, transport=FreshTransport(h2c, most=80, linger_s=.5, hello=lambda: httpx.Request("GET", x.url + "/time")) if fresh else h2c())
                got = await asyncio.gather(*(side.get_bytes("/order") for _ in range(20)))
                assert got == [b"ok"] * 20
                res = []
                for _ in range(45):
                    res += await asyncio.gather(*(side.get_bytes("/order") for _ in range(10)), return_exceptions=True)
                lost = [e for e in res if isinstance(e, TransportError)]
                assert (len(lost) == 0) == fresh and all("ConnectionTerminated" in str(e) for e in lost)
                await side._client.aclose()
    asyncio.run(go())


# ------------------------------------------------------------------------------------------------ what comes to the phone
class Clock:
    t = 1_800_000_000.0

    def __call__(self):
        return self.t


LOST = "<ConnectionTerminated error_code:0, last_stream_id:19999, additional_data:None>"


def test_a_line_that_breaks_for_a_moment_is_no_message():
    ck = Clock()
    a = TelegramAlerts(token="", chat="", config_path=LIVE, mode="live", clock=ck)
    for k in range(20):                                            # one broken connection, twenty orders under way
        assert a.render("api_error", {"op": "place", "err": "TransportError", "status": None, "error": LOST, "backoff_s": 2.0}) is None
        assert a.render("mm_live_error", {"where": "place", "error": LOST, "token": "1", "key": "nba-den-gsw-2026-12-25-spread-away-1pt5"}) is None
    ck.t += 3000                                                   # and again within the hour
    assert a.render("api_error", {"op": "cancel", "err": "TransportError", "status": None, "error": "Request failed", "backoff_s": 2.0}) is None
    ck.t += 3000
    assert a.render("api_error", {"op": "place", "err": "RequestRejectedError", "status": 502, "error": "bad gateway", "backoff_s": 2.0}) is None
    ck.t += 3000
    assert a.render("mm_live_error", {"where": "wallet_look", "error": "Request to https://clob.polymarket.com/balance-allowance was rate limited", "n": 3}) is None


def test_a_line_that_stays_broken_is_one():
    ck = Clock()
    a = TelegramAlerts(token="", chat="", config_path=LIVE, mode="live", clock=ck)
    out = []
    for k in range(60):
        out.append(a.render("api_error", {"op": "place", "err": "TransportError", "status": None, "error": "All connection attempts failed", "backoff_s": 2.0}))
        ck.t += 2
    first = next(i for i, m in enumerate(out) if m)
    assert 20 <= 2 * first <= 40 and sum(m is not None for m in out) == 1
    assert "Ловушки: во время игры" in out[first] and "биржа отвечает с перебоями" in out[first]


def test_real_trouble_still_comes_at_once():
    a = TelegramAlerts(token="", chat="", config_path=LIVE, mode="live", clock=Clock())
    assert a.render("broker_fatal", {"op": "place", "status": 401, "error": "unauthorized"})
    assert a.render("api_error", {"op": "place", "err": "UnexpectedResponseError", "status": None, "error": "Received non-JSON response", "backoff_s": 2.0})
    assert a.render("mm_live_error", {"where": "allowance", "error": "the exchange may not move the shares of this wallet: no bid is placed"})
    b = TelegramAlerts(token="", chat="", config_path=LIVE, mode="live", clock=Clock())
    assert b.render("mm_live_error", {"where": "max_orders_hour", "error": "max_orders_hour 9000 reached"})
    assert b.render("kill", {"reason": "daily loss limit"}) and b.render("fill_failed", {"key": "x", "error": "y"})


def test_a_stop_reports_only_what_it_left():
    a = TelegramAlerts(token="", chat="", config_path=LIVE, mode="live", clock=Clock())
    assert a.render("mm_live_error", {"where": "quiesce_cancel", "error": "Request to https://clob.polymarket.com/orders was rate limited"}) is None
    assert a.render("mm_live_error", {"where": "quiesce", "error": "Request to https://clob.polymarket.com/orders was rate limited"}) is None
    assert a.render("mm_live_error", {"where": "quiesce", "error": "7 orders of ours still open: they expire by themselves within 1200 s"})
