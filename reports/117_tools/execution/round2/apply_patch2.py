# part 2: the ladder (gate, guard, task cancel, logging), the unit's config / service, the registrations done for v7e / v7f in 5909bde
import re
R='/private/tmp/claude-501/s/439239089489/scratchpad/debate/execution/round2/v8repo/'
def rd(p): return open(R+p).read()
def wr(p,s): open(R+p,'w').write(s)
def sub(path, old, new, count=1):
    s=rd(path); assert s.count(old)==count, (path, old[:70], s.count(old)); wr(path, s.replace(old,new))
L='pmbot/bot/laddermaker.py'
# ---- docstring tail + imports
sub(L,'import math\n\nfrom ..lockmodel import EARLY_AVG_VAR','import asyncio\nimport math\nfrom collections import deque\n\nfrom ..lockmodel import EARLY_AVG_VAR')
sub(L,'''`mm_cancel` carries `rung` and `why` ("near" / "far" are requotes).
"""''','''`mm_cancel` carries `rung` and `why` ("near" / "far" are requotes).

reports/117 (v8, all OFF at their defaults: a unit that does not name the keys is exactly v7): maker.gap_min_c / gap_mode lay rungs only on a side
whose fair value and book mid are far apart (the market lags our fair value there: the profit pool of the 4 Dec debate); maker.feed_guard_ms /
feed_silent_ms pull everything while the Binance futures feed is late or silent (the bot's price was off the real one in ~20 % of v7's shares);
maker.cancel_task sends a pull's cancel request in its own task; maker.log_feed adds the forward-test fields (gap, feed_age_ms, bot_px,
exch_ts_lag_ms, lat_ms, wait_ms).
"""''')
# ---- __init__
sub(L,'''        self.stats.update(rungs=0, near=0, far=0)
''','''        self.stats.update(rungs=0, near=0, far=0)
        self._guard_until = {}     # asset -> ms: the feed guard keeps the rungs off until then (maker.feed_guard_ms / feed_silent_ms)
        self._lag_hist = {}        # asset -> deque of (ms, lag ms) sampled every 250 ms: the feed's usual delay is the lowest of the last 10 min
        self._lag_min = {}         # asset -> that lowest lag
        self._cxl = {}             # (window key, side) -> shares of rungs whose cancel request is still in flight (maker.cancel_task)
        self._cxl_tasks = set()    # the cancel requests that run in their own tasks
        if self.mm.gap_min_c > 0:
            self.stats["gap_skip"] = 0         # decision passes in which a side with a missing rung was left bare by the gap gate
        if self.mm.feed_guard_ms or self.mm.feed_silent_ms:
            self.stats["feed_pulls"] = 0       # times the feed guard switched the rungs off
''')
# ---- _cancel_sides -> claim + dispatch, _send_cancel = the old body
s=rd(L)
m=re.search(r'    async def _cancel_sides\(self, key, sides, now, why, only=None\):.*?        return True, bool\(late\)\n',s,re.S); assert m
new='''    async def _cancel_sides(self, key, sides, now, why, only=None):
        """ONE cancel call for every rung of the window's sides (only = the rungs to take). Returns (ok, late) like FairMaker.
        maker.cancel_task: the request runs in its own task (the pass goes on at once); the rungs are claimed here, at once, as ever."""
        ks = [k for k in list(self.mm_bids) if k[0] == key and k[1] in sides and (only is None or k[2] in only)]
        bs = [(k, self.mm_bids.pop(k)) for k in ks]            # claim first: the urgent guard and the pass may both pull
        if not bs:
            return True, False
        before = {s: self._side_held(key, s) for s in sides}
        if self.mm.cancel_task:
            for k, b in bs:                                    # still at the exchange until the answer: they count against the side's room
                self._cxl[(key, k[1])] = self._cxl.get((key, k[1]), 0.0) + b["size"]
            t = asyncio.get_running_loop().create_task(self._cancel_job(key, sides, now, why, bs, before))
            self._cxl_tasks.add(t)
            t.add_done_callback(self._cxl_tasks.discard)
            return True, False
        return await self._send_cancel(key, sides, now, why, bs, before)

    async def _cancel_job(self, key, sides, now, why, bs, before):
        try:
            await self._send_cancel(key, sides, now, why, bs, before)
        except Exception as e:  # noqa: BLE001
            self.j.log("error", where="mm_cancel_task", error=str(e)[:200], key=key, why=why)
        finally:
            for k, b in bs:
                left = self._cxl.get((key, k[1]), 0.0) - b["size"]
                if left > 1e-9:
                    self._cxl[(key, k[1])] = left
                else:
                    self._cxl.pop((key, k[1]), None)

    async def _send_cancel(self, key, sides, now, why, bs, before):
        t0 = now_ms()
        try:
            late = await self.broker.cancel([b["oid"] for _, b in bs], now)
        except Exception as e:  # noqa: BLE001
            for k, b in bs:
                self.mm_bids.setdefault(k, b)
            self.j.log("error", where="mm_cancel", error=str(e)[:200], key=key, why=why)
            return False, True
        extra = {"lat_ms": now_ms() - t0, "wait_ms": t0 - now} if self.mm.log_feed else {}   # the answer time; the time our pass sat before the request
        group = "requote" if why in ("near", "far") else why
        for k, b in bs:
            self.stats["cancels"] += 1
            self._note("cancel", group)
            self._far.pop(k, None)
            self.j.log("mm_cancel", key=key, side=k[1], rung=k[2], why=why, price=b["price"], **extra)
        if late and self.timed:
            for k, b in bs:
                if b["oid"] in late and self._side_held(key, k[1]) <= before[k[1]] + 1e-9:
                    self._late[(key, k[1])] = (now_ms() + LATE_HOLD_MS, before[k[1]])
                    self.j.log("mm_late_hold", key=key, side=k[1], have=before[k[1]], hold_ms=LATE_HOLD_MS)
        return True, bool(late)
'''
wr(L,s[:m.start()]+new+s[m.end():])
# ---- stopping: wait for the cancels that run in their own tasks
sub(L,'''        for key in sorted({k[0] for k in self.mm_bids}):
            await self._mm_pull(key, now_ms(), "stop")
''','''        for key in sorted({k[0] for k in self.mm_bids}):
            await self._mm_pull(key, now_ms(), "stop")
        if self._cxl_tasks:
            await asyncio.gather(*list(self._cxl_tasks), return_exceptions=True)
''')
# ---- hooks and helpers (before the decision pass)
sub(L,'''    # ---------------------------------------------------------------- the decision pass
    async def decide_once(self, now):''','''    # ---------------------------------------------------------------- v8: the gap gate, the feed guard, the forward-test fields
    def fut_lag_sink(self):
        m = self.mm
        return self.st.fut_lag if (m.feed_guard_ms or m.feed_silent_ms or m.log_feed) else None

    def _gap_c(self, token, p):
        """The side's fair value less the book mid of its token, in cents (None without a two-sided book)."""
        book = self.st.books.get(token)
        ask = self._book_ask(token)
        bb = book.best_bid() if book is not None else None
        if not ask or bb is None:
            return None
        return 100.0 * (p - (bb + ask[0]) / 2.0)

    def _gap_blocks(self, gap):
        m = self.mm
        if m.gap_min_c <= 0:
            return False
        if gap is None:
            return True
        return gap < m.gap_min_c - 1e-9 if m.gap_mode == "G1" else abs(gap) < m.gap_min_c - 1e-9

    def _feed_trouble(self, asset, now):
        """maker.feed_guard_ms / feed_silent_ms: why the rungs must be off now ("feed_lag", "feed_silent", or "feed_hold" for feed_hold_s after
        either cleared), else None. Lag = our clock less the exchange's own stamp of the last futures message, less the lowest lag of the last
        10 minutes (the delay when nothing queues: network and clock offset cancel)."""
        m = self.mm
        if not (m.feed_guard_ms or m.feed_silent_ms):
            return None
        alive = self.st.feed_alive.get("binance_fut", 0)
        rec = self.st.fut_lag.get(asset)
        why, lag, floor = None, None, None
        if rec is not None:
            lag = rec[1]
            h = self._lag_hist.setdefault(asset, deque(maxlen=4000))
            if not h or now - h[-1][0] >= 250:
                h.append((now, lag))
                while h and now - h[0][0] > 600_000:
                    h.popleft()
                self._lag_min[asset] = min(x for _, x in h)
            floor = self._lag_min.get(asset, lag)
        if m.feed_silent_ms and now - alive > m.feed_silent_ms:
            why = "feed_silent"
        elif m.feed_guard_ms and lag is not None and lag - floor > m.feed_guard_ms:
            why = "feed_lag"
        if why:
            if now >= self._guard_until.get(asset, 0):
                self.stats["feed_pulls"] += 1
                self.j.log("mm_feed", asset=asset, why=why, lag_ms=lag, floor_ms=floor, age_ms=now - alive)
            self._guard_until[asset] = now + int(m.feed_hold_s * 1000)
            return why
        return "feed_hold" if now < self._guard_until.get(asset, 0) else None

    def _fill_extra(self, key):
        if not self.mm.log_feed:
            return {}
        w = self.st.windows.get(key)
        asset = w.asset if w is not None else "btc"
        alive = self.st.feed_alive.get("binance_fut", 0)
        rec = self.st.fut_lag.get(asset)
        return {"feed_age_ms": (now_ms() - alive) if alive else None, "bot_px": self.sig_px(asset).bn_mid(),
                "exch_ts_lag_ms": rec[1] if rec else None}

    # ---------------------------------------------------------------- the decision pass
    async def decide_once(self, now):''')
