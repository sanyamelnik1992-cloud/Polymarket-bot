"""Latency probe of the exchange's order path, "Замер биржи" (reports/111 step 3, 112 section 3, 116; built in reports/119 on the owner's
word of 5 Dec, "Делай все эти пункты", which included «замер разрешаю»). REAL orders that cannot reasonably fill.

The question (reports/112 section 3): the live maker's cancels took 195 ms after a calm 2 s but 435-743 ms after a Binance move, and a
taker order is held 150 ms, so the cancels that mattered lost the race. Is that the exchange's queue of everyone who reacts to the same
move (then a cancel sent EARLIER, on the Binance futures signal, is answered at calm speed), or the exchange being slow for us whatever
we do (then only NEX can help), or our own process (the maker's loop was busy; the server had 2 vCPU then)? The honest paper broker
cannot tell: it draws the answer times from those old tables whatever the signal.

What it does, only inside the configured sessions (hot hours: the US open, the FOMC decision, the CPI release):
  * BTC 5m windows, from window second `rel_lo` to `rel_hi`: one post-only 5-share BUY per side, priced at least `under` (20 c) under that
    side's best bid and inside [price_min, price_max] = [0.05, 0.10] (a side whose bid is too low gets no order): at most $1 rests;
  * each pair gets a mode in turn and is cancelled in ONE call: "fut" at the first Binance USD-M futures move >= `move_bp` within
    `move_ms` once it has rested `min_rest_ms`, "spot" at the first such Binance spot move, "spot_late" `late_ms` after such a spot move
    (the crowd has seen it too), "timer" at a random moment `timer_s` after placing (the calm baseline); a signal mode with no signal is
    cancelled after `max_rest_s` ("<mode>_timeout");
  * every place and cancel is timed (our whole call, and the SDK's own HTTP time of it = the network and the exchange), with the
    futures and spot moves of the 1 s / 2 s before the request; the summary bins them like the honest broker's tables
    (pmbot/bot/paper.py HONEST_STRESS_BP), so the tables can be replaced by measured ones.
Safety: the live maker broker (pmbot/bot/maker_live.py) with its own hard limits (post-only, GTD, the order heartbeat, cancels by id,
sweeps by token, NEVER cancel-all: the wallet is shared with the live lock bots, which send only FAK orders), here capped at 5 shares,
$1 resting and 2 orders; every order is cancelled by window second `sweep_rel` (the 5m Sniper buys from second ~238 and may buy the
other side of the same market: our bid at 0.05-0.10 is its ask at 0.90-0.95, a harmless self-trade, not allowed to happen in time);
the run stops for good after `max_fills` fills or `max_fill_usd` of them (a fill = 5 shares bought at <= 0.10, <= $0.50).
"""
import bisect
import math
import time
import tomllib
from collections import deque
from dataclasses import dataclass, fields

from .bot.maker_live import MakerLiveCfg

MODES = ("fut", "spot", "spot_late", "timer")
STRESS_BP = (0.25, 0.6, 1.2, 2.5)            # = pmbot/bot/paper.py HONEST_STRESS_BP
QS = (0.05, 0.25, 0.5, 0.75, 0.9)


@dataclass
class ProbeCfg:
    mode: str = "paper"                       # "live" AND the --live flag AND PMBOT_LIVE_CONFIRM, or nothing is sent
    out_dir: str = "data/latprobe"
    sessions: tuple = ()                      # (("2026-12-07T14:00:00Z", "2026-12-07T17:00:00Z"), ...) UTC
    asset: str = "btc"
    shares: float = 5.0
    under: float = 0.20
    price_min: float = 0.05
    price_max: float = 0.10
    rel_lo: float = 20.0
    rel_hi: float = 200.0
    sweep_rel: float = 225.0
    move_bp: float = 1.0
    move_ms: int = 1000
    timer_s: tuple = (5.0, 20.0)
    max_rest_s: float = 30.0
    late_ms: int = 500
    min_rest_ms: int = 1000                   # a signal counts only once the pair has rested this long (the maker's bids rest, then a
                                              # move comes; in a hot market a 1 bp move is there at once and would cancel right away)
    pause_s: float = 1.0
    modes: tuple = MODES
    max_fills: int = 3
    max_fill_usd: float = 1.5
    max_orders: int = 9000                    # all sessions together (~1 400 an hour at most: the broker's hourly cap and our pacing)


