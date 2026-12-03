"""Daily "<coin> above K on <date>" markets ("Дневной порог", reports/109): PAPER only.

Every day Polymarket lists, per coin, ~11 markets "Will the price of Bitcoin be above $K on <date>?" (event slug
"bitcoin-above-on-december-3-2026", series btc-multi-strikes-weekly, created 7 days ahead). Each resolves Yes when the Binance
BTC/USDT 1-minute candle closing at 12:00 ET (the 16:59 UTC candle in winter: endDate 17:00 UTC) closes HIGHER than K (strict),
otherwise No. Checked on 616 of 616 resolved markets of 5 Nov - 2 Dec (reports/109). Fee: rate 0.01, exponent 1, taker only (not
the 0.07 of the 5m / 15m crypto markets), tick 0.001, min size 5, not neg-risk.

Rule (the "decided outcome" family of the lock bots, measured on all public taker buys of 28 days, reports/109): in the last
2 hours, z = ln(S / K) / (sigma * sqrt(tau)) with S = Binance mid now, tau = seconds to the end, sigma (per second) = the larger
of the 60 s Binance returns of the last 6 hours (REST 1m klines) and the 1 s returns of the last hour (the bot's own Binance
feed); buy the leading side (Yes when S > K, No when S < K) when |z| >= z_min (3) at an ask of 0.95-0.99, FAK capped at 0.99,
held to resolution; up to max_entries_per_window entries per strike and day, fair_gap_s (60 s) apart. Replay, first such buys
of the public tape (we would have to be first), BTC + ETH, 5 Nov - 2 Dec: 161 entries on 77 strike-days, 0 lost, +1.49 c a
share after the 0.01 fee (break-even ~1-3 % lost at 0.97-0.99; 0 of 77 strike-days cannot tell 0 % from ~4 %). Earlier than
2 h before the end the same z lost money on the crash days, so the zone stops there.

The bot reuses LockBot (risk, journal, state file, decision / order / settle loops) with its own windows (one per strike and
day: key "btc@95000-<start>", start = end - 86400, U = Yes, D = No), Binance as the only price feed (no Chainlink), its own
sigma, a provisional result from the Binance 1m candle itself (seconds after the end) and the final one from Gamma.
"""
import asyncio
import calendar
import json
import logging
import math
import os
import time
from dataclasses import asdict, dataclass

from ..config import BINANCE_REST, BINANCE_SYMBOL
from ..fees import fee_per_share
from ..gamma import fetch_event
from ..http import get_json
from ..lockmodel import HourSigma
from .feeds import binance_feed
from .lock import GC_PAUSE, ABOVE_ASSETS, LockBot, PaperTaker, freeze_gc
from .state import Window, now_ms

log = logging.getLogger("pmbot.above")

DAY = 86400
COIN_NAME = {"btc": "bitcoin", "eth": "ethereum", "sol": "solana", "xrp": "xrp"}     # slug names of the events
assert set(COIN_NAME) == set(ABOVE_ASSETS)
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
          "december")
FEE_RATE = 0.01            # the markets' feeSchedule: rate 0.01, exponent 1, taker only
SLOW_MAX_AGE_S = 600       # the 60 s sigma from the REST klines is used for at most this long without a refresh
EVENT_REFRESH_S = 600      # a day's event is fetched again this often (new strikes, acceptingOrders)
GAMMA_POLL_S = 60          # settlement: one Gamma request per event and minute
SETTLE_GIVE_UP_S = 3 * DAY


# ------------------------------------------------------------------------------------------------ markets
def above_slug(asset, ts):
    """Slug of the event of the UTC date of `ts` (12:00 ET is 16:00-17:00 UTC, the same calendar day)."""
    g = time.gmtime(ts)
    return f"{COIN_NAME[asset]}-above-on-{MONTHS[g.tm_mon - 1]}-{g.tm_mday}-{g.tm_year}"


def iso_ts(s):
    return calendar.timegm(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))


def strike_of(m):
    """groupItemTitle '72,000' (or '$3,150.5') -> 72000.0; None when it is not a number."""
    try:
        k = float(str(m.get("groupItemTitle") or "").replace(",", "").replace("$", "").strip())
    except ValueError:
        return None
    return k if k > 0 and math.isfinite(k) else None


