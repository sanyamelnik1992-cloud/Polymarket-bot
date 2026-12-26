"""Best prices and public trades of many markets at once, cheaply (reports/174): one connection carries 4 000 tokens, the frequent message is read with a regular
expression instead of a full parse (20 000 markets = 5 % of a core of a laptop, 13 000 = 14 % on the server).

    feed = BookFeed(on_best, on_trade)      on_best(id, best bid, best ask) of the YES token, only when one of them changed; 0 and 1 = that side is empty
    feed.want({id: (yes token, no token)})  the markets to follow from now on; the rest is unsubscribed
    await feed.run()                        until feed.stop

A quiet market sends nothing for hours, so what stands there now is asked once over REST when it is added, and again after a lost connection."""
import asyncio
import collections
import json
import logging
import re
import threading
import time

from ..config import CLOB, WS_CLOB_MARKET

log = logging.getLogger("pmbot.bookfeed")
PER_CONN = 4000
BEST = re.compile(r'"asset_id":"(\d+)"[^{}]*?"best_bid":"([\d.]*)","best_ask":"([\d.]*)"')
STAMP = re.compile(r'"timestamp":"?(\d{13})')


def post_books(tokens):
    """The books of up to 250 tokens as they stand now -> [(token, best bid, best ask)]."""
    import requests
    r = requests.post(CLOB + "/books", json=[{"token_id": t} for t in tokens], timeout=30, headers={"User-Agent": "research-client/1.0"})
    r.raise_for_status()
    return [(b["asset_id"], *tops(b)) for b in r.json()]


def tops(book):
    return max((float(x["price"]) for x in book.get("bids") or []), default=0.0), min((float(x["price"]) for x in book.get("asks") or []), default=1.0)


class _Conn:
    def __init__(self):
        self.want, self.sent, self.ws, self.heard, self.up = set(), set(), None, 0.0, False
        self.lag, self.lag_at = 0.0, -1e18         # how old its last message was on arrival, by the exchange's own time stamp, and when that was looked at