def parse_t(s):
    from datetime import datetime
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def load_cfg(path):
    """ProbeCfg + MakerLiveCfg from config/latprobe.toml, with the probe's own caps (a measurement, never a bot)."""
    raw = tomllib.load(open(path, "rb"))
    live = raw.pop("live", {})
    names = {f.name for f in fields(ProbeCfg)}
    bad = set(raw) - names
    if bad:
        raise ValueError(f"unknown keys in {path}: {sorted(bad)}")
    cfg = ProbeCfg(**{k: (tuple(tuple(x) if isinstance(x, list) else x for x in v) if isinstance(v, list) else v)
                      for k, v in raw.items()})
    lnames = {f.name for f in fields(MakerLiveCfg)}
    bad = set(live) - lnames
    if bad:
        raise ValueError(f"unknown [live] keys in {path}: {sorted(bad)}")
    lc = MakerLiveCfg(**live)
    check(cfg, lc)
    return cfg, lc


def check(cfg, lc):
    if cfg.asset != "btc":
        raise ValueError("the probe runs on the BTC 5m markets only")
    if cfg.shares != 5 or lc.max_shares != 5:
        raise ValueError("shares = 5 (the exchange minimum), never more")
    if not (0.05 <= cfg.price_min <= cfg.price_max <= 0.10):
        raise ValueError("bids only in [0.05, 0.10]")
    if cfg.under < 0.15:
        raise ValueError("under >= 0.15: a bid at least 15 c under the side's best bid")
    if lc.max_resting_usd > 1.0 + 1e-9:
        raise ValueError("[live] max_resting_usd <= 1 (two 5-share bids at <= 0.10)")
    if lc.reserve_usd < 40:
        raise ValueError("[live] reserve_usd >= 40 (the wallet is shared with the live lock bots)")
    if lc.max_orders_hour > 2000:
        raise ValueError("[live] max_orders_hour <= 2000")
    if not (5 <= cfg.rel_lo < cfg.rel_hi <= cfg.sweep_rel - 10) or cfg.sweep_rel > 230:
        raise ValueError("need 5 <= rel_lo < rel_hi <= sweep_rel - 10 and sweep_rel <= 230 (the 5m Sniper buys from ~238)")
    if cfg.max_rest_s > cfg.sweep_rel - cfg.rel_hi + 60:
        raise ValueError("max_rest_s too long")
    if not set(cfg.modes) <= set(MODES) or not cfg.modes:
        raise ValueError(f"modes from {MODES}")
    if cfg.max_fills > 5 or cfg.max_fill_usd > 3:
        raise ValueError("max_fills <= 5, max_fill_usd <= 3")
    if not 0 < cfg.max_orders <= 10000:
        raise ValueError("max_orders <= 10000 (a runaway guard of the whole probe)")
    if not 0 <= cfg.min_rest_ms <= 10000:
        raise ValueError("min_rest_ms 0..10000")
    total = 0.0
    for a, b in cfg.sessions:
        ta, tb = parse_t(a), parse_t(b)
        if not 0 < tb - ta <= 4 * 3600:
            raise ValueError(f"a session is 0-4 h: {a} .. {b}")
        total += tb - ta
    if total > 10 * 3600:
        raise ValueError("sessions <= 10 h in all")


def sessions_ts(cfg):
    return sorted((parse_t(a), parse_t(b)) for a, b in cfg.sessions)


def session_at(cfg, now):
    """(start, end) of the session running at `now`, None between sessions."""
    for a, b in sessions_ts(cfg):
        if a <= now < b:
            return a, b
    return None


def next_session(cfg, now):
    for a, b in sessions_ts(cfg):
        if b > now:
            return a, b
    return None


