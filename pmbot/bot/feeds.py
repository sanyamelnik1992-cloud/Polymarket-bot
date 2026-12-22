"""Async market-data feeds that keep State current: CLOB books (one socket per asset), Chainlink (RTDS), Binance."""
import asyncio
import json
import logging
import math

import websockets

from ..config import BINANCE_SYMBOL, CHAINLINK_SYMBOL, WS_BINANCE, WS_BINANCE_FUT, WS_CLOB_MARKET, WS_RTDS
from .state import State, now_ms

log = logging.getLogger("pmbot.feeds")


class ClobFeed:
    """Order books for the tokens of one asset's current/next windows. Calls on_trade for public trades."""

    def __init__(self, st: State, asset: str, on_trade=None, alive=lambda: True):
        self.st, self.asset, self.on_trade, self.alive = st, asset, on_trade, alive
        self.ws = None
        self.subscribed = set()

    def wanted(self):
        out = set()
        for w in self.st.windows.values():
            if w.asset == self.asset:
                out |= {w.token_up, w.token_down}
        return out

    async def sync(self):
        if self.ws is None:
            return
        want = self.wanted()
        add, rem = sorted(want - self.subscribed), sorted(self.subscribed - want)
        try:
            if add:
                await self.ws.send(json.dumps({"assets_ids": add, "operation": "subscribe"}))
            if rem:
                await self.ws.send(json.dumps({"assets_ids": rem, "operation": "unsubscribe"}))
            self.subscribed = (self.subscribed | set(add)) - set(rem)
        except Exception as e:  # noqa: BLE001
            log.warning("clob %s sync error %s", self.asset, e)

    def _invalidate(self):
        for t in self.subscribed:
            b = self.st.books.get(t)
            if b:
                b.clear()
        self.st.feed_alive["clob"][self.asset] = 0

    def handle(self, ev, rx):
        t = ev.get("event_type")
        if t == "book":
            b = self.st.books.get(ev["asset_id"])
            if b is not None:
                b.bids = {float(x["price"]): float(x["size"]) for x in ev["bids"] if float(x["size"]) > 0}
                b.asks = {float(x["price"]): float(x["size"]) for x in ev["asks"] if float(x["size"]) > 0}
                b.last_rx = rx
                if self.st.on_book is not None and b.asks:
                    self.st.on_book(ev["asset_id"], min(b.asks))
        elif t == "price_change":
            low = None                     # token -> lowest ask this event added or grew (on_book)
            for c in ev["price_changes"]:
                b = self.st.books.get(c["asset_id"])
                if b is None:
                    continue
                side = b.bids if c["side"] == "BUY" else b.asks
                p, s = float(c["price"]), float(c["size"])
                if s <= 0:
                    side.pop(p, None)
                else:
                    if side is b.asks and self.st.on_book is not None and (low is None or p < low.get(c["asset_id"], 2.0)):
                        low = low or {}
                        low[c["asset_id"]] = p
                    side[p] = s
                b.last_rx = rx
            if low:
                for tok, p in low.items():
                    self.st.on_book(tok, p)
        elif t == "last_trade_price" and self.on_trade:
            self.on_trade(ev["asset_id"], ev.get("side"), float(ev["price"]), float(ev["size"]),
                          int(ev.get("timestamp") or rx), rx)
        elif t == "tick_size_change":
            w = self.st.token_window.get(ev.get("asset_id"))
            if w:
                w.tick = min(w.tick, float(ev["new_tick_size"]))

    async def run(self):
        while self.alive():
            try:
                async with websockets.connect(WS_CLOB_MARKET, open_timeout=15, max_size=2**24,
                                              ping_interval=None, max_queue=None, compression=None) as ws:
                    self.ws = ws
                    want = sorted(self.wanted())
                    await ws.send(json.dumps({"assets_ids": want, "type": "market"}))
                    self.subscribed = set(want)
                    pinger = asyncio.create_task(self._ping(ws))
                    try:
                        while self.alive():
                            msg = await asyncio.wait_for(ws.recv(), timeout=10)
                            rx = now_ms()
                            self.st.feed_alive["clob"][self.asset] = rx
                            if msg == "PONG":
                                continue
                            data = json.loads(msg)
                            for ev in data if isinstance(data, list) else [data]:
                                self.handle(ev, rx)
                    finally:
                        pinger.cancel()
                        self.ws = None
                        self._invalidate()
            except Exception as e:  # noqa: BLE001
                log.warning("clob %s ws error %s %s", self.asset, type(e).__name__, str(e)[:120])
                self._invalidate()
                await asyncio.sleep(1)

    @staticmethod
    async def _ping(ws, every_s=2.0):
        # PONG every 2 s keeps feed_alive fresh even on a quiet book, so filters.book_max_age_ms of a few seconds
        # detects a silently dead socket quickly (in live our orders rest while we are blind)
        while True:
            await asyncio.sleep(every_s)
            await ws.send("PING")