class BookFeed:
    def __init__(self, on_best, on_trade, books=post_books, connect=None, mono=time.monotonic):
        self.on_best, self.on_trade, self._books, self._connect, self.mono = on_best, on_trade, books, connect, mono
        self.ids, self.tok, self.top, self.conns, self.at = {}, {}, {}, [], {}     # id -> tokens; token -> (id, side); id -> (bid, ask); id -> connection
        self.need = set()                  # ids whose book is asked over REST next
        self.seen = {}                     # id -> time of the last word of the stream about it: an older REST answer must not overwrite it
        self.stats = collections.Counter()
        self.stop = False
        self._tasks = {}

    def want(self, ids):
        for i in [i for i in self.ids if i not in ids]:
            c = self.at.pop(i)
            for t in self.ids.pop(i):
                self.tok.pop(t, None)
                c.want.discard(t)
            self.top.pop(i, None)
            self.seen.pop(i, None)
            self.need.discard(i)
        for i, (yes, no) in ids.items():
            if i in self.ids:
                continue
            c = next((c for c in self.conns if len(c.want) <= PER_CONN - 2), None)
            if c is None:
                c = _Conn()
                self.conns.append(c)
            self.ids[i], self.at[i] = (yes, no), c
            self.tok[yes], self.tok[no] = (i, 0), (i, 1)
            c.want |= {yes, no}
            self.need.add(i)

    def age(self):
        """Seconds since the last message (a feed that carries something is never silent for long); 0 with nothing to follow."""
        if not self.ids:
            return 0.0
        return self.mono() - max((c.heard for c in self.conns), default=0.0)

    def lag(self):
        """Seconds the stream is behind the exchange's clock: its worst connection in the last five seconds. Never silent and yet late is what an overloaded line looks like (17 s on 25 Dec 2026 on
        the owner's computer, on the server 0.01)."""
        now = self.mono()
        return max((c.lag for c in self.conns if now - c.lag_at < 5), default=0.0)

    def _set(self, i, b, a):
        if self.top.get(i) != (b, a):
            self.top[i] = (b, a)
            self.on_best(i, b, a)

    def message(self, raw, c=None):
        """One message of the exchange (on connection c)."""
        if '"price_changes"' in raw[:200]:
            self.stats["changes"] += 1
            if c is not None and c.heard - c.lag_at > 0.2:
                m = STAMP.search(raw, max(0, len(raw) - 200))
                if m:
                    c.lag, c.lag_at = time.time() - int(m.group(1)) / 1000, c.heard
            for t, b, a in BEST.findall(raw):
                x = self.tok.get(t)
                if x is not None and x[1] == 0:
                    self.seen[x[0]] = self.mono()
                    self._set(x[0], float(b or 0), float(a or 1))
            return
        if raw[:1] not in "[{":
            return
        d = json.loads(raw)
        for e in d if isinstance(d, list) else [d]:
            x = self.tok.get(e.get("asset_id"))
            if x is None:
                continue
            kind = e.get("event_type")
            if kind == "book" and x[1] == 0:
                self.seen[x[0]] = self.mono()
                self._set(x[0], *tops(e))
            elif kind == "last_trade_price":
                self.stats["trades"] += 1
                self.on_trade(x[0], x[1], e.get("side"), float(e["price"]), float(e["size"]), int(e.get("timestamp") or 0))

    async def _run_conn(self, c):
        import websockets
        connect = self._connect or (lambda: websockets.connect(WS_CLOB_MARKET, ping_interval=None, open_timeout=20, close_timeout=2, max_size=2 ** 27))
        back = 1
        while not self.stop:
            try:
                async with connect() as ws:
                    sent = set(c.want)
                    await ws.send(json.dumps({"assets_ids": sorted(sent), "type": "market"}))
                    c.sent, c.ws, c.heard, back = sent, ws, self.mono(), 1
                    self.need |= {self.tok[t][0] for t in sent if t in self.tok}       # changes were missed while we were away
                    async for raw in ws:
                        c.heard = self.mono()
                        self.message(raw, c)
                raise ConnectionError("closed")
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                c.ws = None
                self.stats["lost"] += 1
                log.info("market feed: %s", repr(e)[:120])
                if not self.stop:
                    await asyncio.sleep(back)
                back = min(30, back * 2)

    async def _tend(self, c):
        ws = c.ws
        if ws is None:
            return
        try:
            if self.mono() - c.heard > 45:
                await ws.close()
                return
            add, off = c.want - c.sent, c.sent - c.want
            if add:
                await ws.send(json.dumps({"assets_ids": sorted(add), "operation": "subscribe"}))
            if off:
                await ws.send(json.dumps({"assets_ids": sorted(off), "operation": "unsubscribe"}))
            c.sent = (c.sent | add) - off
            await ws.send("PING")
        except Exception as e:  # noqa: BLE001
            self.stats["tend_error"] += 1
            log.info("market feed: %s", repr(e)[:120])

    async def snapshot(self):
        """REST books of the markets just added."""
        J = [i for i in list(self.need) if i in self.ids]
        self.need -= set(J)
        for k in range(0, len(J), 250):
            part, asked = J[k:k + 250], self.mono()
            try:
                got = await asyncio.to_thread(self._books, [self.ids[i][0] for i in part if i in self.ids])
            except Exception as e:  # noqa: BLE001
                self.stats["snapshot_error"] += 1
                log.info("books: %s", repr(e)[:120])
                self.need |= {i for i in part if i in self.ids and i not in self.top}
                continue
            for t, b, a in got:
                x = self.tok.get(t)
                if x is not None and self.seen.get(x[0], -1e18) < asked:
                    self._set(x[0], b, a)

    async def run(self):
        try:
            tick = 0
            while not self.stop:
                for c in self.conns:
                    if c not in self._tasks:
                        self._tasks[c] = asyncio.create_task(self._run_conn(c))
                        await asyncio.sleep(0.4)
                if tick % 8 == 0 or self.need:
                    for c in self.conns:
                        await self._tend(c)
                if self.need and any(c.ws is not None for c in self.conns):
                    await asyncio.sleep(1.0)                                         # the subscription first, then what stands
                    await self.snapshot()
                tick += 1
                await asyncio.sleep(1.0)
        finally:
            self.stop = True
            for t in self._tasks.values():
                t.cancel()
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)


# ------------------------------------------------------------------------------------------------ games being played
_LOCAL = threading.local()