def probe_price(best_bid, cfg):
    """Our bid for a side: at least `under` under its best bid, on the cent grid, inside [price_min, price_max]; None = no bid."""
    if best_bid is None:
        return None
    p = math.floor((best_bid - cfg.under) * 100 + 1e-9) / 100
    p = min(p, cfg.price_max)
    return round(p, 2) if p >= cfg.price_min - 1e-9 else None


class Moves:
    """Mids of one source with our receive times (ms); the move over a lookback in bp (log return x 1e4)."""

    def __init__(self, keep_ms=5000):
        self.keep = keep_ms
        self.t = deque()
        self.m = deque()

    def add(self, rx, mid):
        self.t.append(rx)
        self.m.append(mid)
        while self.t and rx - self.t[0] > self.keep:
            self.t.popleft()
            self.m.popleft()

    def last(self):
        return (self.t[-1], self.m[-1]) if self.t else None

    def move(self, now, win):
        """bp from the last mid at or before now - win to the last mid at or before now; None without both."""
        if not self.t:
            return None
        i = bisect.bisect_right(self.t, now) - 1             # a deque indexes in O(n / 64): a few hundred mids at most
        j = bisect.bisect_right(self.t, now - win) - 1
        if i < 0 or j < 0:
            return None
        a, b = self.m[j], self.m[i]
        return math.log(b / a) * 1e4 if a > 0 and b > 0 else None


def bucket(mv):
    """The honest broker's stress bucket of |move| in bp: 0..4 (None -> 0, the calm one)."""
    return bisect.bisect_right(STRESS_BP, abs(mv or 0.0))


BUCKET_RU = ("< 0.25", "0.25–0.6", "0.6–1.2", "1.2–2.5", "≥ 2.5")


def quant(xs, q):
    s = sorted(xs)
    if not s:
        return None
    k = (len(s) - 1) * q
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def summarize(rows):
    """Rows of rows.jsonl -> the measured tables: cancels by mode and by stress bucket (the 2 s spot move before the request),
    places by bucket, our own delay from the signal to the request, the SDK's HTTP time, fills."""
    cancels = [r for r in rows if r.get("k") == "cancel" and r.get("lat") is not None]
    places = [r for r in rows if r.get("k") == "place" and r.get("ok") and r.get("lat") is not None]
    fills = [r for r in rows if r.get("k") == "fill"]
    out = {"cancels": len(cancels), "places": len(places), "fills": len(fills),
           "fill_usd": round(sum(r.get("usd", 0) for r in fills), 2),
           "refused": sum(1 for r in rows if r.get("k") == "place" and not r.get("ok")),
           "late": sum(r.get("late", 0) or 0 for r in cancels), "errors": sum(1 for r in rows if r.get("k") == "cancel_error")}

    def stats(rs, key="lat"):
        xs = [r[key] for r in rs if r.get(key) is not None]
        return {"n": len(xs), **{f"q{int(q * 100)}": (round(quant(xs, q)) if xs else None) for q in QS}}

    out["by_mode"] = {}
    for m in sorted({r["trig"] for r in cancels}):
        rs = [r for r in cancels if r["trig"] == m]
        out["by_mode"][m] = {"cancel": stats(rs), "http": stats(rs, "http"), "delay": stats(rs, "delay"),
                             "mv_fut": round(quant([abs(r.get("mv_fut_1s") or 0) for r in rs], 0.5) or 0, 2),
                             "mv_spot2": round(quant([abs(r.get("mv_spot_2s") or 0) for r in rs], 0.5) or 0, 2)}
    out["cancel_by_bucket"] = [stats([r for r in cancels if bucket(r.get("mv_spot_2s")) == b]) for b in range(5)]
    out["http_cancel_by_bucket"] = [stats([r for r in cancels if bucket(r.get("mv_spot_2s")) == b], "http") for b in range(5)]
    out["place_by_bucket"] = [stats([r for r in places if bucket(r.get("mv_spot_2s")) == b]) for b in range(5)]
    out["ping"] = stats([r for r in rows if r.get("k") == "ping"])
    first = min((r["t"] for r in rows if r.get("t")), default=None)
    last = max((r["t"] for r in rows if r.get("t")), default=None)
    out["from"], out["to"] = first, last
    return out


