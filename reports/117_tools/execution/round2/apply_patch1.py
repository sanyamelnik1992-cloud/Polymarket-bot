# builds the v8 patch in v8repo: config keys + validation + hooks (fairmaker), lag sink (feeds, state, lock), the ladder itself
import re, sys
R='/private/tmp/claude-501/s/439239089489/scratchpad/debate/execution/round2/v8repo/'
def sub(path, old, new, count=1):
    s=open(R+path).read()
    assert s.count(old)==count, (path, old[:60], s.count(old))
    open(R+path,'w').write(s.replace(old,new))
# ---------------- fairmaker.py: config keys, validation, fill hook
sub('pmbot/bot/fairmaker.py',
"    report_every_s: float = 1800.0       # one `mm_report` record (Telegram in live) every this many s, at wall-clock multiples; 0 = off\n",
"""    report_every_s: float = 1800.0       # one `mm_report` record (Telegram in live) every this many s, at wall-clock multiples; 0 = off
    # reports/117 (round 2 of the 4-5 Dec debate), the LADDER only (paper). Every key is OFF at its default: a unit that does not name them
    # is exactly what it was.
    gap_min_c: float = 0.0               # > 0: a rung is laid only when the side's fair value and the book mid of its token are at least this
                                         # many cents apart at placement (resting rungs are not pulled by it). 0 = off
    gap_mode: str = "G2"                 # "G2": |fair - mid| >= gap_min_c (the token is mispriced either way); "G1": fair - mid >= gap_min_c
                                         # (only the underpriced token: its bid hangs under the mid, the market is the one that lags)
    feed_guard_ms: float = 0.0           # > 0: all rungs are pulled and none laid while the futures feed is LATE: the exchange's own time stamp
                                         # (E) of the last bookTicker is this many ms later than its usual delay (the lowest lag of the last
                                         # 10 min stands for the usual one: network and clock offset cancel). 0 = off
    feed_silent_ms: float = 0.0          # > 0: ... or while no futures message came for this long (lock.bn_max_age_ms 1.5 s is the backstop). 0 = off
    feed_hold_s: float = 1.0             # after either guard cleared, the rungs stay off this long
    log_feed: bool = False               # journal for the forward test: gap in mm_quote, feed_age_ms / bot_px / exch_ts_lag_ms in mm_fill,
                                         # lat_ms / wait_ms in mm_cancel; also starts the lag record of the futures feed
    cancel_task: bool = False            # a pull's cancel request runs in its own task: the decision pass does not wait for the answer
""")
sub('pmbot/bot/fairmaker.py',
"""            raise ValueError("risk.max_open_usd must fit every rung of a window's two sides")
    return cfg, mm
""",
"""            raise ValueError("risk.max_open_usd must fit every rung of a window's two sides")
    if (mm.gap_min_c or mm.feed_guard_ms or mm.feed_silent_ms or mm.log_feed or mm.cancel_task or mm.gap_mode != "G2"
            or mm.feed_hold_s != 1.0) and not mm.ladder_k:
        raise ValueError("maker.gap_min_c / gap_mode / feed_guard_ms / feed_silent_ms / feed_hold_s / log_feed / cancel_task belong to the ladder (maker.ladder_k)")
    if not (0 <= mm.gap_min_c <= 30 and mm.gap_mode in ("G1", "G2")):
        raise ValueError("maker: 0 <= gap_min_c <= 30 (cents, 0 = off) and gap_mode 'G1' or 'G2'")
    if not ((mm.feed_guard_ms == 0 or 50 <= mm.feed_guard_ms <= 5000) and (mm.feed_silent_ms == 0 or 100 <= mm.feed_silent_ms <= 5000)
            and 0 <= mm.feed_hold_s <= 60):
        raise ValueError("maker: feed_guard_ms 0 (off) or 50..5000, feed_silent_ms 0 (off) or 100..5000, 0 <= feed_hold_s <= 60")
    return cfg, mm
""")
sub('pmbot/bot/fairmaker.py',
"""                   bn2=None if mv is None else round(mv, 3), lag_ms=now - int(fill["ts"]))
""",
"""                   bn2=None if mv is None else round(mv, 3), lag_ms=now - int(fill["ts"]), **self._fill_extra(key))
""")
sub('pmbot/bot/fairmaker.py',
"""    def _on_mm_fill(self, fill):
        key, side, q, px = fill["key"], fill["side"], float(fill["size"]), float(fill["price"])""",
"""    def _fill_extra(self, key):
        \"\"\"Hook of the mm_fill record: more fields (the ladder's forward-test logging); none for every other maker.\"\"\"
        return {}

    def _on_mm_fill(self, fill):
        key, side, q, px = fill["key"], fill["side"], float(fill["size"]), float(fill["price"])""")
# ---------------- state.py: the lag record
sub('pmbot/bot/state.py',
"        self.fut_prices = {a: AssetPrices(halflife_s) for a in self.assets}   # Binance USD-M futures mids (fair rule A/B)\n",
"""        self.fut_prices = {a: AssetPrices(halflife_s) for a in self.assets}   # Binance USD-M futures mids (fair rule A/B)
        self.fut_lag = {}          # asset -> (rx ms, rx - exchange time E ms, E ms) of the last futures bookTicker; filled only on request
                                   # (binance_futures_feed lag_sink, reports/117): the ladder's feed guard and forward-test log
""")
# ---------------- feeds.py: the optional lag sink
sub('pmbot/bot/feeds.py',
"async def binance_futures_feed(st: State, alive=lambda: True, url=WS_BINANCE_FUT):",
"async def binance_futures_feed(st: State, alive=lambda: True, url=WS_BINANCE_FUT, lag_sink=None):")
sub('pmbot/bot/feeds.py',
"""                        st.feed_alive["binance_fut"] = rx
                        st.fut_prices[a].on_binance((float(d["b"]) + float(d["a"])) / 2, rx)""",
"""                        st.feed_alive["binance_fut"] = rx
                        if lag_sink is not None:                       # reports/117: how late the exchange's own stamp (E, ms) is when we read it
                            e = d.get("E") or d.get("T")
                            if e:
                                lag_sink[a] = (rx, rx - int(e), int(e))
                        st.fut_prices[a].on_binance((float(d["b"]) + float(d["a"])) / 2, rx)""")
# ---------------- lock.py: the hook (default: no sink, the call is the old one)
sub('pmbot/bot/lock.py',
"""    def extra_loops(self):
        \"\"\"Hook of run(): more coroutines to run next to the bot's own loops (they end with the bot). FairMaker adds its report.\"\"\"
        return []
""",
"""    def extra_loops(self):
        \"\"\"Hook of run(): more coroutines to run next to the bot's own loops (they end with the bot). FairMaker adds its report.\"\"\"
        return []

    def fut_lag_sink(self):
        \"\"\"Hook of run(): a dict the futures feed fills with {asset: (rx ms, rx - exchange time ms, exchange time ms)}, or None (every
        bot but the v8 ladder: nothing is recorded and the feed is called exactly as before).\"\"\"
        return None

    def _fut_feed(self):
        sink = self.fut_lag_sink()
        return binance_futures_feed(self.st, self.alive) if sink is None else binance_futures_feed(self.st, self.alive, lag_sink=sink)
""")
sub('pmbot/bot/lock.py',
"            *([binance_futures_feed(self.st, self.alive)] if self.fut else []),\n",
"            *([self._fut_feed()] if self.fut else []),\n")
print('patch1 ok')