async def rtds_feed(st: State, alive=lambda: True):
    syms = {CHAINLINK_SYMBOL[a]: a for a in st.assets}
    while alive():
        try:
            async with websockets.connect(WS_RTDS, open_timeout=15, ping_interval=20) as ws:
                await ws.send(json.dumps({"action": "subscribe", "subscriptions": [
                    {"topic": "crypto_prices_chainlink", "type": "*", "filters": ""}]}))
                while alive():
                    msg = await asyncio.wait_for(ws.recv(), timeout=30)
                    rx = now_ms()
                    if not msg:
                        continue
                    event = json.loads(msg)
                    if (str(event.get("statusCode")) == "400" and
                            "price topics moved to polybolt" in str(event.get("body", "")).lower()):
                        log.warning("RTDS retired price topics, stopping this legacy subscription")
                        return
                    pl = event.get("payload") or {}
                    a = syms.get(pl.get("symbol"))
                    if a:
                        st.feed_alive["rtds"] = rx
                        st.prices[a].on_chainlink(float(pl["value"]), int(pl["timestamp"]), rx)
        except Exception as e:  # noqa: BLE001
            log.warning("rtds error %s %s", type(e).__name__, str(e)[:120])
            await asyncio.sleep(1)


def _pb_asset(symbol):
    """'btcusd' / 'btc/usd' / 'BTCUSD' -> 'btc'."""
    x = "".join(ch for ch in str(symbol).lower() if ch.isalnum())
    return x[:-3] if x.endswith("usd") else x


def pb_event_print(ev, assets, source="chainlink"):
    """(asset, value, ts_ms) of a PolyBolt price update of that vendor, None for anything else (history snapshots of the
    subscription, TWAP updates, other symbols, another vendor: a pin the server cannot serve falls back to the default one)."""
    if getattr(ev, "type", None) != "update" or getattr(ev, "topic", None) != "prices.crypto":
        return None
    pl = getattr(ev, "payload", None)
    try:
        a = _pb_asset(pl.symbol)
        if a not in assets or str(pl.source).lower() != source or isinstance(pl.value, bool):
            return None
        price = float(pl.value)
        ts = int(round(pl.timestamp.timestamp() * 1000))
        if not math.isfinite(price) or price <= 0 or ts <= 0:
            return None
        return a, price, ts
    except (AttributeError, TypeError, ValueError, OverflowError, OSError):
        return None


PYTH_BN_MS = 200        # = pythref.BN_MS: a print stamped s is the market of our clock at s + 0.2 s
PYTH_REBASE_S = 400     # pyth_rebase: seconds put on a new offset (the running 5 minutes and more)
CHAINLINK_KEY_ENV = "PMBOT_CHAINLINK_API_KEY"   # reports/158: the "Username" of Chainlink Data Streams credentials (not the secret)


def chainlink_key(env):
    """The Chainlink API key PolyBolt wants for Chainlink prices, None when it is not set."""
    key = str(env.get(CHAINLINK_KEY_ENV) or "").strip()
    return key or None


def install_chainlink_key(key):
    """reports/158: since 21 Dec 2026 ~17:00 UTC PolyBolt refuses Chainlink prices (spot and TWAP) on a connection whose first auth
    frame has no `chainlink_api_key` (error frame chainlink_key_required, 4010; SDK 0.16 never resolves that answer and times out).
    Newer SDKs take the key in CryptoPriceSpec.provider_api_key; ours has no such field, so its auth frame gets the key here (the frame
    is otherwise the one SDK 0.16 sends). The server ignores the key on other providers. True when the frame now carries the key."""
    try:
        from polymarket._internal.streams.realtime import socket as rt
    except Exception:  # noqa: BLE001
        return False
    cls = getattr(rt, "PriceConnection", None)
    if cls is None or not hasattr(cls, "authorize"):
        return False
    if getattr(cls, "_pmbot_chainlink_key", None) == key:
        return True

    async def authorize(self):
        await self._request({"op": "auth",
                             "auth": {"apiKey": self._credentials.key, "secret": self._credentials.secret,
                                      "passphrase": self._credentials.passphrase},
                             "chainlink_api_key": key}, "authed", [])

    cls.authorize = authorize
    cls._pmbot_chainlink_key = key
    return True