def _q(st):
    if not st or not st.get("n"):
        return "—"
    return f"{st['q50']} / {st['q75']} / {st['q90']} мс (n {st['n']})"


def _ms(st):
    """The median of a stats dict as text, '—' without data."""
    v = (st or {}).get("q50")
    return "—" if v is None else f"{v} мс"


MODE_RU = {"fut": "по фьючерсам сразу", "spot": "по споту сразу", "spot_late": "по споту +0.5 с", "timer": "по таймеру (спокойно)",
           "fut_timeout": "фьючерсы: сигнала не было", "spot_timeout": "спот: сигнала не было",
           "spot_late_timeout": "спот +0.5: сигнала не было", "kill": "файл STOP (/stop)", "stopped": "остановка процесса"}


def format_summary(s):
    """Russian text for summary.txt and the server report."""
    t = lambda x: time.strftime("%d.%m %H:%M", time.gmtime(x)) if x else "—"     # noqa: E731
    lines = ["Замер биржи (отчёт 119): заявки по 5 акций на 20+ ц ниже цены, снятие одним запросом.",
             f"Период {t(s.get('from'))} – {t(s.get('to'))} UTC; снятий {s['cancels']}, постановок {s['places']}, "
             f"отказов {s['refused']}, поздних снятий (уже исполнено/нет) {s['late']}, ошибок {s['errors']}, "
             f"исполнений {s['fills']} (${s['fill_usd']:.2f}).",
             "Снятие: медиана / p75 / p90, весь вызов (сеть + биржа + наш код):"]
    for m, v in (s.get("by_mode") or {}).items():
        lines.append(f"  {MODE_RU.get(m, m)}: {_q(v['cancel'])}; HTTP {_ms(v['http'])}; от сигнала до запроса "
                     f"{_ms(v['delay'])}; движение: фьючерсы 1 с {v['mv_fut']} б.п., спот 2 с {v['mv_spot2']} б.п.")
    lines.append("Снятие по движению спота за 2 с до запроса (как в таблицах честной бумаги: 195 / 306 / 435 / 428 / 743 мс медианы):")
    for b in range(5):
        lines.append(f"  {BUCKET_RU[b]} б.п.: {_q(s['cancel_by_bucket'][b])}; HTTP {_ms(s['http_cancel_by_bucket'][b])}")
    lines.append("Постановка по тому же движению (честная бумага: 175 / 228 / 313 / 317 / 617 мс):")
    for b in range(5):
        lines.append(f"  {BUCKET_RU[b]} б.п.: {_q(s['place_by_bucket'][b])}")
    return "\n".join(lines)


TG_RU = {"fut": "по фьючерсам", "spot": "по споту", "spot_late": "по споту +0.5 с", "timer": "спокойно"}


def tg_line(s):
    """One line for Telegram: the cancel medians by mode (the whole call) and the fills."""
    parts = []
    for m in MODES:
        v = (s.get("by_mode") or {}).get(m)
        if v and v["cancel"].get("n"):
            parts.append(f"{TG_RU[m]} {v['cancel']['q50']} мс (n {v['cancel']['n']})")
    return (f"снятий {s.get('cancels', 0)}, исполнений {s.get('fills', 0)} (${s.get('fill_usd', 0):.2f}); снятие, медиана: "
            + ("; ".join(parts) if parts else "—"))


def status_note(st, now=None):
    """The /status line: what the probe does now."""
    now = now or time.time()
    if st.get("done"):
        return "замер окончен: " + st.get("why", "")
    if st.get("in_session"):
        return f"идёт замер · снятий {st.get('cancels', 0)} · исполнений {st.get('fills', 0)}"
    nxt = st.get("next")
    return ("ждёт сессию " + time.strftime("%d.%m %H:%M UTC", time.gmtime(nxt))) if nxt else "ждёт"