def post_prices(tokens):
    """{token: (best bid, best ask)} of up to 250 tokens as they stand now; 0 and 1 = that side is empty."""
    import requests
    if not hasattr(_LOCAL, "s"):
        _LOCAL.s = requests.Session()                          # one warm connection a thread
    r = _LOCAL.s.post(CLOB + "/prices", json=[{"token_id": t, "side": s} for t in tokens for s in ("BUY", "SELL")], timeout=8, headers={"User-Agent": "research-client/1.0"})
    r.raise_for_status()
    d = r.json()
    return {t: (float((d.get(t) or {}).get("BUY") or 0), float((d.get(t) or {}).get("SELL") or 1)) for t in tokens}


class PollFeed:
    """The interface of BookFeed for markets whose quotes never stand still: 270 markets of two games sent 1 800 changes a second (25 Dec 2026, a third of a core; a Saturday has 3 000 of them).
    Here the best prices are asked every `every` seconds, 250 markets a request. The exchange allows 50 requests a second, and 26 Dec 2026 has 8 000 markets in play at 15:00 UTC (32 requests): with
    more than ALL markets the ones of `first()` (our bids rest there) are asked every round, of the others the third that waited longest. No trades: not for a paper bot."""
    CHUNK, LOST_S, ALL, PER_S = 250, 15.0, 2000, 40.0

    def __init__(self, on_best, every=1.5, post=post_prices, mono=time.monotonic, parallel=4, first=None):
        self.on_best, self.every, self._post, self.mono, self.first = on_best, every, post, mono, first
        self.ids, self.top, self.seen = {}, {}, {}             # id -> tokens; -> (bid, ask) of the YES token; -> when it was heard of last
        self.word = {}                                         # id -> when the stream (watch.py) told a newer price than the answers that were asked for before
        self.stats, self.stop, self.heard = collections.Counter(), False, mono()
        self._sem = asyncio.Semaphore(parallel)

    def want(self, ids):
        for i in [i for i in self.ids if i not in ids]:
            for d in (self.ids, self.top, self.seen, self.word):
                d.pop(i, None)
        if not self.ids:
            self.heard = self.mono()                           # nothing to follow until now: the silence begins here
        for i, t in ids.items():
            self.ids.setdefault(i, t)

    def age(self):
        """Seconds since the last answer; 0 with nothing to follow."""
        return self.mono() - self.heard if self.ids else 0.0

    def _set(self, i, b, a):
        if self.top.get(i) != (b, a):
            self.top[i] = (b, a)
            self.stats["changes"] += 1
            self.on_best(i, b, a)

    def tell(self, i, b, a):
        """What the stream says of one market: newer than every answer that is on its way."""
        if i in self.ids:
            self.seen[i] = self.word[i] = self.mono()
            self._set(i, b, a)

    async def _ask(self, part):
        async with self._sem:
            asked = self.mono()
            try:
                d = await asyncio.to_thread(self._post, [t for _, t in part])
            except Exception as e:  # noqa: BLE001
                self.stats["lost"] += 1
                log.info("prices: %s", repr(e)[:160])
                return
        self.stats["asked"] += 1
        self.heard = now = self.mono()
        for i, t in part:
            if i in self.ids and t in d and self.word.get(i, -1e18) < asked:
                self.seen[i] = now
                self._set(i, *d[t])

    def turn(self):
        """The markets of this round."""
        if self.first is None or len(self.ids) <= self.ALL:
            return list(self.ids)
        hot = {i for i in self.first() if i in self.ids}
        rest = sorted((i for i in self.ids if i not in hot), key=lambda i: self.seen.get(i, -1.0))
        return [*hot, *rest[:-(-len(rest) // 3)]]

    async def round(self):
        """-> the number of requests."""
        every = [(i, self.ids[i][0]) for i in self.turn()]
        parts = [every[k:k + self.CHUNK] for k in range(0, len(every), self.CHUNK)]
        await asyncio.gather(*(self._ask(p) for p in parts))
        for i in [i for i, t in self.seen.items() if self.mono() - t > self.LOST_S]:
            del self.seen[i]
            self._set(i, 0.0, 1.0)                             # no answer about it for a while: no bid rests blindly
        return len(parts)

    async def run(self):
        while not self.stop:
            t, n = self.mono(), 0
            try:
                n = await self.round()
            except Exception as e:  # noqa: BLE001  (a round that broke must not end the feed: without it every bid is pulled)
                self.stats["round_error"] += 1
                log.warning("prices: %s", repr(e)[:200])
            await asyncio.sleep(max(0.1, max(self.every, n / self.PER_S) - (self.mono() - t)))
