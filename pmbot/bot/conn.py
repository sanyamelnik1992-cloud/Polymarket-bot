"""One connection to the exchange carries 10 000 requests, then the exchange ends it (HTTP/2 "ConnectionTerminated error_code:0, last_stream_id:19999"). Whatever is under way at that moment is lost, and nobody knows
whether it was done: an order that may rest or not, a pause of two seconds without a new bid, two alarming messages to the phone (26 Dec 2026, 05:31 UTC; a traps bot gets there within the hour).
So the orders move to a new connection in time: it is opened beside the old one, and what is under way on the old one still gets its answer there."""
import asyncio

import httpx

MOST = 9000                                    # requests on one connection, 1 000 before the exchange ends it
LINGER_S = 30.0                                # the old connection lives so much longer: every request has its answer (or its timeout of ten seconds) by then
HELLO_S = 5.0


class FreshTransport(httpx.AsyncBaseTransport):
    """An httpx transport made anew by `make()` after every `most` requests. `hello` = a request that opens the new connection before the first order needs it (its answer does not matter)."""

    def __init__(self, make, most=MOST, linger_s=LINGER_S, hello=None):
        self.make, self.most, self.linger_s, self.hello = make, most, linger_s, hello
        self.inner, self.n, self.turns = make(), 0, 0      # the transport in use, its requests so far, how often it was changed
        self._task, self._old = None, {}                   # the change under way; {the task that closes it: a transport no longer in use}

    async def handle_async_request(self, request):
        self.n += 1
        if self.n >= self.most and self._task is None:
            self._task = asyncio.get_running_loop().create_task(self._change())
        return await self.inner.handle_async_request(request)

    async def _change(self):
        try:
            new = self.make()
            if self.hello is not None:
                try:
                    r = await asyncio.wait_for(new.handle_async_request(self.hello()), HELLO_S)
                    await r.aread()
                except Exception:  # noqa: BLE001  (the first order opens the connection itself then)
                    pass
            old, self.inner, self.n = self.inner, new, 0
            self.turns += 1
            t = asyncio.get_running_loop().create_task(self._close(old))
            self._old[t] = old
            t.add_done_callback(lambda t: self._old.pop(t, None))
        finally:
            self._task = None

    async def _close(self, old):
        await asyncio.sleep(self.linger_s)
        await old.aclose()

    async def aclose(self):
        if self._task is not None:
            self._task.cancel()
        for t, old in list(self._old.items()):
            t.cancel()
            await old.aclose()
        await self.inner.aclose()


async def keep_fresh(client, most=MOST):
    """Gives the connection of the orders in the exchange's library such a transport -> it, or None when the library looks different from what we know (then everything stays as it was)."""
    side = getattr(getattr(client, "_ctx", None), "secure_clob", None)
    old, base = getattr(side, "_client", None), getattr(side, "_base_url", None)
    if not isinstance(old, httpx.AsyncClient) or not isinstance(base, str) or not base.startswith("https://") or getattr(old, "_mounts", None):      # (_mounts: a proxy, not on the server)
        return None
    fresh = FreshTransport(lambda: httpx.AsyncHTTPTransport(http2=True, limits=httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=30)), most=most,
                           hello=lambda: httpx.Request("GET", base.rstrip("/") + "/time", extensions={"timeout": {"connect": HELLO_S, "read": HELLO_S, "write": HELLO_S, "pool": HELLO_S}}))
    side._client = httpx.AsyncClient(base_url=base, timeout=old.timeout, transport=fresh)
    await old.aclose()
    return fresh