def parse_above_event(e):
    """The markets of an "above" event: [{slug, condition_id, k, token_yes, token_no, end, tick, min_size, fee_rate, closed,
    accepting, winner ("Yes" / "No" once resolved, else None)}]. Markets that do not parse are left out."""
    out = []
    for m in (e or {}).get("markets") or []:
        try:
            outs = json.loads(m["outcomes"])
            toks = json.loads(m["clobTokenIds"])
            yes = outs.index("Yes")
            end = iso_ts(m.get("endDate") or e.get("endDate"))
        except (KeyError, ValueError, TypeError):
            continue
        k = strike_of(m)
        if k is None or len(toks) != 2 or len(outs) != 2:
            continue
        winner = None
        try:
            prices = json.loads(m.get("outcomePrices") or "[]")
            if m.get("closed") and len(prices) == 2:
                py = float(prices[yes])
                if py in (0.0, 1.0):
                    winner = "Yes" if py == 1.0 else "No"
        except (ValueError, TypeError):
            pass
        out.append({"slug": e.get("slug"), "condition_id": m.get("conditionId"), "k": k, "token_yes": toks[yes],
                    "token_no": toks[1 - yes], "end": end, "tick": float(m.get("orderPriceMinTickSize") or 0.001),
                    "min_size": float(m.get("orderMinSize") or 5), "fee_rate": (m.get("feeSchedule") or {}).get("rate"),
                    "closed": bool(m.get("closed")), "accepting": m.get("acceptingOrders") is not False, "winner": winner})
    return out


def above_key(asset, k, start):
    return f"{asset}@{k:.10g}-{int(start)}"


def parse_key(key):
    """'btc@95000-1764694800' -> ('btc', 95000.0, 1764694800)."""
    head, start = key.rsplit("-", 1)
    asset, k = head.split("@", 1)
    return asset, float(k), int(start)


@dataclass
class AboveWindow(Window):
    k: float = 0.0             # the strike: Yes = the Binance close above k (token_up = Yes, token_down = No)

    @property
    def key(self):
        return above_key(self.asset, self.k, self.start)


# ------------------------------------------------------------------------------------------------ model
def minute_sigma(closes, min_returns=100):
    """Per-second sigma from 1-minute closes (oldest first): rms of the 60 s log returns / sqrt(60). None below min_returns."""
    r = [math.log(b / a) for a, b in zip(closes[:-1], closes[1:]) if a > 0 and b > 0]
    if len(r) < min_returns:
        return None
    return math.sqrt(sum(x * x for x in r) / len(r)) / math.sqrt(60.0)


def decide_above(c, end, K, now_ms_, S, sigma, bn_1s, bn_3s, ask_yes, ask_no):
    """The rule for one strike. end = the market's end (unix s), K = strike, S = Binance mid now, sigma = per second (log),
    bn_1s / bn_3s = Binance mids 1 s / 3 s ago, ask_* = (price, size) or None. rel is measured from end - 300 as in every lock
    zone. Returns (signal or None, ctx); signal = dict(side "U" (Yes) / "D" (No), limit, ask, p, z)."""
    now_s = now_ms_ / 1000.0
    rel = now_s - (end - 300)
    ctx = {"rel": round(rel, 2), "K": K}
    if not (c.rel_lo <= rel <= c.rel_hi):
        return None, {**ctx, "why": "time"}
    if not sigma:
        return None, {**ctx, "why": "no_sigma"}
    if not S or not bn_1s or not bn_3s:
        return None, {**ctx, "why": "no_binance"}
    tau = max(end - now_s, 1.0)
    z = math.log(S / K) / (sigma * math.sqrt(tau))
    up = z >= 0
    sgn = 1.0 if up else -1.0
    mv1 = math.log(S / bn_1s) * 1e4
    mv3 = math.log(S / bn_3s) * 1e4
    ctx.update(side="U" if up else "D", z=round(z, 3), lead_bp=round(math.log(S / K) * 1e4, 2), tau=round(tau, 1),
               sigma_bp=round(sigma * 1e4, 4), mv1=round(mv1, 3), mv3=round(mv3, 3))
    if sgn * z < c.z_min:
        return None, {**ctx, "why": "z"}
    if -sgn * mv1 > c.adv1_bp or -sgn * mv3 > c.adv3_bp:
        return None, {**ctx, "why": "binance_against"}
    if abs(mv1) > c.jump_bp:
        return None, {**ctx, "why": "binance_jump"}
    ask = ask_yes if up else ask_no
    if not ask:
        return None, {**ctx, "why": "no_ask"}
    a = ask[0]
    ctx.update(ask=a, ask_sz=ask[1], limit=c.a_max)
    if a < c.ask_lo - 1e-9:
        return None, {**ctx, "why": "ask_too_low"}
    if a > c.a_max + 1e-9:
        return None, {**ctx, "why": "ask_too_high"}
    p = 0.5 * math.erfc(-sgn * z / math.sqrt(2))       # Gaussian reading of z, for the journal only
    return {"side": "U" if up else "D", "limit": c.a_max, "ask": a, "p": round(p, 6), "z": round(sgn * z, 3)}, ctx


