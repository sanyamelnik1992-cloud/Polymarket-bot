"""Touch ladders "What price will <coin> hit ..." ("Касание", reports/120): PAPER only.

Per coin and period Polymarket lists a ladder of markets "Will Bitcoin reach $X on <date> / <week> / in <month>?" (up: YES when
any Binance 1-minute candle of the period has a High >= X) and "Will Bitcoin dip to $X ...?" (down: a Low <= X). Daily periods
run 00:00-23:59 ET, weekly ones Monday-Sunday ET, monthly ones the calendar month ET; a strike that resolved can be listed again
later in the period, and such a market counts touches only from its own listing (all 1128 resolved BTC / ETH daily and weekly
markets of 26 Oct - 5 Dec agree with the Binance 1 s highs / lows that way, reports/120).

A touch decides YES at once, but the market stays open for ~12 minutes after it (median 725 s, p10 682 s), and in the first
seconds others still sell YES below 0.99: on BTC / ETH daily + weekly 146 of 253 touches had such buys within 30 s, ~$300 a day of
"profit if won" in all, taken by 38 wallets (the three fastest first in 82 of 146). These markets have no taker delay (no `itode`
in clob-markets), fee rate 0.01 taker only, tick 0.001, min size 5.

The bot: Binance spot aggTrade per coin (trade prices make the 1-minute High / Low; the book's mid can miss a wick); the books of
every untouched strike within touch_near_bp of the last trade; on the first trade at or beyond a strike inside the market's period,
a paper FAK buy of YES at the asks <= a_max (taken paper_exec_ms later, our own earlier fills taken out) and a race log: the YES asks
<= a_max at RACE_MS after our signal (journal `touch_race`), so the paper shows whether a Dublin bot gets there in time. A touch
before the bot saw the market (Binance 1m klines since the market's start) is never traded. The result is booked at once
(provisional: a touch is a YES) and settled by Gamma when the market closes.
"""
import asyncio
import calendar
import json
import logging
import math
import re
import time
from dataclasses import asdict, dataclass

import websockets

from ..config import BINANCE_REST, BINANCE_SYMBOL, WS_BINANCE
from ..http import get_json
from .above import AboveBot, iso_ts
from .lock import GC_PAUSE, freeze_gc
from .state import Window, now_ms

log = logging.getLogger("pmbot.touch")

GAMMA = "https://gamma-api.polymarket.com"
DAY = 86400
TOUCH_ASSETS = ("btc", "eth", "sol", "xrp")
# (asset, kind) -> Gamma series id of the ladder: d = daily, w = weekly, m = monthly (the series list of 5 Dec, reports/120)
TOUCH_SERIES = {("btc", "d"): 10200, ("btc", "w"): 10151, ("btc", "m"): 10016,
                ("eth", "d"): 11297, ("eth", "w"): 10152, ("eth", "m"): 10017,
                ("sol", "d"): 11298, ("sol", "w"): 10170, ("sol", "m"): 10032,
                ("xrp", "d"): 11299, ("xrp", "w"): 10239, ("xrp", "m"): 10039}
RACE_MS = (0, 100, 250, 500, 1000, 2000, 5000)   # the YES asks <= a_max this long after our signal (journal touch_race)
# journal fields are never called "kind" (Journal.log(kind, **kw)): the ladder (d / w / m) is "ladder"
DISCOVER_S = 300           # the ladders are fetched again this often (new strikes, re-listed ones)
GAMMA_POLL_S = 60          # settlement: one Gamma request per event and minute
KEEP_TOUCHED_S = 900       # a touched strike's window (books) is kept this long for the race log, then dropped
SETTLE_GIVE_UP_S = 2 * DAY


def kind_of(slug):
    return "d" if "-hit-on-" in slug else ("m" if "-hit-in-" in slug else "w")