# ---- the guard in the pass
sub(L,'''                await self._mm_pull(key, now, "book_stale")
                continue
            pu, S, z, tau0 = self.fair_parts(key, w, now)''','''                await self._mm_pull(key, now, "book_stale")
                continue
            if m.feed_guard_ms or m.feed_silent_ms:
                why_feed = self._feed_trouble(w.asset, now)
                if why_feed:
                    await self._mm_pull(key, now, why_feed)
                    continue
            pu, S, z, tau0 = self.fair_parts(key, w, now)''')
# ---- the gate and the room at placement
sub(L,'''        # 3. the missing rungs, in one request
        room = m.max_side_shares - have - sum(b["size"] for b in mine.values())
''','''        # 3. the missing rungs, in one request
        gap = None
        if (m.gap_min_c > 0 or m.log_feed) and any(i not in mine and now >= self._cool.get((key, side, i), 0) for i in range(len(depths))):
            gap = self._gap_c(token, p)
            if m.gap_min_c > 0 and self._gap_blocks(gap):         # the market and our fair value agree: nothing to catch here
                self.stats["gap_skip"] += 1
                return
        room = m.max_side_shares - have - sum(b["size"] for b in mine.values()) - self._cxl.get((key, side), 0.0)
''')
sub(L,'''                       ba=ask[0] if ask else None, rel=round(rel, 1), up=up, dn=dn, re=False, fav=bool(p >= m.fav_p), fl=0.0)''','''                       ba=ask[0] if ask else None, rel=round(rel, 1), up=up, dn=dn, re=False, fav=bool(p >= m.fav_p), fl=0.0,
                       **({"gap": None if gap is None else round(gap, 2)} if m.log_feed else {}))''')