# ------------------------------------------------------------------------------------------------ paper broker
class AbovePaperTaker(PaperTaker):
    """PaperTaker for the daily markets: their fee (rate 0.01) and our own earlier fills taken out of an ask level whose size has
    not changed since (a daily book can show the same ask for minutes: paper must not buy it again 60 s later)."""

    def __init__(self, st, exec_ms=300, fee_rate=FEE_RATE):
        super().__init__(st, exec_ms)
        self.fee_rate = fee_rate
        self.taken = {}            # token -> {price: (level size when we bought from it, shares we took)}

    async def buy(self, token, key, side, limit, shares):
        await asyncio.sleep(self.exec_ms / 1000)
        for t in [t for t in self.taken if t not in self.st.books]:
            del self.taken[t]
        b = self.st.books.get(token)
        if not b:
            return 0.0, 0.0, 0.0
        tk = self.taken.setdefault(token, {})
        got = cost = fee = 0.0
        for px in sorted(b.asks):
            if px > limit + 1e-9 or got >= shares - 1e-9:
                break
            size = b.asks[px]
            prev = tk.get(px)
            mine = prev[1] if prev and abs(prev[0] - size) < 1e-9 else 0.0
            q = min(size - mine, shares - got)
            if q <= 1e-9:
                continue
            got += q
            cost += q * px
            fee += q * fee_per_share(px, self.fee_rate)
            tk[px] = (size, mine + q)
        return (cost / got if got else 0.0), got, fee


# ------------------------------------------------------------------------------------------------ Binance REST
def fetch_minute_closes(asset, n):
    """The last n CLOSED 1-minute Binance closes of the coin, oldest first."""
    rows = get_json(f"{BINANCE_REST}/klines", {"symbol": BINANCE_SYMBOL[asset], "interval": "1m", "limit": n + 1}, 2, 10)
    t = now_ms()
    return [float(r[4]) for r in rows or [] if int(r[6]) < t]


def fetch_resolution_close(asset, end):
    """The resolving price: the close of the Binance 1-minute candle that closes at `end` (opens at end - 60). None while that
    candle is not closed or not published."""
    t0 = (int(end) - 60) * 1000
    rows = get_json(f"{BINANCE_REST}/klines", {"symbol": BINANCE_SYMBOL[asset], "interval": "1m", "startTime": t0,
                                               "limit": 1}, 2, 10)
    if not rows or int(rows[0][0]) != t0 or int(rows[0][6]) >= now_ms():
        return None
    return float(rows[0][4])


