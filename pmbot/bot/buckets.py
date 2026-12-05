"""The 12:00 ET range buckets "What price will <coin> be on <date>?" ("Диапазоны", reports/121): PAPER only.

Every day Polymarket lists, per coin, ~11 mutually exclusive markets "Will the price of Bitcoin be between $52,000 and $54,000 on
December 4?" (event slug "bitcoin-price-on-december-4-2026", neg-risk, the lowest bucket "<50,000", the highest ">68,000", listed a week
ahead). They resolve by the SAME Binance 1-minute candle as the daily "above K" markets of "Дневной порог" (pmbot/bot/above.py: the
candle closing at 12:00 ET, endDate 17:00 UTC in winter); a close exactly on a boundary goes to the higher bracket, so a bucket is
[lo, hi). Checked: the close of the second before endDate is in the winning bucket in 704 of 704 BTC / ETH buckets of 4 Nov - 5 Dec.

Rule (the same "decided outcome" model as AboveBot): with S = Binance mid, tau = seconds to the end and sigma as AboveBot's,
  inside a bucket:  z = min(ln(S / lo), ln(hi / S)) / (sigma sqrt(tau))  -> YES is decided when z >= z_min;
  outside it:       z = ln(lo / S) or ln(S / hi) over the same            -> NO is decided when z >= z_min;
buy that side at an ask of ask_lo..a_max in the last 2 hours, up to max_entries_per_window entries per bucket, fair_gap_s apart, held to
resolution. Public taker buys of 4 Nov - 5 Dec, the first qualifying one per bucket (an upper bound: we would have to be first), last 2 h,
asks 0.95-0.99: z >= 2.5 -> 99 buckets, 0 lost, +1.79 c a share; z >= 3 -> 51, 0 lost, +1.47 c; all buys at z 1-2 lost 3.7 % (-1.0 c).

Keys "btc#50000_52000-<start>" ("inf" for the open top bucket, start = end - 86400 as in AboveBot), U = YES, D = NO.
"""
import asyncio
import json
import logging
import math
import re
import time
from dataclasses import dataclass

from ..gamma import fetch_event
from .above import (AboveBot, COIN_NAME, DAY, EVENT_REFRESH_S, GAMMA_POLL_S, MONTHS, SETTLE_GIVE_UP_S, fetch_resolution_close,
                    iso_ts)
from .state import Window

log = logging.getLogger("pmbot.buckets")


def range_slug(asset, ts):
    """Slug of the range event of the UTC date of `ts` (12:00 ET is 16:00-17:00 UTC, the same calendar day)."""
    g = time.gmtime(ts)
    return f"{COIN_NAME[asset]}-price-on-{MONTHS[g.tm_mon - 1]}-{g.tm_mday}-{g.tm_year}"


def bucket_of(title):
    """'<50,000' -> (0, 50000); '50,000-52,000' -> (50000, 52000); '>68,000' -> (68000, inf); None when it is not a bucket."""
    t = str(title or "").replace(",", "").replace("$", "").strip()
    n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)]
    if t.startswith("<") and len(n) == 1:
        return 0.0, n[0]
    if t.startswith(">") and len(n) == 1:
        return n[0], math.inf
    if len(n) == 2 and 0 < n[0] < n[1]:
        return n[0], n[1]
    return None


def parse_range_event(e):
    """The buckets of a range event: [{slug, condition_id, lo, hi, token_yes, token_no, end, tick, min_size, fee_rate, closed,
    accepting, winner}]."""
    out = []
    for m in (e or {}).get("markets") or []:
        try:
            outs = json.loads(m["outcomes"])
            toks = json.loads(m["clobTokenIds"])
            yes = outs.index("Yes")
            end = iso_ts(m.get("endDate") or e.get("endDate"))
        except (KeyError, ValueError, TypeError):
            continue
        b = bucket_of(m.get("groupItemTitle"))
        if b is None or len(toks) != 2:
            continue
        winner = None
        try:
            prices = json.loads(m.get("outcomePrices") or "[]")
            if m.get("closed") and len(prices) == 2 and float(prices[yes]) in (0.0, 1.0):
                winner = "Yes" if float(prices[yes]) == 1.0 else "No"
        except (ValueError, TypeError):
            pass
        out.append({"slug": e.get("slug"), "condition_id": m.get("conditionId"), "lo": b[0], "hi": b[1], "token_yes": toks[yes],
                    "token_no": toks[1 - yes], "end": end, "tick": float(m.get("orderPriceMinTickSize") or 0.001),
                    "min_size": float(m.get("orderMinSize") or 5), "fee_rate": (m.get("feeSchedule") or {}).get("rate"),
                    "closed": bool(m.get("closed")), "accepting": m.get("acceptingOrders") is not False, "winner": winner})
    return out