# ---- the unit: config, service, registrations
v7=rd('config/maker_v7.toml')
head_end=v7.index('journal_dir')
hdr='''# Мейкер v8 = v7 + the three things the 4-5 Dec debate (reports/117) could support: PAPER on the honest broker, BTC only, no daily stop.
#   * GAP GATE (gap_min_c 4, gap_mode "G2"): a side gets rungs only when its fair value and the book mid of its token are >= 4 c apart at placement.
#     The profit pool of the debate is "the market lags our fair value" (mid closes 60-79 % of the gap in 30 s); where they agree (59 % of the
#     rest hours) the v7 family lost: kept-minus-removed +3.2..+3.7 c mid-markout on tick-validated fills (t 1.6-1.9), +6..+9 c by outcome (t 1.2-1.7).
#     G1 (only the underpriced token) is the cleaner variant: set gap_mode = "G1". The threshold 4 was chosen after looking at the data.
#   * FEED GUARD (feed_guard_ms 250 over the usual lag, feed_silent_ms 300): ~20 % of v7's shares were quoted on a Binance price that was off the
#     real one by 0.5-35 bp; the rungs are pulled and kept off while the futures message's exchange stamp is late or the feed is silent.
#   * cancel_task: a pull's cancel request goes in its own task (the pass does not sit on the 0.2-0.75 s answer). log_feed: the forward-test fields.
# Everything else is v7's. Forward test and falsifiers: reports/117. Verdict tool: reports/116_tools/verdict.py (+ the gap partition of the journal).
'''
v8=hdr+v7[head_end:]
v8=v8.replace('journal_dir = "data/journal-maker-v7"','journal_dir = "data/journal-maker-v8"').replace('state_file = "data/state/maker_v7.json"','state_file = "data/state/maker_v8.json"')
v8=v8.replace('report_every_s = 3600\n','''report_every_s = 3600
gap_min_c = 4.0             # reports/117: lay rungs only where |fair - book mid| >= 4 c (0 = off, as v7)
gap_mode = "G2"             # "G2": |gap| (both sides of a dislocation); "G1": only the underpriced token
feed_guard_ms = 250         # pull and hold off while the futures feed is 250 ms later than its usual lag
feed_silent_ms = 300        # ... or silent for 300 ms
feed_hold_s = 1.0
log_feed = true             # gap in mm_quote; feed_age_ms / bot_px / exch_ts_lag_ms in mm_fill; lat_ms / wait_ms in mm_cancel
cancel_task = true          # the cancel request of a pull in its own task
''',1)
assert 'gap_min_c = 4.0' in v8 and 'maker_v8.json' in v8 and 'journal-maker-v8' in v8
wr('config/maker_v8.toml',v8)
svc=rd('deploy/pmbot-maker-v7e.service')
svc=svc.replace('Мейкер v7e лесенка, снимает раньше 5 мин (config/maker_v7e.toml: v7, но заявка снимается при 70 % глубины, минимумы 4/6/8 ц; честная бумага; paper, reports/115)','Мейкер v8 лесенка: шлюз по разрыву fair - mid, защита ленты, отмена в своей задаче 5 мин (config/maker_v8.toml; честная бумага; paper, reports/117)')
svc=svc.replace('maker_v7e','maker_v8').replace('reports/115. Started','reports/117. Started')
assert 'maker_v7e' not in svc and 'maker_v8.toml' in svc
wr('deploy/pmbot-maker-v8.service',svc)
sub('deploy/autoupdate.sh',' pmbot-maker-v7f ',' pmbot-maker-v7f pmbot-maker-v8 ')
s=rd('deploy/install_units.sh'); assert s.count(' pmbot-maker-v7f ')==1 and s.count('pmbot-maker-v7f"')==1
s=s.replace(' pmbot-maker-v7f ',' pmbot-maker-v7f pmbot-maker-v8 ').replace('pmbot-maker-v7f"','pmbot-maker-v7f pmbot-maker-v8"'); wr('deploy/install_units.sh',s)
sub('pmbot/ops.py','"pmbot-maker-v7f",','"pmbot-maker-v7f", "pmbot-maker-v8",')
sub('pmbot/notify.py','''"минимум 5 / 7 / 9 ц; честная бумага (paper, отчёт 115)"),
''','''"минимум 5 / 7 / 9 ц; честная бумага (paper, отчёт 115)"),
    "pmbot-maker-v8": ("🏦", "Мейкер v8 лесенка: шлюз по разрыву, защита ленты · 5 мин", "лесенка v7, но заявки только там, где справедливая цена и mid стакана расходятся "
                       "не меньше чем на 4 ц; снимает всё, пока лента Binance опаздывает; отмена в своей задаче; честная бумага (paper, отчёт 117)"),
''')
sub('pmbot/notify.py','"pmbot-maker-v7", "pmbot-maker-v7e", "pmbot-maker-v7f")','"pmbot-maker-v7", "pmbot-maker-v7e", "pmbot-maker-v7f", "pmbot-maker-v8")')
sub('tests/test_ops.py','"pmbot-maker-v7e", "pmbot-maker-v7f"}   # 4 Dec','"pmbot-maker-v7e", "pmbot-maker-v7f", "pmbot-maker-v8"}   # 5 Dec (reports/117): v8 = v7 + gap gate + feed guard (paper); 4 Dec')
print('patch2 ok')