def chainlink_spec(spec_cls, symbols, key):
    """A Chainlink price subscription that carries the key: as a spec field where the SDK has one, else through its auth frame."""
    if key and "provider_api_key" in getattr(spec_cls, "__dataclass_fields__", {}):
        return spec_cls(symbols=symbols, provider="chainlink", provider_api_key=key)
    if key and not install_chainlink_key(key):
        log.warning("polybolt: this SDK has no place for the Chainlink API key, Chainlink prices will be refused")
    return spec_cls(symbols=symbols, provider="chainlink")


async def polybolt_feed(st: State, alive=lambda: True, client=None, env=None):
    """Chainlink prints from Polymarket's new price socket (PolyBolt) through the exchange SDK; reports/54: the same prints as
    the legacy RTDS socket 0.23-0.29 s earlier and without dropped seconds. Needs the CLOB credentials (only to log in to
    the socket) and, since 21 Dec 2026, a Chainlink API key (PMBOT_CHAINLINK_API_KEY, reports/158). Request Chainlink
    explicitly and check the provider of each update. Legacy dual-feed configurations still deduplicate prints in
    AssetPrices.on_chainlink."""
    import os
    env = os.environ if env is None else env
    key = chainlink_key(env)
    if key is None:
        log.warning("polybolt: %s is not set; since 21 Dec 2026 PolyBolt sends Chainlink prices only with a Chainlink API key "
                    "(reports/158), so this bot stays without Chainlink prints and does not trade", CHAINLINK_KEY_ENV)
    while alive():
        try:
            if client is None:
                from polymarket import AsyncSecureClient
                client = await AsyncSecureClient.create(private_key=env["PMBOT_PRIVATE_KEY"],
                                                        wallet=env.get("PMBOT_WALLET") or None)
            from polymarket.streams import CryptoPriceSpec
            spec = chainlink_spec(CryptoPriceSpec, [a + "usd" for a in st.assets], key)
            # The SDK can leave an iterator open without delivering usable prices.
            loop = asyncio.get_running_loop()
            async with asyncio.timeout(20):
                subscription = await client.subscribe([spec])
            async with subscription as stream, asyncio.timeout(15) as deadline:
                async for ev in stream:
                    rx = now_ms()
                    if not alive():
                        return
                    pr = pb_event_print(ev, st.assets)
                    if not pr or pr[2] > rx:
                        continue
                    px = st.prices[pr[0]]
                    fresh = rx - pr[2] <= 3600 and (px.cl_last is None or pr[2] > px.cl_last[1])
                    if fresh:
                        st.feed_alive["polybolt"] = rx
                        st.feed_alive["rtds"] = rx          # compatibility for code that only knows RTDS
                        deadline.reschedule(loop.time() + 15)
                    # An out-of-order print can still fill a gap in the settlement average.
                    px.on_chainlink(pr[1], pr[2], rx)
                    if fresh and st.on_cl is not None:      # reports/157: a new print can decide a closing minute at once
                        try:
                            st.on_cl(pr[0])
                        except Exception as e:  # noqa: BLE001
                            log.warning("on_cl %s: %s", pr[0], e)
            if alive():
                raise ConnectionError("PolyBolt stream ended")
        except Exception as e:  # noqa: BLE001
            log.warning("polybolt error %s, retrying", type(e).__name__)
            await asyncio.sleep(2)


def pb_snapshot_prints(ev, assets, source):
    """[(asset, value, ts_ms)] of the history a new subscription starts with (the last two minutes of one symbol), [] for the rest."""
    pl = getattr(ev, "payload", None)
    if getattr(ev, "type", None) == "update" or getattr(ev, "topic", None) != "prices.crypto" or pl is None:
        return []
    out = []
    try:
        a = _pb_asset(pl.symbol)
        if a not in assets or str(pl.source).lower() != source:
            return []
        for pt in pl.data:
            price, ts = float(pt.value), int(round(pt.timestamp.timestamp() * 1000))
            if math.isfinite(price) and price > 0 and ts > 0:
                out.append((a, price, ts))
    except (AttributeError, TypeError, ValueError, OverflowError, OSError):
        return []
    return out


