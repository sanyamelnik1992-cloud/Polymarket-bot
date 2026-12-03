"""Мейкер v7, the resting LADDER (reports/112, owner 3 Dec: "почему мы не успеваем? ты можешь сказать как успевать?" - "брат делай").
PAPER ONLY, on the honest paper broker (pmbot/bot/paper.py HonestPaperBroker, reports/110).

Why the live maker was late (reports/110): the taker's order waits 250 ms at the exchange; our pull took 0.8-1.2 s:
  * +0.3 s: we watched Binance SPOT, the perpetuals move first            -> lock.fair_feed = "futures" (fair value, gate and pull)
  * +0.2-0.6 s: half of our shares were bought within a second of an order's answer: the bid was re-placed all the time (86 % of the
    cancels were requotes, a bid rested 0.4 s) and a bid in flight cannot be cancelled -> bids are placed once and REST
  * one request per bid                                                    -> every pull is ONE cancel call for all the bids it takes

The rule. Each side of a window keeps len(maker.ladder_k) bids ("rungs"). Rung i rests `depth_i` under the side's reference price
(min(fair value, book mid), as v2 / v3):
    depth_i = max(maker.ladder_min[i], maker.ladder_k[i] x the fair value's one-second move)     (the unit of v3's k_time)
so the ladder is wide where and when the price moves fast (the centre of the book, the last minute, a turbulent spell) and narrow
where it is slow. A resting rung is NOT moved while the reference stays inside its band:
    pulled at once   when the reference came closer than ladder_in x depth_i (the price came to us: that fill is the toxic one);
    re-placed nearer only after the reference stayed farther than (1 + ladder_out) x depth_i for ladder_up_s seconds (no chasing).
"The reference" in both rules is lowered first by what the signal moved AGAINST the side over the last ladder_look_s seconds, in
fair-value terms (a move that is still coming: our pull needs up to a second): a fast move pulls the rungs before the price is there,
a slow drift does not touch them, and the measure scales with the market by itself. A fixed gate (maker.gate_bp, off in v7) pulled
resting rungs every few seconds in the first smoke run. A rung that was filled or pulled as too close is not placed again for
ladder_refill_s seconds. A side is pulled whole (one call) by a jump (both sides, pause_s), by the gate when gate_bp > 0, at its
inventory limits (max_side_shares counts the resting rungs too, max_unpaired) and outside [p_lo, p_hi] / [rel_lo, rel_hi].
Bids are `shares` each, post-only, never above the best ask - 1 c, never two at one price; the missing rungs of a side go out in ONE
request (broker.place_many). Fills, markouts, settlement, risk and the journal are FairMaker's; `mm_quote` carries `rung` and `depth`,
`mm_cancel` carries `rung` and `why` ("near" / "far" are requotes).
"""
import math

from ..lockmodel import EARLY_AVG_VAR
from .fairmaker import LATE_HOLD_MS, MIN_BID, FairMaker
from .lock import tick_floor
from .state import now_ms


