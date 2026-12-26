"""Optional Telegram alerts for important journal events (set PMBOT_TG_TOKEN and PMBOT_TG_CHAT).

Messages are formatted by pmbot.notify (HTML). Sent asynchronously from a background thread so trading is never
blocked by the network.
  - paper bots only report what needs attention (kill switch, errors); start / pause / final / every closed window
    are sent only in LIVE mode (closed windows also with PMBOT_TG_SETTLES=1). Paper results come in the digests
  - the same error kind is sent at most once per ERROR_EVERY_S; the next message says how many were skipped
"""
import os
import queue
import re
import threading
import time

import requests

ALERT_TYPES = {"start", "kill", "pause", "order_rejected", "cancel_failed", "heartbeat_error", "heartbeat_ok", "user_stream_error",
               "broker_fatal", "api_error", "reset_failed", "settle_timeout", "existing_position", "final", "settle", "geoblock_ok", "balance",
               "order_failed", "order_pending", "lock_hedge", "budget_error",
               "peer_stop",                                                          # the shared day fuse paused this unit (reports/137)
               "capital_stop",                                                       # the shared drawdown limit, once a fleet (reports/154)
               "nr_off",                                                             # "Дневные рынки": the range family is off (reports/162)
               "cl_blind", "cl_back",                                                # no Chainlink prints / back again (reports/158)
               "lock_excess_done",                                                   # the sold excess of a live purchase (reports/133)
               "rlive_market", "rlive_fill", "rlive_done", "rlive_no_market",       # the live rewards test
               "mm_live_error", "fill_failed",                                       # the live maker (reports/94)
               "mm_report",                                                          # its periodic report (reports/95 section 10)
               "probe"}                                                              # the latency probe: session start / end, a fill (reports/119)
LIVE_ONLY = {"start", "pause", "final", "settle", "existing_position", "geoblock_ok", "balance", "lock_hedge", "lock_excess_done",
             "mm_report", "probe", "peer_stop", "capital_stop", "cl_blind", "cl_back", "nr_off"}
RATE_LIMITED = {"order_rejected", "cancel_failed", "heartbeat_error", "user_stream_error", "settle_timeout", "line_down",
                "api_error", "reset_failed", "order_failed", "order_pending", "mm_live_error", "fill_failed", "budget_error"}
# the book moved during our latency: routine, not an alert (a maker's post-only bid would cross; a taker's FAK found
# its ask already gone). The hourly report counts them ("продажи уже не было")
NORMAL_REJECTS = {"post_only_would_cross", "fak_not_filled", "fok_not_filled"}


def quiet_glitch(kind, rec):
    """reports/104 (2 Dec, two alarming messages for ONE failed heartbeat request that the next heartbeat 4 s later fixed): a heartbeat
    failure is an alert only from the second one in a row (`n`; records without `n`, of the other brokers, alert as before), its
    `api_error` twin (op = heartbeat) never, and the all-clear `heartbeat_ok` only after such an alarmed streak."""
    if kind == "heartbeat_error":
        return (rec.get("n") or 2) < 2
    if kind == "api_error":
        return rec.get("op") == "heartbeat"
    if kind == "heartbeat_ok":
        return (rec.get("after") or 0) < 2
    return False


LINE_ERRORS = {"TransportError", "ConnectionLostError", "TimeoutError", "RateLimitError"}
LINE = re.compile(r"ConnectionTerminated|Request failed|Server disconnected|connection attempts failed|connection reset|StreamReset|timed ?out|rate limited|too many requests", re.I)


def passing(kind, rec):
    """The line to the exchange broke for a moment, or the exchange had no room for a request. The bots repair that by themselves: a cancel is sent again at once, an order without an answer is looked for and
    taken off (26 Dec 2026: two such messages every hour, "постоянно какие-то ошибки присылает тг"). It is counted in the journal and in the hourly report; a message only when it goes on (`_lasting`)."""
    if kind not in ("api_error", "mm_live_error"):
        return False
    return rec.get("err") in LINE_ERRORS or (rec.get("status") or 0) >= 500 or bool(LINE.search(str(rec.get("error") or "")))


def goodbye(kind, rec):
    """A stopping bot takes its bids off in several rounds; one refused round ("too many requests") is no news, bids that are left at the end are."""
    return kind == "mm_live_error" and rec.get("where") in ("quiesce", "quiesce_cancel") and "still open" not in str(rec.get("error") or "")


ERROR_EVERY_S = 600
QUIET_EVERY_S = 3600      # a unit of notify.QUIET_SETTLES: one summary of its closed windows an hour, not one message each