def pyth_apply(st: State, ref, a, sec, rx):
    """One Pyth second of coin `a` (already in ref) -> the bot's price store on the Chainlink scale. False while the offset is unknown."""
    f = ref.factor(a, sec)
    v = ref.shifted(a, sec) if f is not None else None
    if v is None:
        return False
    st.prices[a].on_pyth(sec, v * f, ref.raw[a][sec] * f, rx)
    return True


def pyth_rebase(st: State, ref, a, now_sec, back_s=PYTH_REBASE_S):
    """A new offset of coin `a`: put its last minutes on the new scale, so one closing average never mixes two offsets. The first
    offset (or one after a silence of Gamma) also fills the seconds that had no price until now: a closing minute with a hole at its
    start would count the missing prints as future ones."""
    f = ref.factor(a, now_sec)
    if f is None:
        return
    px = st.prices[a]
    for s in [s for s in ref.raw[a] if s >= now_sec - back_s]:
        px.cl_by_sec[s] = ref.shifted(a, s) * f
    last = px.cl_last
    if last is not None and last[1] // 1000 in ref.raw[a]:
        px.cl_last = (ref.raw[a][last[1] // 1000] * f, last[1], last[2])


async def pyth_feed(st: State, ref, alive=lambda: True, client=None, env=None):
    """reports/159: Pyth prints of PolyBolt (no API key needed) through `ref` (pmbot/pythref.PythRef) into the store the Chainlink feed
    fills, moved onto the Chainlink scale. Nothing is stored while the offset is unknown: the bot then sees no price and does not trade.
    The snapshot of a new subscription (two minutes) covers the seconds a reconnect missed."""
    import os
    env = os.environ if env is None else env
    while alive():
        try:
            if client is None:
                from polymarket import AsyncSecureClient
                client = await AsyncSecureClient.create(private_key=env["PMBOT_PRIVATE_KEY"],
                                                        wallet=env.get("PMBOT_WALLET") or None)
            from polymarket.streams import CryptoPriceSpec
            spec = CryptoPriceSpec(symbols=[a + "usd" for a in ref.assets], provider="pyth")
            loop = asyncio.get_running_loop()
            async with asyncio.timeout(20):
                subscription = await client.subscribe([spec])
            async with subscription as stream, asyncio.timeout(15) as deadline:
                async for ev in stream:
                    rx = now_ms()
                    if not alive():
                        return
                    for a, v, ts in pb_snapshot_prints(ev, ref.assets, "pyth"):
                        if ts <= rx:
                            if ts // 1000 not in ref.raw[a]:
                                ref.on_print(a, ts // 1000, v)
                            ref.watch(a, ts // 1000, v, st.prices[a].bn_mid_at(ts + PYTH_BN_MS, max_age_ms=2500))
                            if ts // 1000 not in st.prices[a].cl_by_sec:
                                pyth_apply(st, ref, a, ts // 1000, rx)
                    pr = pb_event_print(ev, ref.assets, "pyth")
                    if not pr or pr[2] > rx:
                        continue
                    a, v, ts = pr
                    fresh = rx - ts <= 3600
                    if fresh:
                        st.feed_alive["pyth"] = rx
                        deadline.reschedule(loop.time() + 15)
                    ref.on_print(a, ts // 1000, v)
                    ref.watch(a, ts // 1000, v, st.prices[a].bn_mid())
                    if pyth_apply(st, ref, a, ts // 1000, rx) and fresh:
                        st.feed_alive["polybolt"] = st.feed_alive["rtds"] = rx      # what the shared code calls the resolution feed
                        if st.on_cl is not None:
                            try:
                                st.on_cl(a)
                            except Exception as e:  # noqa: BLE001
                                log.warning("on_cl %s: %s", a, e)
            if alive():
                raise ConnectionError("PolyBolt stream ended")
        except Exception as e:  # noqa: BLE001
            log.warning("pyth error %s, retrying", type(e).__name__)
            await asyncio.sleep(2)


def _between(msg, key):
    """The text after `key` up to the next double quote, None when `key` is not in `msg` (two string finds, ~1 us)."""
    i = msg.find(key)
    if i < 0:
        return None
    i += len(key)
    j = msg.find('"', i)
    return msg[i:j] if j > i else None


class BookTickerGate:
    """reports/100: Binance sends ~600 bookTicker updates a second for the four coins, most of them size-only (the best bid and ask
    prices unchanged). Such an update is skipped without json.loads (two string finds instead of ~15 us of parsing, in every bot
    that reads Binance), but one is still parsed every `refresh_ms` per symbol: AssetPrices.on_binance keeps an unchanged mid
    only every 250 ms anyway, so the price history and the per-second sigma see the same as before. A skipped update still
    proves the feed is alive (feed_alive, bn_last_rx); st.on_tick is not called for it: the mid did not move."""

    def __init__(self, refresh_ms=100):
        self.refresh_ms = refresh_ms
        self.last = {}                     # symbol -> (bid text, ask text, rx of the last parsed update)

    def skip(self, msg, rx):
        """The symbol of an update that can be skipped, None when it must be parsed."""
        sym, b, a = _between(msg, '"s":"'), _between(msg, '"b":"'), _between(msg, '"a":"')
        if sym is None or b is None or a is None:
            return None
        prev = self.last.get(sym)
        if prev is not None and prev[0] == b and prev[1] == a and rx - prev[2] < self.refresh_ms:
            return sym
        self.last[sym] = (b, a, rx)
        return None


async def binance_feed(st: State, alive=lambda: True):
    streams = "/".join(f"{BINANCE_SYMBOL[a].lower()}@bookTicker" for a in st.assets)
    rev = {BINANCE_SYMBOL[a]: a for a in st.assets}
    while alive():
        try:
            # compression=None (reports/100): Binance negotiates permessage-deflate by default and inflating every frame cost
            # ~25 % of the feed's CPU in every bot (reports/87 section 7: 46 -> 35 us a message)
            async with websockets.connect(f"{WS_BINANCE}?streams={streams}", open_timeout=15, compression=None) as ws:
                gate = BookTickerGate()
                while alive():
                    msg = await asyncio.wait_for(ws.recv(), timeout=30)
                    rx = now_ms()
                    sym = gate.skip(msg, rx)
                    if sym is not None:                              # size-only: the mid did not move
                        a = rev.get(sym)
                        if a:
                            st.feed_alive["binance"] = rx
                            st.prices[a].bn_last_rx = rx
                        continue
                    d = json.loads(msg)["data"]
                    a = rev.get(d["s"])
                    if a:
                        st.feed_alive["binance"] = rx
                        st.prices[a].on_binance((float(d["b"]) + float(d["a"])) / 2, rx)
                        if st.on_tick is not None:
                            st.on_tick(a)
        except Exception as e:  # noqa: BLE001
            log.warning("binance error %s %s", type(e).__name__, str(e)[:120])
            await asyncio.sleep(1)


async def binance_futures_feed(st: State, alive=lambda: True, url=WS_BINANCE_FUT, lag_sink=None):
    """Binance USD-M perpetual bookTicker mids into st.fut_prices (the fair rule's futures A/B, reports/83 section 8).
    The spot feed is untouched; st.on_tick(asset) is called after every update like the spot feed does."""
    streams = "/".join(f"{BINANCE_SYMBOL[a].lower()}@bookTicker" for a in st.assets)
    rev = {BINANCE_SYMBOL[a]: a for a in st.assets}
    while alive():
        try:
            async with websockets.connect(f"{url}?streams={streams}", open_timeout=15, compression=None) as ws:
                while alive():
                    msg = await asyncio.wait_for(ws.recv(), timeout=30)
                    rx = now_ms()
                    d = json.loads(msg).get("data") or {}
                    a = rev.get(d.get("s"))
                    if a and d.get("b") and d.get("a"):
                        st.feed_alive["binance_fut"] = rx
                        if lag_sink is not None:                       # reports/117: how late the exchange's own stamp (E, ms) is when we read it
                            e = d.get("E") or d.get("T")
                            if e:
                                lag_sink[a] = (rx, rx - int(e), int(e))
                        st.fut_prices[a].on_binance((float(d["b"]) + float(d["a"])) / 2, rx)
                        if st.on_tick is not None:
                            st.on_tick(a)
        except Exception as e:  # noqa: BLE001
            log.warning("binance futures error %s %s", type(e).__name__, str(e)[:120])
            await asyncio.sleep(2)