class LadderMaker(FairMaker):
    """FairMaker with several resting bids a side. `mm_bids` is keyed (window key, side, rung)."""

    def __init__(self, cfg, mm, journal, broker=None, live=None):
        if not mm.ladder_k:
            raise ValueError("LadderMaker needs maker.ladder_k")
        super().__init__(cfg, mm, journal, broker=broker, live=live)
        if self.live:
            raise ValueError("the ladder is paper only (reports/112)")
        self._cool = {}            # (key, side, rung) -> ms: not placed again before (a fill, a pull as too close)
        self._far = {}             # (key, side, rung) -> ms since the rung is too far from the reference
        self.stats.update(rungs=0, near=0, far=0)

    # ---------------------------------------------------------------- model
    def one_sec_move(self, asset, z, tau0):
        """The fair value's expected move in one second, in probability (FairMaker.spread_floor without k_time): phi(z) /
        sqrt(tau0 + 19.5), times max(1, 10-min sigma / 1-h sigma) with maker.vol_ratio."""
        if z is None or tau0 is None:
            return 0.0
        mv = math.exp(-0.5 * z * z) / math.sqrt(2 * math.pi) / math.sqrt(max(tau0, 0.0) + EARLY_AVG_VAR)
        if self.mm.vol_ratio:
            o = self.bsig.get(asset)
            s1h = o.sigma() if o is not None else None
            s10 = o.sigma_recent(60) if o is not None else None
            if s1h and s10:
                mv *= max(1.0, s10 / s1h)
        return mv

    def depths(self, move):
        m = self.mm
        return [max(float(lo), float(k) * move) for k, lo in zip(m.ladder_k, m.ladder_min)]

    # ---------------------------------------------------------------- orders
    def _rungs(self, key, side):
        return {k[2]: b for k, b in self.mm_bids.items() if k[0] == key and k[1] == side}

    async def _cancel_sides(self, key, sides, now, why, only=None):
        """ONE cancel call for every rung of the window's sides (only = the rungs to take). Returns (ok, late) like FairMaker."""
        ks = [k for k in list(self.mm_bids) if k[0] == key and k[1] in sides and (only is None or k[2] in only)]
        bs = [(k, self.mm_bids.pop(k)) for k in ks]            # claim first: the urgent guard and the pass may both pull
        if not bs:
            return True, False
        before = {s: self._side_held(key, s) for s in sides}
        try:
            late = await self.broker.cancel([b["oid"] for _, b in bs], now)
        except Exception as e:  # noqa: BLE001
            for k, b in bs:
                self.mm_bids.setdefault(k, b)
            self.j.log("error", where="mm_cancel", error=str(e)[:200], key=key, why=why)
            return False, True
        group = "requote" if why in ("near", "far") else why
        for k, b in bs:
            self.stats["cancels"] += 1
            self._note("cancel", group)
            self._far.pop(k, None)
            self.j.log("mm_cancel", key=key, side=k[1], rung=k[2], why=why, price=b["price"])
        if late and self.timed:
            for k, b in bs:
                if b["oid"] in late and self._side_held(key, k[1]) <= before[k[1]] + 1e-9:
                    self._late[(key, k[1])] = (now_ms() + LATE_HOLD_MS, before[k[1]])
                    self.j.log("mm_late_hold", key=key, side=k[1], have=before[k[1]], hold_ms=LATE_HOLD_MS)
        return True, bool(late)

    async def _on_stopping(self):
        for key in sorted({k[0] for k in self.mm_bids}):
            await self._mm_pull(key, now_ms(), "stop")

    def _on_mm_fill(self, fill):
        """FairMaker's bookkeeping needs the bid under (key, side): lend it the filled rung for the call."""
        key, side = fill["key"], fill["side"]
        rk = next((k for k, b in self.mm_bids.items() if b["oid"] == fill["order_id"]), None)
        b = self.mm_bids.get(rk) if rk else None
        if b is not None:
            self.mm_bids[(key, side)] = b
        try:
            super()._on_mm_fill(fill)
        finally:
            self.mm_bids.pop((key, side), None)
            if rk is not None:
                if b["size"] <= 1e-9:
                    self.mm_bids.pop(rk, None)
                self._cool[rk] = now_ms() + int(self.mm.ladder_refill_s * 1000)      # the fill itself says: pressure on this side

    # ---------------------------------------------------------------- the decision pass
    async def decide_once(self, now):
        c, m = self.cfg.lock, self.mm
        ok, why_risk = self.can_enter()
        bstats = getattr(self.broker, "stats", None)
        if bstats:
            self.stats["ex"] = dict(bstats)
        self._markouts(now)
        pump = getattr(self.broker, "pump", None)
        if pump:
            pump(now)
        for key, w in list(self.st.windows.items()):
            rel = now / 1000.0 - self.anchor(w.start)
            if not c.rel_lo <= rel <= c.rel_hi:
                await self._mm_pull(key, now, "time")
                continue
            if not ok:
                await self._mm_pull(key, now, "risk:" + why_risk)
                continue
            if now - self.st.feed_alive.get("binance", 0) > c.bn_max_age_ms or (
                    self.fut and now - self.st.feed_alive.get("binance_fut", 0) > c.bn_max_age_ms):
                await self._mm_pull(key, now, "bn_stale")
                continue
            if now - self.st.feed_alive["clob"].get(w.asset, 0) > c.book_max_age_ms:
                await self._mm_pull(key, now, "book_stale")
                continue
            pu, S, z, tau0 = self.fair_parts(key, w, now)
            if pu is None:
                await self._mm_pull(key, now, S)
                continue
            self.strike(key, w.asset, w.start)
            if now - self._fv_t.get(key, 0) >= 5000:
                bu = self.st.books.get(w.token_up)
                if bu is not None and bu.bids and bu.asks:
                    self._fv_t[key] = now
                    self.j.log("fv", key=key, mid=round((max(bu.bids) + min(bu.asks)) / 2, 4), p=round(pu, 4))
            self._react_mid[w.asset] = S
            jump, lim = self.jump_bp(w.asset, now), self.pull_limit_bp(w.asset)
            if jump >= lim:
                if now >= self.pause_until.get(w.asset, 0):
                    self.stats["pulls"] += 1
                    self.j.log("mm_pull", asset=w.asset, key=key, move_bp=round(jump, 3), limit_bp=round(lim, 3), rel=round(rel, 1))
                self.pause_until[w.asset] = now + int(m.pause_s * 1000)
            if now < self.pause_until.get(w.asset, 0):
                await self._mm_pull(key, now, "pause")
                continue
            depths = self.depths(self.one_sec_move(w.asset, z, tau0))
            sg = self.bsig[w.asset].sigma(c.fair_min_sigma_s)
            # fair value per bp of the signal: phi(z) / (sigma_bp x sqrt(tau0 + 19.5))
            dp_bp = (math.exp(-0.5 * z * z) / math.sqrt(2 * math.pi) / math.sqrt(max(tau0, 0.0) + EARLY_AVG_VAR) / (sg * 1e4)) if sg else 0.0
            up, dn = self.held(key)
            for side, p, token, other, have, long_by in (("U", pu, w.token_up, w.token_down, up, up - dn),
                                                         ("D", 1.0 - pu, w.token_down, w.token_up, dn, dn - up)):
                await self._side(key, w, side, p, token, other, have, long_by, depths, dp_bp, rel, now)
        for key in sorted({k[0] for k in self.mm_bids if k[0] not in self.st.windows}):
            await self._mm_pull(key, now, "window_gone")
        for store in (self._late, self._cool, self._far):
            for k in [k for k in store if k[0] not in self.st.windows]:
                store.pop(k, None)
        gc_ = getattr(self.broker, "gc", None)
        if gc_:
            gc_(now)

    async def _side(self, key, w, side, p, token, other, have, long_by, depths, dp_bp, rel, now):
        m = self.mm
        ask = self._book_ask(token)
        ref = p
        if m.ref == "min" and ask:
            mid = self._mid_wo_own(token, other)
            if mid is not None:
                ref = min(p, mid)
        mine = self._rungs(key, side)
        resting = getattr(self.broker, "is_resting", None)
        if resting:
            for i, b in list(mine.items()):
                if not resting(b["oid"]):                      # gone at the exchange (refused late, expired)
                    self.mm_bids.pop((key, side, i), None)
                    mine.pop(i)
        block = None
        if not m.p_lo <= ref <= m.p_hi:
            block = "price"
        elif have >= m.max_side_shares - 1e-9:
            block = "side_full"
        elif long_by >= m.max_unpaired - 1e-9:
            block = "unpaired"
        elif self.gate_blocks(w.asset, side):
            block = "gate"
        else:
            hold = self._late.get((key, side))
            if hold is not None:
                if have > hold[1] + 1e-9 or now >= hold[0]:
                    self._late.pop((key, side), None)
                else:
                    block = "late_fill"
        if block:
            if mine:
                await self._cancel_sides(key, (side,), now, block)
            return
        skew = m.skew_c * max(0.0, long_by) / m.shares         # the long side bids lower, like FairMaker.discount
        mv = self.move_toward_bp(w.asset, side, int(m.ladder_look_s * 1000)) if m.ladder_look_s > 0 else None
        eff = ref - dp_bp * max(0.0, -(mv or 0.0))             # the reference less the move against the side that is still coming
        # 1. the price came to a rung (or is coming fast): pull it now, in one call with the others it came to
        near = [i for i, b in mine.items() if eff - b["price"] < m.ladder_in * depths[i]]
        if near:
            self.stats["near"] += len(near)
            for i in near:
                self._cool[(key, side, i)] = now + int(m.ladder_refill_s * 1000)
            await self._cancel_sides(key, (side,), now, "near", only=set(near))
            return                                             # decide the rest next pass, on the new position and prices
        # 2. the price left a rung behind for a while: bring it nearer (never at once: no chasing)
        far = []
        for i, b in mine.items():
            k = (key, side, i)
            if ref - b["price"] > (1.0 + m.ladder_out) * depths[i] + skew:
                since = self._far.setdefault(k, now)
                if now - since >= m.ladder_up_s * 1000:
                    far.append(i)
            else:
                self._far.pop(k, None)
        if far:
            self.stats["far"] += len(far)
            await self._cancel_sides(key, (side,), now, "far", only=set(far))
            return
        # 3. the missing rungs, in one request
        room = m.max_side_shares - have - sum(b["size"] for b in mine.values())
        taken = {round(b["price"], 2) for b in mine.values()}
        book = self.st.books.get(token)
        todo = []
        for i, depth in enumerate(depths):
            if i in mine or now < self._cool.get((key, side, i), 0):
                continue
            if room < m.shares - 1e-9:
                break
            b = round(tick_floor(eff - depth - skew, 0.01), 2)
            if ask and b >= ask[0] - 1e-9:
                b = round(tick_floor(ask[0] - 0.01, 0.01), 2)
            if b < MIN_BID or b in taken or eff - b < m.ladder_in * depth:
                continue
            if self.exposure() + (len(todo) + 1) * b * m.shares > self.cfg.risk.max_open_usd + 1e-9:
                self.stats["skipped_risk"] += 1
                break
            todo.append((i, depth, b, book.bids.get(b, 0.0) if book else 0.0))
            taken.add(b)
            room -= m.shares
        if not todo:
            return
        many = getattr(self.broker, "place_many", None)
        if many:
            oids = await many([(token, key, side, b, m.shares, q) for _, _, b, q in todo], now)
        else:
            oids = [await self.broker.place(token, key, side, b, m.shares, now, queue_ahead=q, end_s=w.end) for _, _, b, q in todo]
        up, dn = self.held(key)
        for (i, depth, b, q), oid in zip(todo, oids):
            if oid is None:
                continue
            self.mm_bids[(key, side, i)] = {"oid": oid, "price": b, "size": m.shares, "token": token, "p": p, "t": now}
            self.stats["quotes"] += 1
            self.stats["rungs"] += 1
            self._note("quote", key)
            self.j.log("mm_quote", key=key, side=side, rung=i, depth=round(depth, 4), price=b, size=m.shares, p=round(p, 4),
                       ref=round(ref, 4), eff=round(eff, 4), q=round(q, 1), bb=book.best_bid() if book is not None else None,
                       ba=ask[0] if ask else None, rel=round(rel, 1), up=up, dn=dn, re=False, fav=bool(p >= m.fav_p), fl=0.0)