def period_start(kind, end):
    """Start of the period of a ladder that ends at `end` (unix s, 00:00 ET of the next day). Daily: end - 1 day, weekly: end - 7
    days, monthly: the 1st of the month at the same UTC hour as `end` (an hour off across a daylight-saving change: the market's
    own start decides then)."""
    if kind == "d":
        return end - DAY
    if kind == "w":
        return end - 7 * DAY
    g = time.gmtime(end - DAY)                          # a day before the end is inside the month
    h = time.gmtime(end)
    return calendar.timegm((g.tm_year, g.tm_mon, 1, h.tm_hour, h.tm_min, 0))


def parse_touch_event(e):
    """The markets of a touch ladder: [{slug, kind, condition_id, k, down, token_yes, token_no, start, end, tick, min_size,
    closed, accepting, winner}]. start = max(the period's start, the market's own listing). Markets that do not parse are left out."""
    out = []
    slug = (e or {}).get("slug") or ""
    try:
        end_e = iso_ts(e["endDate"])
    except (KeyError, TypeError, ValueError):
        return out
    kind = kind_of(slug)
    p0 = period_start(kind, end_e)
    for m in e.get("markets") or []:
        try:
            outs = json.loads(m["outcomes"])
            toks = json.loads(m["clobTokenIds"])
            yes = outs.index("Yes")
        except (KeyError, ValueError, TypeError):
            continue
        title = str(m.get("groupItemTitle") or "")
        q = str(m.get("question") or "").lower()
        nums = re.findall(r"\d[\d,]*(?:\.\d+)?", title.replace("$", ""))
        if not nums or len(toks) != 2:
            continue
        k = float(nums[0].replace(",", ""))
        if "↓" in title or " dip " in f" {q} ":
            down = True
        elif "↑" in title or " reach " in f" {q} ":
            down = False
        else:
            continue
        try:
            ms = iso_ts(m["startDate"]) if m.get("startDate") else p0
            end = iso_ts(m.get("endDate") or e["endDate"])
        except (TypeError, ValueError):
            continue
        winner = None
        try:
            prices = json.loads(m.get("outcomePrices") or "[]")
            if m.get("closed") and len(prices) == 2 and float(prices[yes]) in (0.0, 1.0):
                winner = "Yes" if float(prices[yes]) == 1.0 else "No"
        except (ValueError, TypeError):
            pass
        out.append({"slug": slug, "kind": kind, "condition_id": m.get("conditionId"), "k": k, "down": down,
                    "token_yes": toks[yes], "token_no": toks[1 - yes], "start": max(p0, ms), "end": end,
                    "tick": float(m.get("orderPriceMinTickSize") or 0.001), "min_size": float(m.get("orderMinSize") or 5),
                    "closed": bool(m.get("closed")), "accepting": m.get("acceptingOrders") is not False, "winner": winner})
    return out


def touch_key(asset, k, down, kind, start):
    return f"{asset}@{k:.10g}{'d' if down else 'u'}{kind}-{int(start)}"


def hits(m, price):
    """A trade at `price` touches the strike of market m (High >= K up, Low <= K down: equality counts)."""
    return price <= m["k"] if m["down"] else price >= m["k"]


@dataclass
class TouchWindow(Window):
    k: float = 0.0
    down: bool = False
    kind: str = "d"

    @property
    def key(self):
        return touch_key(self.asset, self.k, self.down, self.kind, self.start)


def fetch_extremes(asset, start, end_ms=None):
    """(highest High, lowest Low) of the Binance 1-minute candles from `start` (unix s) to now; None when Binance gave nothing."""
    t = int(start) * 1000
    end_ms = end_ms or now_ms()
    hi, lo = -math.inf, math.inf
    for _ in range(60):                                  # <= 60 000 minutes (a month and a half)
        rows = get_json(f"{BINANCE_REST}/klines", {"symbol": BINANCE_SYMBOL[asset], "interval": "1m", "startTime": t,
                                                   "limit": 1000}, 3, 15)
        if not rows:
            break
        for r in rows:
            hi, lo = max(hi, float(r[2])), min(lo, float(r[3]))
        t = int(rows[-1][0]) + 60_000
        if t >= end_ms or len(rows) < 1000:
            break
    return (hi, lo) if math.isfinite(hi) else None