def range_key(asset, lo, hi, start):
    return f"{asset}#{lo:.10g}_{'inf' if math.isinf(hi) else f'{hi:.10g}'}-{int(start)}"


def parse_range_key(key):
    """'btc#50000_52000-1764694800' -> ('btc', 50000.0, 52000.0, 1764694800)."""
    head, start = key.rsplit("-", 1)
    asset, b = head.split("#", 1)
    lo, hi = b.split("_", 1)
    return asset, float(lo), math.inf if hi == "inf" else float(hi), int(start)


def in_bucket(close, lo, hi):
    return lo <= close < hi


@dataclass
class RangeWindow(Window):
    lo: float = 0.0
    hi: float = math.inf

    @property
    def key(self):
        return range_key(self.asset, self.lo, self.hi, self.start)


def decide_range(c, end, lo, hi, now_ms_, S, sigma, bn_1s, bn_3s, ask_yes, ask_no):
    """The rule for one bucket [lo, hi) (module doc). Returns (signal or None, ctx); signal = dict(side "U" (YES) / "D" (NO), limit,
    ask, p, z). rel is measured from end - 300 as in every lock zone."""
    now_s = now_ms_ / 1000.0
    rel = now_s - (end - 300)
    ctx = {"rel": round(rel, 2), "lo": lo, "hi": None if math.isinf(hi) else hi}
    if not (c.rel_lo <= rel <= c.rel_hi):
        return None, {**ctx, "why": "time"}
    if not sigma:
        return None, {**ctx, "why": "no_sigma"}
    if not S or not bn_1s or not bn_3s:
        return None, {**ctx, "why": "no_binance"}
    tau = max(end - now_s, 1.0)
    d = sigma * math.sqrt(tau)
    to_lo = math.log(S / lo) if lo > 0 else math.inf          # > 0 above lo
    to_hi = math.log(hi / S) if math.isfinite(hi) else math.inf  # > 0 below hi
    inside = to_lo >= 0 and to_hi > 0
    if inside:
        z = min(to_lo, to_hi) / d
        side, good = "U", (1.0 if to_lo < to_hi else -1.0)  # a move away from the nearer edge is good for YES
    else:
        z = max(-to_lo if lo > 0 else -math.inf, -to_hi if math.isfinite(hi) else -math.inf) / d
        side, good = "D", (-1.0 if to_lo < 0 else 1.0)      # below the bucket: down is good for NO; above it: up
    mv1 = math.log(S / bn_1s) * 1e4
    mv3 = math.log(S / bn_3s) * 1e4
    ctx.update(side=side, z=round(z, 3), tau=round(tau, 1), sigma_bp=round(sigma * 1e4, 4), mv1=round(mv1, 3), mv3=round(mv3, 3))
    if z < c.z_min:
        return None, {**ctx, "why": "z"}
    if -good * mv1 > c.adv1_bp or -good * mv3 > c.adv3_bp:
        return None, {**ctx, "why": "binance_against"}
    if abs(mv1) > c.jump_bp:
        return None, {**ctx, "why": "binance_jump"}
    ask = ask_yes if side == "U" else ask_no
    if not ask:
        return None, {**ctx, "why": "no_ask"}
    a = ask[0]
    ctx.update(ask=a, ask_sz=ask[1], limit=c.a_max)
    if a < c.ask_lo - 1e-9:
        return None, {**ctx, "why": "ask_too_low"}
    if a > c.a_max + 1e-9:
        return None, {**ctx, "why": "ask_too_high"}
    p = 0.5 * math.erfc(-z / math.sqrt(2))                    # one-sided Gaussian reading of z, for the journal only
    return {"side": side, "limit": c.a_max, "ask": a, "p": round(p, 6), "z": round(z, 3)}, ctx