# ------------------------------------------------------------------------------------------------ bot
class AboveBot(LockBot):
    """lock.zone = "above": the daily "<coin> above K" markets (module doc). Paper only (load_lock_config refuses live)."""

    def __init__(self, cfg, journal, broker=None):
        super().__init__(cfg, journal, broker=broker, tables=object())     # no lock tables: this rule does not read them
        if broker is None:
            self.broker = AbovePaperTaker(self.st, cfg.execution.paper_exec_ms)
        self.slow = {}             # asset -> (sigma per s from the 60 s returns of slow_sigma_h hours, unix s of the fetch)
        self.events_t = {}         # slug -> unix s of the last discovery fetch
        self.event_ks = {}         # slug -> strikes seen in the last fetch (journal above_event on a change)
        self.gamma_t = {}          # slug -> unix s of the last settlement request
        self.prov_t = {}           # window key -> unix s of the last provisional try
        self.timeouts = set()      # window keys whose settle_timeout was journalled

    # ---------------------------------------------------------------- sigma
    def sigma(self, asset, now=None):
        """max(60 s sigma of the last hours, 1 s sigma of the last hour); None without a fresh 60 s sigma (REST down = no entries)."""
        s = self.slow.get(asset)
        if not s or (now or time.time()) - s[1] > SLOW_MAX_AGE_S:
            return None
        f = self.hsig[asset].sigma(self.cfg.lock.min_sigma_s)
        return max(s[0], f or 0.0)

    async def slow_sigma_loop(self):
        n = int(round(self.cfg.lock.slow_sigma_h * 60))
        while self.alive():
            for a in self.cfg.lock.assets:
                try:
                    s = minute_sigma(await asyncio.to_thread(fetch_minute_closes, a, n))
                    if s:
                        self.slow[a] = (s, time.time())
                except Exception as e:  # noqa: BLE001
                    log.warning("minute klines %s: %s", a, e)
            await asyncio.sleep(60)

    def _update_sigma(self):
        """The one-hour 1 s sigma from the Binance mid of every completed second (the Chainlink sigma of LockBot is not used)."""
        now_sec = now_ms() // 1000
        for a, h in list(self.hsig.items()):
            mids = self.st.prices[a].bn_sec_mid
            if h.last_sec is not None and now_sec - h.last_sec > 3600:       # an hour without Binance: start over
                h = self.hsig[a] = HourSigma(self.cfg.lock.sigma_window_s)
            s0 = h.last_sec + 1 if h.last_sec is not None else now_sec - 5
            for s in range(max(s0, now_sec - 4000), now_sec - 1):
                v = mids.get(s)
                if v is not None:
                    h.on_print(s, v)

    # ---------------------------------------------------------------- state
    def _save_state(self):
        p = self._state_path()
        if not p:
            return
        d = dict(self.risk)
        d["open"] = self.entries
        d["settled"] = d["settled"][-500:]
        d["hsigma"] = {a: {**o.to_dict(), "saved": time.time()} for a, o in self.hsig.items() if o.last_sec is not None}
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w") as f:
            json.dump(d, f)
        os.replace(tmp, p)

    # ---------------------------------------------------------------- discovery
    def _add_markets(self, asset, markets):
        for m in markets:
            if m["closed"] or not m["accepting"] or not m["end"]:
                continue
            key = above_key(asset, m["k"], m["end"] - DAY)
            self.meta[key] = m

    async def discover_loop(self):
        c = self.cfg.lock
        while self.alive():
            now = time.time()
            for a in c.assets:
                for d in (0, 1):                     # the events of today and tomorrow (UTC dates)
                    slug = above_slug(a, now + d * DAY)
                    if now - self.events_t.get(slug, -1e18) < EVENT_REFRESH_S:
                        continue
                    self.events_t[slug] = now
                    try:
                        ms = parse_above_event(await asyncio.to_thread(fetch_event, slug))
                    except Exception as ex:  # noqa: BLE001
                        log.warning("discover %s: %s", slug, ex)
                        self.events_t[slug] = now - EVENT_REFRESH_S + 60      # try again in a minute
                        continue
                    ms = [m for m in ms if m["end"] > now]
                    if ms:
                        self._add_markets(a, ms)
                        ks = sorted(m["k"] for m in ms)
                        if self.event_ks.get(slug) != ks:                    # journalled when the list of strikes changes
                            self.event_ks[slug] = ks
                            self.j.log("above_event", slug=slug, end=ms[0]["end"], strikes=ks, fee_rate=ms[0]["fee_rate"],
                                       tick=ms[0]["tick"])
            # books only from a minute before the zone to the end
            for key, m in list(self.meta.items()):
                a = key.split("@", 1)[0]
                rel = now - (m["end"] - 300)
                if c.rel_lo - 60 <= rel < 305 and key not in self.st.windows:
                    self.st.add_window(AboveWindow(asset=a, start=m["end"] - DAY, slug=m["slug"], condition_id=m["condition_id"],
                                                   token_up=m["token_yes"], token_down=m["token_no"], end=m["end"],
                                                   tick=m["tick"], min_size=m["min_size"], k=m["k"]))
                if rel >= 305 and key in self.st.windows:
                    self.st.drop_window(key)
                if rel > 900 and key not in self.entries:
                    self.meta.pop(key, None)
                    self.next_try.pop(key, None)
                    self.last_why.pop(key, None)
            for s in [s for s, t in self.events_t.items() if now - t > 2 * DAY]:
                del self.events_t[s]
                self.event_ks.pop(s, None)
            for f in self.feeds.values():
                await f.sync()
            await asyncio.sleep(5)

    # ---------------------------------------------------------------- decisions
    async def decide_once(self, now):
        c = self.cfg.lock
        ok, why_risk = self.can_enter()
        cands = []
        for key, w in list(self.st.windows.items()):
            rel = now / 1000 - self.anchor(w.start)
            if not (c.rel_lo <= rel <= c.rel_hi):
                continue
            if key in self.busy or len(self.entries.get(key, [])) >= c.max_entries_per_window:
                continue
            if now < self.next_try.get(key, 0):
                continue
            px = self.st.prices[w.asset]
            if now - px.bn_last_rx > c.bn_max_age_ms:
                self._why(key, "bn_stale")
                continue
            sig, ctx = decide_above(c, w.end, w.k, now, px.bn_mid(), self.sigma(w.asset, now / 1000),
                                    px.bn_mid_at(now - 1000), px.bn_mid_at(now - 3000),
                                    self._book_ask(w.token_up), self._book_ask(w.token_down))
            if not sig:
                self._why(key, ctx.get("why"), ctx)
                continue
            self.stats["signals"] += 1
            if not ok:
                self._why(key, "risk:" + why_risk, ctx)
                continue
            shares = min(c.shares, math.floor(self.cfg.risk.max_usd_per_entry / sig["limit"] * 100) / 100)
            cands.append((sig["z"], w, sig, shares, ctx))
        for _, w, sig, shares, ctx in sorted(cands, key=lambda x: -x[0]):           # the surest strike first
            need = shares * sig["limit"]
            n_max = self.cfg.risk.max_open_entries
            if (n_max and self.open_windows() + len(self.pending) >= n_max) or shares < 1 or \
                    self.open_cost() + sum(self.pending.values()) + need > self.cfg.risk.max_open_usd + 1e-9:
                self.stats["skipped_risk"] += 1
                self._why(w.key, "risk:max_open", ctx)
                continue
            self.busy.add(w.key)
            self.pending[w.key] = need
            asyncio.get_running_loop().create_task(self._execute(w, sig, shares, {**ctx, "t_dec": now}))

    async def _execute(self, w, sig, shares, ctx):
        n0 = len(self.entries.get(w.key, []))
        await super()._execute(w, sig, shares, ctx)
        if len(self.entries.get(w.key, [])) > n0 and self.cfg.lock.fair_gap_s > 0:
            self.next_try[w.key] = now_ms() + int(self.cfg.lock.fair_gap_s * 1000)     # the next entry of this strike: later

    # ---------------------------------------------------------------- settlement
    def _provisional_close(self, key, close):
        """Our result from the resolving Binance close (Yes iff close > K), minutes or hours before Gamma: a loss counts at once
        and the entry stops counting as open risk."""
        if key in self.risk["provisional"] or key in self.risk["settled"]:
            return
        _, K, _ = parse_key(key)
        yes = close > K
        pnl = sum(((e["shares"] if (e["side"] == "U") == yes else 0.0) - e["cost"] - e["fee"]) for e in self.entries.get(key, []))
        self.risk["provisional"][key] = round(pnl, 6)
        self.j.log("provisional", key=key, winner="Up" if yes else "Down", pnl=round(pnl, 4), close=close, K=K)
        self._save_state()

    def _settle_markets(self, keys, markets):
        """Settle the open windows of `keys` whose market (same strike) is resolved in `markets` (parse_above_event)."""
        for key in keys:
            _, K, _ = parse_key(key)
            m = next((m for m in markets if abs(m["k"] - K) <= 1e-9 * max(1.0, K)), None)
            if m and m["winner"] and key in self.entries:
                self._settle(key, "Up" if m["winner"] == "Yes" else "Down")     # U = Yes, D = No

    async def settle_loop(self):
        while self.alive():
            now = time.time()
            by_slug = {}
            for key in list(self.entries):
                a, K, start = parse_key(key)
                end = start + DAY
                if now < end + 3:
                    continue
                if key not in self.risk["provisional"] and now - self.prov_t.get(key, 0) >= 20:
                    self.prov_t[key] = now
                    try:
                        close = await asyncio.to_thread(fetch_resolution_close, a, end)
                        if close is not None:
                            self._provisional_close(key, close)
                    except Exception as ex:  # noqa: BLE001
                        log.warning("resolution close %s: %s", key, ex)
                if now < end + 60:
                    continue
                if now > end + SETTLE_GIVE_UP_S and key not in self.timeouts:
                    self.timeouts.add(key)
                    self.j.log("settle_timeout", key=key)
                by_slug.setdefault(above_slug(a, end), []).append(key)
            for slug, keys in by_slug.items():
                if now - self.gamma_t.get(slug, -1e18) < GAMMA_POLL_S:
                    continue
                self.gamma_t[slug] = now
                try:
                    self._settle_markets(keys, parse_above_event(await asyncio.to_thread(fetch_event, slug)))
                except Exception as ex:  # noqa: BLE001
                    log.warning("settle %s: %s", slug, ex)
            await asyncio.sleep(10)

    # ---------------------------------------------------------------- status / run
    async def status_loop(self):
        while self.alive():
            await asyncio.sleep(30)
            now = time.time()
            sg = {a: round((self.sigma(a, now) or 0) * 1e4, 3) for a in self.cfg.lock.assets}
            slow = {a: round(s[0] * 1e4, 3) for a, s in self.slow.items()}
            fast = {a: round((h.sigma(self.cfg.lock.min_sigma_s) or 0) * 1e4, 3) for a, h in self.hsig.items()}
            self.stats["gc_max_ms"], GC_PAUSE["max_ms"] = round(GC_PAUSE["max_ms"], 1), 0.0
            log.info("day=%+.2f open=$%.2f stats=%s sigma_bp=%s windows=%d", self.day_pnl(), self.open_cost(), self.stats, sg,
                     len(self.st.windows))
            self.j.log("status", pnl=round(self.day_pnl(), 4), open_worst=round(self.open_cost(), 4), stats=dict(self.stats),
                       sigma_bp=sg, slow_bp=slow, fast_bp=fast, windows=len(self.st.windows))
            self.stats["lag_max_ms"] = self.stats["decide_max_ms"] = 0
            self._save_state()

    async def run(self):
        await self.broker.start()
        self.j.log("start", mode=self.broker.mode, config=asdict(self.cfg))
        if self.killed_for_good():
            self.j.log("kill_restart", reason=self.risk.get("kill_reason"), pnl_day=round(self.day_pnl(), 4))
            self._save_state()
            await self.broker.stop()
            return
        self.j.log("gc_freeze", frozen=freeze_gc())
        self._bg.add(asyncio.get_running_loop().create_task(self._refreeze()))
        tasks = [asyncio.create_task(x) for x in (
            self.discover_loop(), binance_feed(self.st, self.alive), self.slow_sigma_loop(), self.decide_loop(),
            self.status_loop(), self.lag_loop())]
        tasks += [asyncio.create_task(f.run()) for f in self.feeds.values()]
        settle = asyncio.create_task(self.settle_loop())
        try:
            while self.alive():
                await asyncio.sleep(1)
                dead = [t for t in tasks if t.done() and t.exception()]
                if dead:
                    raise dead[0].exception()
        finally:
            # A daily market resolves hours after an entry: nothing to wait for here. The open entries stay in the state file
            # and the next start settles them (provisional from Binance, final from Gamma).
            self._stop = True
            for t in tasks + [settle]:
                t.cancel()
            self._save_state()
            self.j.log("stopped", pnl=round(self.day_pnl(), 4), stats=dict(self.stats))
            await self.broker.stop()
            self.j.log("final", pnl=round(self.day_pnl(), 4), open=len(self.entries))