class TouchBot(AboveBot):
    """lock.zone = "touch": the touch ladders (module doc). Paper only (load_lock_config refuses live)."""

    def __init__(self, cfg, journal, broker=None):
        super().__init__(cfg, journal, broker=broker)
        self.mk = {}               # key -> market dict (parse_touch_event) + "asset", "touched" (ms of the touching trade or 0),
                                   # "pre" (touched before we saw it)
        self.by_asset = {a: set() for a in cfg.lock.assets}      # untouched keys per coin
        self.last_px = {}          # asset -> (price, trade ms, rx ms) of the last aggTrade
        self.slug_t = {}           # slug -> unix s of the last discovery fetch
        self.ext_cache = {}        # (asset, start) -> (hi, lo, fetched unix s)
        self.touch_t = {}          # key -> rx ms of our touch signal (windows kept KEEP_TOUCHED_S for the race log)
        self._nx = None            # asset -> (lowest untouched up strike, highest untouched down strike), rebuilt when they change
        self.stats.update({"touches": 0, "touch_pre": 0, "touch_no_book": 0, "touch_no_ask": 0, "agg_msgs": 0})

    # ---------------------------------------------------------------- keys: the day of a result is the day of the entry
    def end_of(self, key):
        es = self.entries.get(key)
        return int(es[0]["t"]) if es else int(time.time())

    def _next(self, asset):
        """(lowest untouched up strike, highest untouched down strike) of the coin: a trade beyond either needs a closer look."""
        up = [self.mk[k]["k"] for k in self.by_asset[asset] if not self.mk[k]["down"]]
        dn = [self.mk[k]["k"] for k in self.by_asset[asset] if self.mk[k]["down"]]
        return (min(up) if up else math.inf), (max(dn) if dn else -math.inf)

    # ---------------------------------------------------------------- discovery
    def _register(self, asset, m, now=None):
        """A new market of the ladder (untouched as far as we know; the klines check runs next)."""
        now = time.time() if now is None else now
        key = touch_key(asset, m["k"], m["down"], m["kind"], m["start"])
        if key in self.mk or m["closed"] or not m["accepting"] or m["end"] <= now:
            return None
        self.mk[key] = {**m, "asset": asset, "touched": 0, "pre": False}
        self.by_asset[asset].add(key)
        self._nx = None
        return key

    def _mark_pre(self, key, how):
        m = self.mk.get(key)
        if not m or m["touched"]:
            return
        m["touched"], m["pre"] = now_ms(), True
        self.by_asset[m["asset"]].discard(key)
        self._nx = None
        self.stats["touch_pre"] += 1
        self.j.log("touch_pre", key=key, slug=m["slug"], k=m["k"], down=m["down"], how=how)

    async def _check_pre(self, key):
        """Was the strike touched between the market's start and now (before our stream saw it)? Then it is never traded."""
        m = self.mk.get(key)
        if not m or m["start"] > time.time():
            return
        ck = (m["asset"], int(m["start"]))
        ext = self.ext_cache.get(ck)
        if not ext or time.time() - ext[2] > 120:
            try:
                r = await asyncio.to_thread(fetch_extremes, m["asset"], m["start"])
            except Exception as ex:  # noqa: BLE001
                log.warning("klines %s: %s", ck, ex)
                return
            if not r:
                return
            ext = self.ext_cache[ck] = (r[0], r[1], time.time())
        if (ext[1] <= m["k"]) if m["down"] else (ext[0] >= m["k"]):
            self._mark_pre(key, "klines")

    async def discover_loop(self):
        c = self.cfg.lock
        while self.alive():
            now = time.time()
            for a in c.assets:
                for kind in c.touch_kinds:
                    sid = TOUCH_SERIES.get((a, kind))
                    if not sid or now - self.slug_t.get((a, kind), -1e18) < DISCOVER_S:
                        continue
                    self.slug_t[(a, kind)] = now
                    try:
                        evs = await asyncio.to_thread(get_json, f"{GAMMA}/events", {"series_id": sid, "closed": "false",
                                                                                   "limit": 20}, 3, 20) or []
                        new = []
                        for e in evs:
                            try:
                                if not (period_start(kind_of(e.get("slug") or ""), iso_ts(e["endDate"])) <= now
                                        < iso_ts(e["endDate"])):
                                    continue                     # a future period (or one that is over)
                            except (KeyError, TypeError, ValueError):
                                continue
                            ms = e.get("markets") or []
                            if not ms or "clobTokenIds" not in ms[0]:
                                full = await asyncio.to_thread(get_json, f"{GAMMA}/events", {"slug": e["slug"]}, 3, 20)
                                e = full[0] if full else e
                            for m in parse_touch_event(e):
                                key = self._register(a, m, now)
                                if key:
                                    new.append(key)
                        for key in new:
                            await self._check_pre(key)
                        if new:
                            self.j.log("touch_markets", asset=a, ladder=kind, new=len(new),
                                       untouched=len(self.by_asset[a]))
                    except Exception as ex:  # noqa: BLE001
                        log.warning("discover %s %s: %s", a, kind, ex)
                        self.slug_t[(a, kind)] = now - DISCOVER_S + 60
            self._sync_windows()
            for f in self.feeds.values():
                await f.sync()
            await asyncio.sleep(2)

    def _sync_windows(self, now=None):
        """Books for the untouched strikes near the price (and touched ones for KEEP_TOUCHED_S, the race log); drop the rest."""
        now = time.time() if now is None else now
        near = self.cfg.lock.touch_near_bp
        want = set()
        for key, m in self.mk.items():
            lp = self.last_px.get(m["asset"])
            if m["touched"]:
                if not m["pre"] and now * 1000 - self.touch_t.get(key, 0) < KEEP_TOUCHED_S * 1000:
                    want.add(key)
                continue
            if lp and m["start"] - 60 <= now < m["end"] and abs(math.log(m["k"] / lp[0])) * 1e4 <= near:
                want.add(key)
        for key in want - set(self.st.windows):
            m = self.mk[key]
            self.st.add_window(TouchWindow(asset=m["asset"], start=int(m["start"]), slug=m["slug"],
                                           condition_id=m["condition_id"], token_up=m["token_yes"], token_down=m["token_no"],
                                           end=int(m["end"]), tick=m["tick"], min_size=m["min_size"], k=m["k"],
                                           down=m["down"], kind=m["kind"]))
        for key in set(self.st.windows) - want:
            if key not in self.entries and key not in self.busy:
                self.st.drop_window(key)
        for key in [k for k, m in self.mk.items() if m["end"] < now - 600 and k not in self.entries]:
            self.mk.pop(key, None)
            self.touch_t.pop(key, None)
            for s in self.by_asset.values():
                s.discard(key)
            self._nx = None

    # ---------------------------------------------------------------- Binance trades -> touches
    async def agg_feed(self):
        streams = "/".join(f"{BINANCE_SYMBOL[a].lower()}@aggTrade" for a in self.cfg.lock.assets)
        rev = {BINANCE_SYMBOL[a]: a for a in self.cfg.lock.assets}
        while self.alive():
            try:
                async with websockets.connect(f"{WS_BINANCE}?streams={streams}", open_timeout=15, compression=None,
                                              max_queue=None) as ws:
                    while self.alive():
                        msg = await asyncio.wait_for(ws.recv(), timeout=30)
                        rx = now_ms()
                        d = (json.loads(msg) or {}).get("data") or {}
                        a = rev.get(d.get("s"))
                        if a is None or "p" not in d:
                            continue
                        self.stats["agg_msgs"] += 1
                        self.st.feed_alive["binance"] = rx
                        self.on_trade(a, float(d["p"]), int(d.get("T") or rx), rx)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("aggTrade feed: %s %s", type(e).__name__, str(e)[:120])
                await asyncio.sleep(2)

    def on_trade(self, asset, price, t_ms, rx):
        self.last_px[asset] = (price, t_ms, rx)
        nx = self._nx
        if nx is None:
            nx = self._nx = {a: self._next(a) for a in self.by_asset}
        up, dn = nx.get(asset, (math.inf, -math.inf))
        if up > price > dn:
            return
        touched = []
        for key in list(self.by_asset[asset]):
            m = self.mk[key]
            if m["start"] * 1000 <= t_ms < m["end"] * 1000 and hits(m, price):
                touched.append(key)
        if not touched:
            return
        for key in touched:
            m = self.mk[key]
            m["touched"] = t_ms
            self.by_asset[asset].discard(key)
            self.touch_t[key] = rx
            self._touch(key, m, price, t_ms, rx)
        self._nx = None

    def _asks(self, token, cap):
        """[(price, size)] of the asks <= cap of a token, cheapest first, and the age of the book (ms); ([], None) without a book."""
        b = self.st.books.get(token)
        if not b or not b.last_rx:
            return [], None
        return sorted((p, s) for p, s in b.asks.items() if p <= cap + 1e-9), now_ms() - b.last_rx

    def _touch(self, key, m, price, t_ms, rx):
        c = self.cfg.lock
        self.stats["touches"] += 1
        w = self.st.windows.get(key)
        asks, age = self._asks(m["token_yes"], 0.999) if w else ([], None)
        cheap = [(p, s) for p, s in asks if p <= c.a_max + 1e-9]
        self.j.log("touch", key=key, slug=m["slug"], ladder=m["kind"], k=m["k"], down=m["down"], price=price, t_trade=t_ms, rx=rx,
                   lat_ms=rx - t_ms, sub=w is not None, book_age_ms=age, asks=[[p, round(s, 2)] for p, s in asks[:6]],
                   cheap=round(sum(s for _, s in cheap), 2), left_s=round(m["end"] - rx / 1000))
        if w is None:
            self.stats["touch_no_book"] += 1
            return
        asyncio.get_running_loop().create_task(self._race(key, m["token_yes"], rx))
        if not cheap:
            self.stats["touch_no_ask"] += 1
            return
        ok, why = self.can_enter()
        if not ok or key in self.busy or self.entries.get(key):
            self._why(key, "risk:" + why if not ok else "busy", {"k": m["k"]})
            return
        limit = c.a_max
        shares = min(c.shares, math.floor(self.cfg.risk.max_usd_per_entry / limit * 100) / 100)
        need = shares * limit
        if self.open_cost() + sum(self.pending.values()) + need > self.cfg.risk.max_open_usd + 1e-9:
            self.stats["skipped_risk"] += 1
            self._why(key, "risk:max_open", {"k": m["k"]})
            return
        self.stats["signals"] += 1
        self.busy.add(key)
        self.pending[key] = need
        sig = {"side": "U", "limit": limit, "ask": cheap[0][0], "p": 1.0, "z": 0.0}
        ctx = {"k": m["k"], "ladder": m["kind"], "ask": cheap[0][0], "cheap": round(sum(s for _, s in cheap), 2),
               "touch_ms": rx - t_ms, "t_dec": now_ms()}
        asyncio.get_running_loop().create_task(self._execute(w, sig, shares, ctx))

    async def _race(self, key, token, rx, delays=None):
        """The YES asks <= a_max at each delay after our signal: did the cheap asks wait for us (journal touch_race)."""
        cap = self.cfg.lock.a_max
        out = []
        for d in (RACE_MS if delays is None else delays):
            wait = (rx + d - now_ms()) / 1000
            if wait > 0:
                await asyncio.sleep(wait)
            asks, age = self._asks(token, cap)
            out.append([d, asks[0][0] if asks else None, round(sum(s for _, s in asks), 2), age])
        self.j.log("touch_race", key=key, at=out)

    # ---------------------------------------------------------------- settlement
    def _provisional_yes(self, key):
        """A touch decides YES: book the entry's result at once (Gamma confirms it when the market closes)."""
        if key in self.risk["provisional"] or key in self.risk["settled"] or not self.entries.get(key):
            return
        pnl = sum(e["shares"] - e["cost"] - e["fee"] for e in self.entries[key] if e["side"] == "U")
        self.risk["provisional"][key] = round(pnl, 6)
        self.j.log("provisional", key=key, winner="Up", pnl=round(pnl, 4))
        self._save_state()

    async def settle_loop(self):
        while self.alive():
            now = time.time()
            by_slug = {}
            for key in list(self.entries):
                self._provisional_yes(key)
                m = self.mk.get(key) or {}
                slug = m.get("slug") or (self.entries[key][0].get("slug") if self.entries[key] else None)
                if not slug:
                    continue
                t0 = self.entries[key][0].get("t", now)
                if now - t0 > SETTLE_GIVE_UP_S and key not in self.timeouts:
                    self.timeouts.add(key)
                    self.j.log("settle_timeout", key=key)
                by_slug.setdefault(slug, []).append(key)
            for slug, keys in by_slug.items():
                if now - self.gamma_t.get(slug, -1e18) < GAMMA_POLL_S:
                    continue
                self.gamma_t[slug] = now
                try:
                    full = await asyncio.to_thread(get_json, f"{GAMMA}/events", {"slug": slug}, 3, 20)
                    ms = parse_touch_event(full[0]) if full else []
                except Exception as ex:  # noqa: BLE001
                    log.warning("settle %s: %s", slug, ex)
                    continue
                self._settle_touch(keys, ms)
            await asyncio.sleep(10)

    def _settle_touch(self, keys, markets):
        by_cid = {m["condition_id"]: m for m in markets}
        for key in keys:
            m = self.mk.get(key) or {}
            cid = m.get("condition_id") or (self.entries.get(key) or [{}])[0].get("cid")
            mm = by_cid.get(cid)
            if mm and mm["winner"] and key in self.entries:
                self._settle(key, "Up" if mm["winner"] == "Yes" else "Down")     # U = Yes, D = No

    async def _execute(self, w, sig, shares, ctx):
        n0 = len(self.entries.get(w.key, []))
        await super(AboveBot, self)._execute(w, sig, shares, ctx)           # LockBot's: the paper FAK and the journal
        es = self.entries.get(w.key, [])
        if len(es) > n0:                                                     # the slug and the condition id survive a restart
            es[-1]["slug"], es[-1]["cid"] = w.slug, w.condition_id
            self._save_state()

    # ---------------------------------------------------------------- status / run
    async def status_loop(self):
        while self.alive():
            await asyncio.sleep(30)
            self.stats["gc_max_ms"], GC_PAUSE["max_ms"] = round(GC_PAUSE["max_ms"], 1), 0.0
            untouched = {a: len(s) for a, s in self.by_asset.items()}
            log.info("day=%+.2f open=$%.2f stats=%s untouched=%s windows=%d", self.day_pnl(), self.open_cost(), self.stats,
                     untouched, len(self.st.windows))
            self.j.log("status", pnl=round(self.day_pnl(), 4), open_worst=round(self.open_cost(), 4), stats=dict(self.stats),
                       untouched=untouched, windows=len(self.st.windows),
                       px={a: p[0] for a, p in self.last_px.items()})
            self.stats["lag_max_ms"] = self.stats["decide_max_ms"] = 0
            self._save_state()

    async def run(self):
        await self.broker.start()
        self.j.log("start", mode=self.broker.mode, config=asdict(self.cfg))
        self.j.log("gc_freeze", frozen=freeze_gc())
        self._bg.add(asyncio.get_running_loop().create_task(self._refreeze()))
        tasks = [asyncio.create_task(x) for x in (self.discover_loop(), self.agg_feed(), self.status_loop(), self.lag_loop())]
        tasks += [asyncio.create_task(f.run()) for f in self.feeds.values()]
        settle = asyncio.create_task(self.settle_loop())
        try:
            while self.alive():
                await asyncio.sleep(1)
                dead = [t for t in tasks if t.done() and t.exception()]
                if dead:
                    raise dead[0].exception()
        finally:
            # a touched market closes ~12 min later: the open entries stay in the state file and the next start settles them
            self._stop = True
            for t in tasks + [settle]:
                t.cancel()
            self._save_state()
            self.j.log("stopped", pnl=round(self.day_pnl(), 4), stats=dict(self.stats))
            await self.broker.stop()
            self.j.log("final", pnl=round(self.day_pnl(), 4), open=len(self.entries))