class RangeBot(AboveBot):
    """lock.zone = "range": the 12:00 ET range buckets (module doc). Paper only (load_lock_config refuses live)."""

    # ---------------------------------------------------------------- discovery
    def _add_markets(self, asset, markets):
        for m in markets:
            if m["closed"] or not m["accepting"] or not m["end"]:
                continue
            self.meta[range_key(asset, m["lo"], m["hi"], m["end"] - DAY)] = m

    async def discover_loop(self):
        c = self.cfg.lock
        while self.alive():
            now = time.time()
            for a in c.assets:
                for d in (0, 1):
                    slug = range_slug(a, now + d * DAY)
                    if now - self.events_t.get(slug, -1e18) < EVENT_REFRESH_S:
                        continue
                    self.events_t[slug] = now
                    try:
                        ms = parse_range_event(await asyncio.to_thread(fetch_event, slug))
                    except Exception as ex:  # noqa: BLE001
                        log.warning("discover %s: %s", slug, ex)
                        self.events_t[slug] = now - EVENT_REFRESH_S + 60
                        continue
                    ms = [m for m in ms if m["end"] > now]
                    if ms:
                        self._add_markets(a, ms)
                        bs = sorted([m["lo"], None if math.isinf(m["hi"]) else m["hi"]] for m in ms)
                        if self.event_ks.get(slug) != bs:
                            self.event_ks[slug] = bs
                            self.j.log("range_event", slug=slug, end=ms[0]["end"], buckets=bs, fee_rate=ms[0]["fee_rate"])
            for key, m in list(self.meta.items()):
                a = key.split("#", 1)[0]
                rel = now - (m["end"] - 300)
                if c.rel_lo - 60 <= rel < 305 and key not in self.st.windows:
                    self.st.add_window(RangeWindow(asset=a, start=m["end"] - DAY, slug=m["slug"], condition_id=m["condition_id"],
                                                   token_up=m["token_yes"], token_down=m["token_no"], end=m["end"], tick=m["tick"],
                                                   min_size=m["min_size"], lo=m["lo"], hi=m["hi"]))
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
            if key in self.busy or len(self.entries.get(key, [])) >= c.max_entries_per_window or now < self.next_try.get(key, 0):
                continue
            px = self.st.prices[w.asset]
            if now - px.bn_last_rx > c.bn_max_age_ms:
                self._why(key, "bn_stale")
                continue
            sig, ctx = decide_range(c, w.end, w.lo, w.hi, now, px.bn_mid(), self.sigma(w.asset, now / 1000),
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
        for _, w, sig, shares, ctx in sorted(cands, key=lambda x: -x[0]):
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

    # ---------------------------------------------------------------- settlement
    def _provisional_close(self, key, close):
        if key in self.risk["provisional"] or key in self.risk["settled"]:
            return
        _, lo, hi, _ = parse_range_key(key)
        yes = in_bucket(close, lo, hi)
        pnl = sum(((e["shares"] if (e["side"] == "U") == yes else 0.0) - e["cost"] - e["fee"]) for e in self.entries.get(key, []))
        self.risk["provisional"][key] = round(pnl, 6)
        self.j.log("provisional", key=key, winner="Up" if yes else "Down", pnl=round(pnl, 4), close=close, lo=lo,
                   hi=None if math.isinf(hi) else hi)
        self._save_state()

    def _settle_markets(self, keys, markets):
        for key in keys:
            _, lo, hi, _ = parse_range_key(key)
            m = next((m for m in markets if abs(m["lo"] - lo) <= 1e-9 * max(1.0, lo)
                      and (m["hi"] == hi or abs(m["hi"] - hi) <= 1e-9 * max(1.0, hi))), None)
            if m and m["winner"] and key in self.entries:
                self._settle(key, "Up" if m["winner"] == "Yes" else "Down")

    async def settle_loop(self):
        while self.alive():
            now = time.time()
            by_slug = {}
            for key in list(self.entries):
                a, _, _, start = parse_range_key(key)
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
                by_slug.setdefault(range_slug(a, end), []).append(key)
            for slug, keys in by_slug.items():
                if now - self.gamma_t.get(slug, -1e18) < GAMMA_POLL_S:
                    continue
                self.gamma_t[slug] = now
                try:
                    self._settle_markets(keys, parse_range_event(await asyncio.to_thread(fetch_event, slug)))
                except Exception as ex:  # noqa: BLE001
                    log.warning("settle %s: %s", slug, ex)
            await asyncio.sleep(10)