class TelegramAlerts:
    def __init__(self, token=None, chat=None, prefix="pmbot", config_path=None, mode="paper", clock=time.time):
        self.token = token or os.environ.get("PMBOT_TG_TOKEN")
        self.chat = chat or os.environ.get("PMBOT_TG_CHAT")
        self.prefix = prefix
        self.mode = mode
        self.per_window = os.environ.get("PMBOT_TG_SETTLES", "").strip() == "1"
        self.clock = clock
        self.unit = None
        if config_path:
            try:
                from ..notify import unit_for_config
                self.unit = unit_for_config(config_path)
            except Exception:  # noqa: BLE001  (labels are cosmetic; never break the bot)
                self.unit = None
        self._last_err = {}       # kind -> last sent ts
        self._skipped = {}        # kind -> messages not sent since then
        self._line = set()        # the ten-second stretches of the last two minutes in which the line to the exchange broke (passing())
        self._quiet = None        # QUIET_SETTLES: windows closed since the last summary {"since", "n", "won", "pnl"}
        self._quiet_total = {"n": 0, "won": 0, "pnl": 0.0}     # ... and since this process started
        self.q = queue.Queue(maxsize=500)
        self.enabled = bool(self.token and self.chat)
        if self.enabled:
            threading.Thread(target=self._worker, daemon=True).start()

    def render(self, kind, rec):
        """HTML text for an event, or None (not an alert / rate-limited / paper window)."""
        if kind not in ALERT_TYPES:
            return None
        if kind == "order_rejected" and rec.get("code") in NORMAL_REJECTS:
            return None
        if quiet_glitch(kind, rec) or goodbye(kind, rec):
            return None                          # before the rate limit: a skipped glitch must not use up the slot of a real alert
        if passing(kind, rec):
            if not self._lasting():
                return None
            kind = "line_down"
        if kind in LIVE_ONLY and self.mode != "live" and not (kind == "settle" and self.per_window):
            return None
        if kind == "settle" and not self.per_window:
            from ..notify import QUIET_SETTLES, REPORTED_UNITS
            if self.unit in REPORTED_UNITS:
                return None                      # the unit's own periodic report carries its closed windows (the maker's mm_report)
            if self.unit in QUIET_SETTLES:
                return self._quiet_settle(rec)   # dozens of windows a day (reports/83 sections 10, 13): one summary an hour
        if kind in RATE_LIMITED:
            now = self.clock()
            if now - self._last_err.get(kind, -1e18) < ERROR_EVERY_S:
                self._skipped[kind] = self._skipped.get(kind, 0) + 1
                return None
            self._last_err[kind] = now
        from ..notify import event_message
        try:
            msg = event_message(kind, rec, unit=self.unit, prefix=self.prefix, mode=self.mode,
                                per_window=self.per_window)
        except Exception as e:  # noqa: BLE001
            msg = f"{self.prefix} {kind} (format error {type(e).__name__})"
        if msg and self._skipped.get(kind):
            msg += f"\n(ещё таких же за {ERROR_EVERY_S // 60} мин: {self._skipped.pop(kind)})"
        return msg

    def _lasting(self):
        """Has the line broken in three different ten-second stretches of the last two minutes?"""
        b = int(self.clock() // 10)
        self._line = {x for x in self._line if b - x < 12} | {b}
        return len(self._line) >= 3

    def _quiet_settle(self, rec):
        """Count a closed window of a QUIET_SETTLES unit; once QUIET_EVERY_S passed since the first uncounted one, the summary."""
        now = self.clock()
        pnl = float(rec.get("pnl") or 0.0)
        if self._quiet is None:
            self._quiet = {"since": now, "n": 0, "won": 0, "pnl": 0.0}
        for q in (self._quiet, self._quiet_total):
            q["n"] += 1
            q["won"] += pnl > 0
            q["pnl"] += pnl
        if now - self._quiet["since"] < QUIET_EVERY_S:
            return None
        q, self._quiet = self._quiet, None
        from ..notify import quiet_summary
        return quiet_summary(self.unit, q, self._quiet_total, minutes=round((now - q["since"]) / 60), mode=self.mode)

    def maybe_send(self, kind, rec):
        if not self.enabled:
            return
        msg = self.render(kind, rec)
        if not msg:
            return
        try:
            self.q.put_nowait(msg)
        except queue.Full:
            pass

    def _worker(self):
        while True:
            text = self.q.get()
            send_html(self.token, self.chat, text)


def chat_ids(chat):
    """PMBOT_TG_CHAT may hold several chat ids separated by commas (the first is the owner)."""
    return [c.strip() for c in str(chat or "").split(",") if c.strip()]


def send_photo(token, chat, png, caption=""):
    """Send a PNG with an HTML caption (Telegram caption limit 1024) to every chat in `chat`."""
    ok = False
    for one in chat_ids(chat):
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendPhoto",
                              data={"chat_id": one, "caption": caption[:1024], "parse_mode": "HTML"},
                              files={"photo": ("chart.png", png, "image/png")}, timeout=30)
            ok = r.status_code == 200 or ok
        except requests.RequestException:
            pass
    return ok


def send_html(token, chat, text):
    """Send to every chat in `chat`; True if at least one got it."""
    ok = False
    for one in chat_ids(chat):
        ok = _send_html_one(token, one, text) or ok
    return ok


def _send_html_one(token, chat, text):
    """Send as HTML; if Telegram rejects the markup, resend the same text without tags."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
                                     "disable_web_page_preview": True}, timeout=10)
        if r.status_code == 400:
            plain = re.sub(r"<[^>]+>", "", text).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
            requests.post(url, json={"chat_id": chat, "text": plain[:4000], "disable_web_page_preview": True},
                          timeout=10)
        return r.status_code == 200
    except requests.RequestException:
        return False
