"""Server operations helpers shared by the Telegram bot (scripts/tg_bot.py) and the GitHub report
(scripts/server_report.py): which bots run, their PnL from journals and risk state files, server health, git info.

Read-only except for `resume_after_stop()`. Never reads or prints secrets.
"""
import bisect
import json
import os
import re
import shutil
import subprocess
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BOT_UNITS = ["pmbot-5m", "pmbot-5m-b", "pmbot-5m-c", "pmbot-5m-d", "pmbot-5m-e", "pmbot-5m-f", "pmbot-5m-g", "pmbot-5m-g2", "pmbot-5m-h", "pmbot-5m-live", "pmbot-lock", "pmbot-lock-wide", "pmbot-lock-15", "pmbot-lock-maker", "pmbot-lock-maker2", "pmbot-lock-tier", "pmbot-lock-tier-wide", "pmbot-lock-15-tier", "pmbot-lock-15-alt", "pmbot-lock-maker3", "pmbot-lock-99", "pmbot-lock-99-live", "pmbot-lock-tier-pb", "pmbot-lock-tier-late", "pmbot-lock-live", "pmbot-lock-15-live", "pmbot-hourly", "pmbot-hourly-last",
             "pmbot-lock-early", "pmbot-lock-15-early", "pmbot-lock-15-early-live", "pmbot-lock-15-early-alt", "pmbot-lock-15-early-stop", "pmbot-lock-1h-early", "pmbot-lock-1h-early-live", "pmbot-lock-1h-tier", "pmbot-lock-4h-early", "pmbot-lock-4h-early-live", "pmbot-lock-1d-early", "pmbot-lock-1d-early-live", "pmbot-above", "pmbot-range", "pmbot-daily", "pmbot-daily-live", "pmbot-restbids-live", "pmbot-traps", "pmbot-traps-games", "pmbot-traps-live", "pmbot-traps-games-live", "pmbot-traps-ingame", "pmbot-traps-ingame-live", "pmbot-traps-updown-live", "pmbot-traps-wide-live", "pmbot-traps-mid-live", "pmbot-traps-top-live", "pmbot-traps-weather-live", "pmbot-pairs-live", "pmbot-daily-wide", "pmbot-daily-long", "pmbot-hour-above", "pmbot-lock-touch", "pmbot-lock-fair", "pmbot-lock-fair-live", "pmbot-lock-fair-fut", "pmbot-lock-15-fair", "pmbot-hour-above-live", "pmbot-dips-live",
             "pmbot-lock-99-sigma", "pmbot-maker", "pmbot-maker-safe", "pmbot-maker-v2", "pmbot-maker-v2f", "pmbot-maker-v2h", "pmbot-maker-v3", "pmbot-maker-v3h", "pmbot-maker-v4", "pmbot-maker-v5", "pmbot-maker-v6", "pmbot-maker-v7", "pmbot-maker-v7e", "pmbot-maker-v7f", "pmbot-maker-v8", "pmbot-maker-v2n", "pmbot-maker-v8n", "pmbot-maker-v2nx",
             "pmbot-maker-live"]
REWARD_UNITS = ["pmbot-rewards"]           # liquidity-rewards farmer (pmbot/rewards, reports/68), its own journal format
REWARD_LIVE_UNITS = ["pmbot-rewards-live"]  # the live test of the rewards rule: REAL MONEY, one market (pmbot/rewards/live.py)
WEATHER_UNITS = ["pmbot-weather-rec"]       # weather recorder: public data only, no orders (reports/78)
# recorders and measurements (reports/87: price sources; reports/119: the FOMC / CPI release recorder and the finance daily paper
# logger, public data only, no orders; the latency probe, REAL 5-share bids 20+ c under the price inside a few sessions, <= $1 resting)
RESEARCH_UNITS = ["pmbot-feedrec", "pmbot-release-rec", "pmbot-findaily", "pmbot-latprobe", "pmbot-gpu-index", "pmbot-hoops", "pmbot-dates", "pmbot-stocks", "pmbot-dips", "pmbot-soccer", "pmbot-dota"]
STATUS_FILES = {"pmbot-release-rec": "data/release/status.json", "pmbot-findaily": "data/findaily/status.json",
                "pmbot-latprobe": "data/latprobe-nex/status.json",
                "pmbot-gpu-index": "data/gpuidx/status.json", "pmbot-hoops": "data/hoops/status.json",
                "pmbot-dates": "data/dates/status.json", "pmbot-stocks": "data/stocks/status.json", "pmbot-dips": "data/dips/status.json",
                "pmbot-soccer": "data/soccer/status.json", "pmbot-dota": "data/dota/status.json"}   # {"t", "note"}: the one-line /status note the unit writes itself
# (the probe writes to data/latprobe-nex since its NEX run of reports/153; the old engine's 7 Dec session stays in data/latprobe)
ALL_UNITS = BOT_UNITS + REWARD_UNITS + REWARD_LIVE_UNITS + WEATHER_UNITS + RESEARCH_UNITS + ["pmbot-arb", "pmbot-recorder", "pmbot-tg"]
KILL_FILE = os.path.join(REPO, "STOP")
WALLET_FILE = "data/state/wallet.json"     # written by scripts/wallet_balance.py (pmbot-wallet.timer), numbers only
WEATHER_DIR = "data/weather"               # scripts/record_weather.py writes <UTC date>/{events,metar,books,forecasts}.jsonl.gz
FEEDS_DIR = "data/feeds"                   # scripts/record_feeds.py writes YYYYmmdd-HH.csv[.gz]


def _run(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=REPO)
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def today_utc(ts=None):
    return datetime.fromtimestamp(ts or time.time(), timezone.utc).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- units and configs
def unit_config(unit):
    """--config path from deploy/<unit>.service (the template the installed unit is rendered from)."""
    p = os.path.join(REPO, "deploy", unit + ".service")
    try:
        text = open(p).read()
    except OSError:
        return None
    m = re.search(r"^ExecStart=.*--config\s+(\S+)", text, re.M)
    return m.group(1) if m else None


def unit_is_live(unit):
    p = os.path.join(REPO, "deploy", unit + ".service")
    try:
        return bool(re.search(r"^ExecStart=.*--live\b", open(p).read(), re.M))
    except OSError:
        return False


_unit_snapshot = ContextVar("unit_snapshot", default=None)


def _service_states(with_age):
    """Get all loaded pmbot units in one call. Missing units are inactive.

    Do not "show" the entire list of past experiments. That also asks systemd
    to load their unit files, which is costly on a contended VPS.
    """
    if not shutil.which("systemctl"):
        return {}
    listing = _run(["systemctl", "list-units", "--all", "--no-pager", "--no-legend",
                    "--plain", "pmbot-*.service"], timeout=2)
    loaded = {}
    for line in listing.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[0].endswith(".service"):
            unit = parts[0].removesuffix(".service")
            if unit in ALL_UNITS:
                loaded[unit] = parts[2]
    if not loaded:
        return {}       # unavailable or unexpected output, retain individual queries
    since = {}
    active = [u + ".service" for u, state in loaded.items() if state == "active"]
    if active and with_age:
        details = _run(["systemctl", "show", "--no-pager", "--property=Id,ActiveEnterTimestampMonotonic",
                        *active], timeout=3)
        boot = time.time() - time.monotonic()
        for block in details.split("\n\n"):
            fields = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
            ts = fields.get("ActiveEnterTimestampMonotonic", "")
            if ts.isdigit() and int(ts) > 0:
                since[fields.get("Id", "").removesuffix(".service")] = boot + int(ts) / 1e6
    return {u: (loaded.get(u, "inactive"), since.get(u)) for u in ALL_UNITS}


@contextmanager
def unit_snapshot(with_age=True):
    """Scope one read of systemd to a single command or watcher pass."""
    token = _unit_snapshot.set(_service_states(with_age))
    try:
        yield
    finally:
        _unit_snapshot.reset(token)


def unit_state(unit):
    """('active'|'inactive'|'failed'|..., since_ts or None). 'n/a' when systemd is not available."""
    snapshot = _unit_snapshot.get()
    if snapshot and unit in snapshot:
        return snapshot[unit]
    if not shutil.which("systemctl"):
        return "n/a", None
    state = _run(["systemctl", "is-active", unit]) or "unknown"
    since = None
    out = _run(["systemctl", "show", "-p", "ActiveEnterTimestampMonotonic", "--value", unit])
    try:
        mono_us = int(out)
        if mono_us > 0:
            since = time.time() - (time.monotonic() - mono_us / 1e6)
    except ValueError:
        pass
    return state, since


def load_toml(path):
    import tomllib
    try:
        with open(os.path.join(REPO, path), "rb") as f:
            return tomllib.load(f)
    except (OSError, ValueError):
        return {}


def bot_paths(unit):
    """(journal_dir, state_file, mode) for a bot unit, from its config file."""
    cfg_path = unit_config(unit)
    if not cfg_path:
        return None, None, None
    c = load_toml(cfg_path)
    journal = c.get("journal_dir") or (c.get("hourly") or {}).get("journal_dir")
    if not journal:
        journal = "data/journal-hourly" if "hourly" in unit else "data/journal"
    state = ((c.get("risk") or {}).get("state_file") or (c.get("hourly") or {}).get("state_file")
             or (c.get("rewards") or {}).get("state_file"))
    mode = ((c.get("execution") or {}).get("mode") or (c.get("hourly") or {}).get("mode")
            or (c.get("rewards") or {}).get("mode") or "paper")
    return journal, state, mode


# ---------------------------------------------------------------- journals
def run_dirs(journal_dir, max_age_s=None):
    """Run directories of a journal, oldest first (names are YYYYmmdd-HHMMSS)."""
    root = os.path.join(REPO, journal_dir)
    try:
        names = sorted(n for n in os.listdir(root) if os.path.isfile(os.path.join(root, n, "events.jsonl")))
    except OSError:
        return []
    out = [os.path.join(root, n) for n in names]
    if max_age_s is not None:
        now = time.time()
        out = [d for d in out if now - os.path.getmtime(os.path.join(d, "events.jsonl")) < max_age_s]
    return out


_WANTED = ('"type":"settle"', '"type":"fill"', '"type":"kill"', '"type":"start"', '"type":"status"',
           '"type":"pause"', '"type":"order_rejected"', '"type":"stopped"', '"type":"rstatus"', '"type":"rday"', '"type":"mm_report"',
           '"type":"rlive')            # rlive, rlive_market, rlive_fill, rlive_done, ...: the live rewards test


def read_events(run_dir, since_ts=0.0, kind=None):
    """Only the event types we report on (fv/filters/quote lines are skipped without parsing)."""
    out = []
    needle = f'"type":"{kind}"' if kind else None
    try:
        with open(os.path.join(run_dir, "events.jsonl")) as f:
            for line in f:
                if needle:
                    if needle not in line:
                        continue
                elif not any(w in line for w in _WANTED):
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("t", 0) >= since_ts and (kind is None or e.get("type") == kind):
                    out.append(e)
    except OSError:
        pass
    return out


def last_event(journal_dir, type_, max_bytes=6_000_000):
    """The newest journal record of a type (newest run first; only the last `max_bytes` of a file are read), or None."""
    needle = f'"type":"{type_}"'
    for d in reversed(run_dirs(journal_dir)):
        path = os.path.join(d, "events.jsonl")
        try:
            with open(path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - max_bytes))
                lines = f.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if needle in line:
                try:
                    return json.loads(line)
                except ValueError:
                    continue
    return None


def events_since(journal_dir, since_ts, kind=None):
    ev = []
    for d in run_dirs(journal_dir, max_age_s=time.time() - since_ts + 3600):
        ev.extend(read_events(d, since_ts, kind))
    ev.sort(key=lambda e: e.get("t", 0))
    return ev


def day_start_ts(day=None):
    day = day or today_utc()
    return datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()


def risk_state(state_file):
    if not state_file:
        return {}
    try:
        return json.load(open(os.path.join(REPO, state_file)))
    except (OSError, ValueError):
        return {}


def bot_summary(unit, since_ts=None):
    """Everything /status needs for one bot. PnL of the day comes from the risk state file (survives restarts)."""
    journal, state_file, mode = bot_paths(unit)
    state, since = unit_state(unit)
    day_only = since_ts is None
    since_ts = since_ts if since_ts is not None else day_start_ts()
    ev = events_since(journal, since_ts) if journal else []
    today = today_utc()
    settles = [e for e in ev if e["type"] == "settle" and
               (not day_only or e.get("settlement_day", today) == today)]
    fills = [e for e in ev if e["type"] == "fill"]
    rs = risk_state(state_file)
    by_day = rs.get("realized_by_day", {})
    pnl_today = by_day.get(today_utc())
    if pnl_today is None:
        pnl_today = sum(e.get("pnl", 0) for e in settles if e["t"] >= day_start_ts())
    last_status = next((e for e in reversed(ev) if e["type"] == "status"), None)
    return {
        "unit": unit, "state": state, "since": since, "mode": mode, "live_flag": unit_is_live(unit),
        "config": unit_config(unit), "journal": journal,
        "pnl_today": pnl_today, "pnl_by_day": by_day, "pnl_all": sum(by_day.values()) if by_day else None,
        "peer_stopped": rs.get("peer_stop_day") == today_utc(),
        "manual_hold": bool(rs.get("kill_hold") and rs.get("kill_streak", 0) >= 2),
        "killed": rs.get("killed_day") == today_utc(), "kill_reason": rs.get("kill_reason", ""),
        "settles": settles, "fills": fills,
        "wins": sum(1 for e in settles if e.get("pnl", 0) > 0), "losses": sum(1 for e in settles if e.get("pnl", 0) < 0),
        "open_worst": (last_status or {}).get("open_worst"),
        "rejected": sum(1 for e in ev if e["type"] == "order_rejected"),
    }


def _own_budget(conf):
    """reports/162, 164: a live unit that spends its own test money (no peers), not the fleet's: pmbot-daily-live, pmbot-hour-above-live."""
    return (conf.get("lock") or {}).get("zone") in ("daily", "hour") and (conf.get("risk") or {}).get("peer_budget") == "enforce"


def own_budget_line(s):
    """reports/162: one line for a unit with its own budget: what the test earned, what is in the market, how far its loss limit is. "" = none."""
    from .bot import day_budget
    cfg = s.get("config")
    conf = load_toml(cfg) if cfg else {}
    risk = conf.get("risk") or {}
    if conf.get("mirror"):                                           # reports/190: it keeps these numbers itself
        m, rs = conf["mirror"], risk_state(risk.get("state_file"))
        if not rs:
            return ""
        used = sum(max(0.0, p["cost"] - p["got"]) for p in rs["positions"].values()) + sum(o["usd"] for o in rs["orders"].values() if o["side"] == "BUY" and not o.get("freed"))
        line = f"свои деньги теста, итог {rs['realized']:+.2f}$ · в рынке {used:.2f}$ из {m['max_usd']:g}$"
        return line + (" · тест остановлен по потерям" if rs["over"] else f" · до остановки теста {m['test_stop'] + rs['realized'] - used:.2f}$")
    if not _own_budget(conf):
        return ""
    try:
        day, cap, start = today_utc(), float(risk.get("capital_limit") or 0), float(risk["peer_loss_limit"])      # cap 0: counted from the start of the test
        b = day_budget.available(risk_state(risk["state_file"]), [], day, day, start, since=risk["capital_since"],
                                 capital_limit=cap, open_limit=float(risk["peer_open_limit"]))
    except (ValueError, KeyError, IndexError, AttributeError, TypeError, OSError, OverflowError):
        return "не удалось проверить деньги теста"
    room = (cap or start) + b.capital_realized - b.capital_peak
    line = f"свои деньги теста, итог {b.capital_realized:+.2f}$ · в рынке {b.capital_reserved:.2f}$ из {risk['peer_open_limit']:g}$"
    return line + (" · тест остановлен по потерям" if room < day_budget.buy_reserve(5, (conf.get("lock") or {}).get("a_min") or .95) else f" · до остановки теста {room:.2f}$")


def shared_budget_line(units):
    """Read the configured live group and report one snapshot of today's buying room."""
    from .bot import day_budget
    for s in units:
        cfg = s.get("config")
        conf = load_toml(cfg) if cfg else {}
        risk = conf.get("risk") or {}
        mode = risk.get("peer_budget", "off")
        if mode not in ("observe", "enforce") or _own_budget(conf):      # own_budget_line: its own test money
            continue
        try:
            day = today_utc()
            limit = float(risk["peer_loss_limit"])
            peers = [os.path.join(REPO, p) for p in risk["peer_state_files"]]
            since = risk.get("capital_since", "")
            capital = risk.get("capital_limit", 0.)
            exposure = risk.get("peer_open_limit", 0.)
            b = day_budget.available(risk_state(risk["state_file"]), peers, day, day, limit,
                                     since=since, capital_limit=capital, open_limit=exposure)
        except (ValueError, KeyError, IndexError, AttributeError, TypeError, OSError, OverflowError):
            return "Не удалось проверить общий остаток на сегодня."
        label = "До покупки" if mode == "enforce" else "Только оценка"
        action = "общая пауза" if b.stopped else f"остаток {b.room:.2f}$"
        line = f"{label} · дневной порог −{limit:g}$ · в резерве {b.reserved:.2f}$ · {action}"
        if since:
            line += f"\n🛡 С {since} UTC общий порог −{capital or limit:g}$ без сброса · итог {b.capital_realized:+.2f}$"
            if capital:
                line += f" · лучший итог на конец дня {b.capital_peak:+.2f}$ · запас {b.capital_room:.2f}$"
            line += f" · резерв {b.capital_reserved:.2f}$"
            if exposure:
                line += f" из {exposure:g}$ на все открытые заявки и позиции"
            if b.room < day_budget.buy_reserve(5, .93) and not b.stopped:
                line += " · на 5 акций по 0.93 не хватает"
        return line
    return ""


def resume_after_stop():
    """Remove the STOP file and clear a kill that was caused by it (daily-loss kills stay until the next UTC day)."""
    removed = False
    if os.path.exists(KILL_FILE):
        os.remove(KILL_FILE)
        removed = True
    cleared = []
    for unit in BOT_UNITS:
        _, state_file, _ = bot_paths(unit)
        if not state_file:
            continue
        p = os.path.join(REPO, state_file)
        rs = risk_state(state_file)
        if rs.get("killed_day") and str(rs.get("kill_reason", "")).startswith("kill file"):
            rs["killed_day"], rs["kill_reason"] = None, ""
            tmp = p + ".tmp"
            with open(tmp, "w") as f:
                json.dump(rs, f)
            os.replace(tmp, p)
            cleared.append(unit)
    return removed, cleared


# ---------------------------------------------------------------- server and git
def server_health():
    h = {}
    try:
        h["load"] = os.getloadavg()
    except OSError:
        h["load"] = None
    h["cpus"] = os.cpu_count()
    try:
        mi = dict(line.split(":", 1) for line in open("/proc/meminfo"))
        kb = lambda k: int(mi[k].split()[0])  # noqa: E731
        h["mem_total_mb"] = kb("MemTotal") // 1024
        h["mem_avail_mb"] = kb("MemAvailable") // 1024
        h["swap_used_mb"] = (kb("SwapTotal") - kb("SwapFree")) // 1024
    except (OSError, KeyError, ValueError):
        pass
    du = shutil.disk_usage(REPO)
    h["disk_free_gb"] = du.free / 1e9
    h["disk_total_gb"] = du.total / 1e9
    try:
        h["uptime_s"] = float(open("/proc/uptime").read().split()[0])
    except OSError:
        pass
    rec = os.path.join(REPO, "data", "rec")
    if os.path.isdir(rec):
        h["rec_gb"] = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(rec) for f in fs) / 1e9
    return h


def git_info():
    return {
        "branch": _run(["git", "rev-parse", "--abbrev-ref", "HEAD"]),
        "commit": _run(["git", "log", "-1", "--format=%h %s (%cr)"]),
    }


def journal_tail(unit, n=15):
    if not shutil.which("journalctl"):
        return "journalctl is not available here"
    return _run(["journalctl", "-u", unit, "-n", str(n), "--no-pager", "-o", "cat"], timeout=15)[-3500:]


# ---------------------------------------------------------------- formatting (plain text, Russian)
def fmt_money(x):
    return "—" if x is None else f"{x:+.2f}$"


def fmt_age(ts):
    if not ts:
        return "—"
    s = int(time.time() - ts)
    if s < 3600:
        return f"{s // 60} мин"
    if s < 86400:
        return f"{s // 3600} ч {s % 3600 // 60} мин"
    return f"{s // 86400} д {s % 86400 // 3600} ч"


STATE_RU = {"active": "🟢 работает", "inactive": "⚪ выключен", "failed": "🔴 упал", "activating": "🟡 запускается",
            "deactivating": "🟡 останавливается", "n/a": "n/a"}


def rewards_summary(unit="pmbot-rewards"):
    """Latest status of the liquidity-rewards farmer (an `rstatus` journal event every 5 minutes), or None."""
    journal, _, mode = bot_paths(unit)
    state, since = unit_state(unit)
    if not journal:
        return None
    evs = events_since(journal, time.time() - 8 * 86400)
    ev = [e for e in evs if e["type"] == "rstatus"]
    if not ev and state in ("inactive", "unknown", "n/a"):
        return None
    days = {}
    for e in evs:                                   # the close of each UTC day (the last one wins after restarts)
        if e["type"] == "rday" and e.get("day"):
            days[e["day"]] = e
    return {"unit": unit, "state": state, "since": since, "mode": mode or "paper", "status": ev[-1] if ev else None,
            "days": [days[d] for d in sorted(days)]}


def rewards_live_summary(unit="pmbot-rewards-live"):
    """The latest live test of the rewards rule (REAL MONEY): its market, the exchange's own numbers next to the paper
    estimate, how it ended, and what the exchange credited for that market (wallet file, pmbot-wallet.timer). None when
    it never ran."""
    journal, _, _ = bot_paths(unit)
    state, since = unit_state(unit)
    if not journal:
        return None
    evs = [e for e in events_since(journal, time.time() - 8 * 86400)
           if e["type"].startswith("rlive") or e["type"] in ("start", "kill")]
    heads = [i for i, e in enumerate(evs) if e["type"] == "start" or (e["type"] == "kill" and "live gate" in str(e.get("reason")))]
    if not heads:
        return None
    run = evs[heads[-1]:]

    def last(kind):
        return next((e for e in reversed(run) if e["type"] == kind), None)
    market = last("rlive_market")
    out = {"unit": unit, "state": state, "since": since, "tests": sum(evs[i]["type"] == "start" for i in heads),
           "refused": run[0].get("reason") if run[0]["type"] == "kill" else None, "start": run[0], "market": market,
           "done": last("rlive_done"), "no_market": last("rlive_no_market"), "check": last("rlive_check"),
           "samples": [e for e in run if e["type"] == "rlive"], "fills": [e for e in run if e["type"] == "rlive_fill"],
           "earn": {}, "earn_days": [], "pct_now": None, "history": [], "earn_all": {}}
    for k, i in enumerate(heads):                   # every test of the 8 days: its market, how it ended, what it left
        seg = evs[i:heads[k + 1] if k + 1 < len(heads) else len(evs)]
        mk_ = next((e for e in seg if e["type"] == "rlive_market"), None)
        dn = next((e for e in reversed(seg) if e["type"] == "rlive_done"), None)
        out["history"].append({"t": seg[0].get("t"), "question": (mk_ or {}).get("question"), "cid": (mk_ or {}).get("cid"),
                               "refused": seg[0].get("reason") if seg[0]["type"] == "kill" else None,
                               "why": (dn or {}).get("why"), "quoted_min": (dn or {}).get("quoted_min"),
                               "position": (dn or {}).get("position"), "earned": (dn or {}).get("exch_earned")})
    try:
        rw = json.load(open(os.path.join(REPO, WALLET_FILE))).get("rewards") or {}
    except (OSError, ValueError):
        rw = {}
    cid = (market or {}).get("cid")
    out["earn_days"] = sorted(rw.get("earn") or {})
    out["earn_all"] = {d: round(sum(m.values()), 4) for d, m in (rw.get("earn") or {}).items()}
    if cid:
        out["earn"] = {d: m[cid] for d, m in (rw.get("earn") or {}).items() if cid in m}
        out["pct_now"] = (rw.get("pct") or {}).get(cid)
    return out


def format_rewards_live():
    """Plain-text block of the live rewards test for the server report; empty string when it never ran."""
    out = []
    for unit in REWARD_LIVE_UNITS:
        r = rewards_live_summary(unit)
        if not r:
            continue
        out.append(f"{unit} [LIVE] {STATE_RU.get(r['state'], r['state'])} {fmt_age(r['since'])}; тестов за 8 дней: {r['tests']}")
        if r["refused"]:
            out.append(f"  запуск отклонён: {r['refused']}")
            continue
        m, d = r["market"], r["done"]
        if not m:
            out.append("  рынок не выбран" + (f" (подходящих нет: вид {r['no_market'].get('test_kind')})" if r["no_market"] else " (ещё выбирает)"))
            continue
        out.append(f"  рынок: {m.get('question')} | пул {m.get('rate')}$/день, конкуренция {m.get('comp')}, "
                   f"{'мы одни в зоне' if m.get('empty') else 'в зоне есть другие'}, вид теста {m.get('test_kind')}")
        sm = r["samples"]
        pcts = [x["exch_pct"] for x in sm if "exch_pct" in x and len(x.get("bids") or {}) == 2]
        if sm:
            x = sm[-1]
            out.append(f"  замеров {len(sm)}; последний: доля по бирже {x.get('exch_pct', 'нет ответа')}%, по расчёту "
                       f"{100 * x.get('paper_share', 0):.1f}%, заявки считаются биржей: {x.get('scoring', 'нет ответа')}, "
                       f"заявки {x.get('bids')}")
        if pcts:
            out.append(f"  доля по бирже за тест: средняя {sum(pcts) / len(pcts):.1f}%, мин {min(pcts):.1f}%, макс {max(pcts):.1f}%")
        for fl in r["fills"]:
            out.append(f"  ИСПОЛНЕНИЕ: {'Да' if fl.get('side') == 'Y' else 'Нет'} {fl.get('size')} по {fl.get('price')}")
        if d:
            out.append(f"  итог: конец по причине {d.get('why')}; заявки стояли {d.get('quoted_min')} мин; БИРЖА НАЧИСЛИЛА "
                       f"{d.get('exch_earned')}$, бумага записала бы {d.get('paper_reward')}$; доля по бирже: лучшая "
                       f"{d.get('exch_pct_max')}%, средняя {d.get('exch_pct_mean')}%, в конце {d.get('exch_pct_last')}%; сжали вдвое "
                       f"через {d.get('squeezed_after_min')} мин; исполнений {d.get('fills')}; позиция {d.get('position')}; "
                       f"заявок осталось открытыми {d.get('orders_left_open')}")
        if r["earn"]:
            out.append("  счётчик биржи по этому рынку за день: " + ", ".join(f"{k}: {v:.4f}$" for k, v in sorted(r["earn"].items())))
        elif r["earn_days"]:
            out.append(f"  начислений биржи по этому рынку пока нет (дни в ответе биржи: {', '.join(r['earn_days'])})")
        else:
            out.append("  начисления биржи ещё не прочитаны (pmbot-wallet.timer)")
    return "\n".join(out)


def format_rewards():
    """Plain-text block for the server report; empty string when the farmer never ran."""
    out = []
    for unit in REWARD_UNITS:
        r = rewards_summary(unit)
        if not r:
            continue
        out.append(f"{unit} [{r['mode']}] {STATE_RU.get(r['state'], r['state'])} {fmt_age(r['since'])}")
        st = r["status"]
        if not st:
            out.append("  статуса ещё нет")
            continue
        out.append(f"  рынков {st['markets']}, котирует {st['quoting']} (из них без конкурентов {st.get('alone_now', '?')}), "
                   f"заявок на {st['bids_usd']}$; доля пулов сейчас ≈ {st['rate_now']}$/день")
        out.append(f"  награды (оценка по стакану): сегодня {fmt_money(st['rewards_today'])}, всего {fmt_money(st['rewards_total'])}; "
                   f"по показателю биржи: всего {fmt_money(st.get('official_total'))}; "
                   f"из них там, где мы одни в зоне: {fmt_money(st.get('alone_total'))}")
        out.append(f"  исполнений сегодня {st['fills_today']}, всего {st['fills_total']}; хеджей всего {st.get('hedges_total', 0)}, "
                   f"потеряно на них {fmt_money(-(st.get('hedge_loss_total') or 0))}; без хеджа остаётся на {st.get('unhedged_usd', 0)}$")
        out.append(f"  позиции: стоимость {st['inv_value']}$ при затратах {st['inv_cost']}$, открыто "
                   f"{fmt_money(st['open_pnl'])}; реализовано {fmt_money(st['realized'])}; "
                   f"торговля сегодня {fmt_money(st['trading_pnl_today'])}")
        out.append(f"  итого (награды по стакану + торговля): {fmt_money(st['total_pnl'])}; "
                   f"осторожно (меньшая оценка, без рынков, где мы одни): {fmt_money(st.get('cautious_pnl'))}"
                   + ("  ⛔ котировки выключены до 00:00 UTC" if st.get("halted") else "")
                   + ("  ⚠️ фид молчит, котировок нет" if st.get("feed") is False else ""))
        if "honest_pnl" in st:
            out.append(f"  ЧЕСТНО (награды только там, где другие держат половину пула, с 15 ноября, + вся торговля): "
                       f"сегодня {fmt_money(st.get('honest_today'))}, всего {fmt_money(st['honest_pnl'])}")
    return "\n".join(out)


@unit_snapshot()
def format_status():
    lines = []
    total = total_live = 0.0
    for unit in BOT_UNITS:
        s = bot_summary(unit)
        if s["state"] in ("inactive", "unknown", "n/a") and not s["settles"] and s["pnl_today"] in (None, 0):
            continue
        mode = "LIVE 💰" if s["mode"] == "live" else "paper"
        lines.append(f"{unit} [{mode}] {STATE_RU.get(s['state'], s['state'])} {fmt_age(s['since'])}")
        lines.append(f"  сегодня: {fmt_money(s['pnl_today'])}  окон: {len(s['settles'])} "
                     f"(+{s['wins']}/−{s['losses']})  исполнений: {len(s['fills'])}")
        if s["pnl_all"] is not None:
            lines.append(f"  всего: {fmt_money(s['pnl_all'])} за {len(s['pnl_by_day'])} дн.")
        if s["open_worst"]:
            lines.append(f"  открытый риск: {s['open_worst']:.2f}$")
        if s["killed"]:
            lines.append(f"  ⛔ kill switch: {s['kill_reason']}")
        total += s["pnl_today"] or 0
        if s["mode"] == "live":
            total_live += s["pnl_today"] or 0
    if not lines:
        lines.append("ни один бот не запущен")
    for unit in ["pmbot-recorder"] + WEATHER_UNITS + RESEARCH_UNITS:
        st, since = unit_state(unit)
        if st not in ("inactive", "unknown"):
            note = rec_note(unit)
            lines.append(f"{unit}: {STATE_RU.get(st, st)} {fmt_age(since)}" + (f" · {note}" if note else ""))
    if os.path.exists(KILL_FILE):
        lines.append("⛔ файл STOP есть: торговля остановлена (/resume — снять)")
    g = git_info()
    w = wallet_line()
    if w:
        lines.append(w)
    # real money and paper apart: one sum of both read as a real loss on 11 Nov (paper -16.9$, real +0.4$)
    lines.append(f"\nсегодня реальные деньги: {fmt_money(total_live)} · бумага: {fmt_money(total - total_live)}")
    lines.append(f"код: {g['branch']} {g['commit']}")
    return "\n".join(lines)


def rec_note(unit):
    """The data note of a recorder unit in /status ('' for the others)."""
    if unit in WEATHER_UNITS:
        return weather_rec_note()
    if unit in STATUS_FILES:
        return status_file_note(unit)
    if unit in RESEARCH_UNITS:
        return feeds_note()
    return ""


def status_file_note(unit, max_age_s=2 * 86400):
    """The note a recorder or probe wrote into its status file (reports/119); '' when there is none or it is older than max_age_s."""
    try:
        d = json.load(open(os.path.join(REPO, STATUS_FILES[unit])))
    except (OSError, ValueError, KeyError):
        return ""
    if time.time() - float(d.get("t") or 0) > max_age_s:
        return ""
    return str(d.get("note") or "")[:200]


def feeds_note():
    """What the price-source recorder holds: 'записано 41 МБ (12 ч)'; '' before its first file."""
    d = os.path.join(REPO, FEEDS_DIR)
    try:
        files = [f for f in os.listdir(d) if f.endswith((".csv", ".csv.gz"))]
        size = sum(os.path.getsize(os.path.join(d, f)) for f in files)
    except OSError:
        return ""
    return f"записано {size / 1e6:.0f} МБ ({len(files)} ч)" if files else ""


def weather_rec_note(now=None):
    """What the weather recorder wrote today (UTC), e.g. 'сегодня 3.2 МБ'; '' before its first write of the day."""
    d = os.path.join(REPO, WEATHER_DIR, time.strftime("%Y-%m-%d", time.gmtime(now or time.time())))
    try:
        size = sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d))
    except OSError:
        return ""
    return f"сегодня {size / 1e6:.1f} МБ"


def wallet_line():
    """Last real wallet balance (pmbot-wallet.timer): the check of live PnL against money, not against journals."""
    try:
        w = json.load(open(os.path.join(REPO, WALLET_FILE)))
    except (OSError, ValueError):
        return ""
    when = datetime.fromtimestamp(w.get("t", 0), timezone.utc).strftime("%H:%M UTC")
    if "usd" not in w:
        return f"кошелёк: нет данных ({w.get('error', '?')}, {when})"
    pos = f" + позиции ≈ {w['positions_value']:.2f}$" if w.get("positions_value") else ""
    if w.get("redeemable_value"):
        pos += f", из них к погашению {w['redeemable_value']:.2f}$"
    if w.get("positions_error"):
        pos = ", оценка позиций недоступна"
    return f"кошелёк: {w['usd']:.2f}${pos} ({when})"


_Q_WANTED = ('"type":"fv"', '"type":"fill"', '"type":"settle"', '"type":"order_placed"', '"type":"order_cancelled"',
             '"type":"status"', '"type":"lock_entry"', '"type":"lock_miss"', '"type":"prewarm"')


def _pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def quality(journal_dir, since_ts):
    """Per bot since `since_ts`: markout 60 s after each fill (book mid of our token minus the price, cents per
    share: the main metric of reports/40), windows with a pair / one side only, order latency, event-loop lag."""
    fv, fills, settles, lat_p, lat_c = {}, [], [], [], []
    lag_max, lag_blocks = 0, 0
    # lock bots: taker orders sent, how they ended, how long the exchange took to answer
    lock = {"entries": 0, "misses": 0, "errors": 0, "ms": [], "prewarm_ms": [], "lag_late": 0}
    for d in run_dirs(journal_dir, max_age_s=time.time() - since_ts + 3600):
        first_blocks = last_blocks = None
        first_late = last_late = None
        try:
            f = open(os.path.join(d, "events.jsonl"))
        except OSError:
            continue
        with f:
            for line in f:
                if not any(w in line for w in _Q_WANTED):
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("t", 0) < since_ts:
                    continue
                t = e["type"]
                if t == "fv":
                    if e.get("mid") is not None:
                        fv.setdefault(e["key"], []).append((e["t"] * 1000, e["mid"]))
                elif t == "fill":
                    fills.append(e)
                elif t == "settle":
                    settles.append(e)
                elif t == "order_placed" and e.get("latency_ms") is not None:
                    lat_p.append(e["latency_ms"])
                elif t == "order_cancelled" and e.get("latency_ms") is not None:
                    lat_c.append(e["latency_ms"])
                elif t == "status":
                    st = e.get("stats") or {}
                    lag_max = max(lag_max, st.get("lag_max_ms", 0) or 0)
                    if st.get("lag_blocks") is not None:
                        first_blocks = st["lag_blocks"] if first_blocks is None else first_blocks
                        last_blocks = st["lag_blocks"]
                    if st.get("lag_over_100ms") is not None:
                        first_late = st["lag_over_100ms"] if first_late is None else first_late
                        last_late = st["lag_over_100ms"]
                elif t == "lock_entry" and not e.get("maker"):
                    lock["entries"] += 1
                    if e.get("ms") is not None:
                        lock["ms"].append(e["ms"])
                elif t == "lock_miss":
                    lock["errors" if e.get("error") else "misses"] += 1
                    if e.get("ms") is not None and not e.get("error"):
                        lock["ms"].append(e["ms"])
                elif t == "prewarm" and e.get("ms") is not None:
                    lock["prewarm_ms"].append(e["ms"])
        if first_blocks is not None:
            lag_blocks += last_blocks - first_blocks
        if first_late is not None:
            lock["lag_late"] += max(last_late - first_late, 0)
    num = den = 0.0
    for e in fills:
        tr = fv.get(e["key"], [])
        j = bisect.bisect_left([x[0] for x in tr], e.get("ts", e["t"] * 1000) + 60_000)
        if j < len(tr):
            mid = tr[j][1] if e["side"] == "U" else 1 - tr[j][1]
            num += (mid - e["price"]) * 100 * e["size"]
            den += e["size"]
    traded = {e["key"] for e in fills}
    settles = [e for e in settles if e["key"] in traded]    # not wallet leftovers settled again after a restart
    paired = sum(1 for e in settles if min(e.get("up", 0), e.get("down", 0)) >= 0.8 * max(e.get("up", 0), e.get("down", 0)) > 0)
    one = sum(1 for e in settles if min(e.get("up", 0), e.get("down", 0)) < 1e-9)
    return {"fills": len(fills), "markout60": num / den if den else None, "windows": len(settles), "paired": paired,
            "one_sided": one, "pnl": sum(e.get("pnl", 0) for e in settles),
            "place_ms": (_pct(lat_p, .5), _pct(lat_p, .95)), "cancel_ms": (_pct(lat_c, .5), _pct(lat_c, .95)),
            "lag_max_ms": lag_max, "lag_blocks": lag_blocks,
            "lock": {"entries": lock["entries"], "misses": lock["misses"], "errors": lock["errors"],
                     "ms": (_pct(lock["ms"], .5), _pct(lock["ms"], .95)),
                     "prewarm_ms": _pct(lock["prewarm_ms"], .5), "lag_late": lock["lag_late"]}}


def format_quality(hours=24):
    """Quality table for the hourly report (reports/42 items 5-7): judge v3 by markout, not by a few windows."""
    since = time.time() - hours * 3600
    out = [f"за {hours:g} ч; маркаут-60 = цена нашей стороны через 60 с минус цена покупки, ¢ на акцию (> 0 хорошо)"]
    for unit in BOT_UNITS:
        journal, _, mode = bot_paths(unit)
        if not journal or not run_dirs(journal, max_age_s=hours * 3600 + 3600):
            continue
        q = quality(journal, since)
        if not q["fills"] and not q["windows"]:
            continue
        mk = f"{q['markout60']:+.1f}¢" if q["markout60"] is not None else "—"
        line = (f"{unit} [{mode}]: исполнений {q['fills']}, маркаут-60 {mk}, окон {q['windows']} "
                f"(пара {q['paired']}, одна сторона {q['one_sided']}), P&L {fmt_money(q['pnl'])}")
        if q["place_ms"][0] is not None:
            line += f"; заявка {q['place_ms'][0]:.0f}/{q['place_ms'][1]:.0f} мс (медиана/p95)"
        if q["cancel_ms"][0] is not None:
            line += f", отмена {q['cancel_ms'][0]:.0f}/{q['cancel_ms'][1]:.0f} мс"
        line += f"; лаг цикла до {q['lag_max_ms']} мс, блокировок {q['lag_blocks']}"
        lk = q["lock"]
        sent = lk["entries"] + lk["misses"] + lk["errors"]
        if sent:
            # the number that tells whether we are fast enough: how many taker orders found their ask still there
            line += (f"\n    заявок {sent}: исполнено {lk['entries']}, продажи уже не было {lk['misses']}, "
                     f"ошибок {lk['errors']}")
            if lk["ms"][0] is not None:
                line += f"; от сигнала до ответа биржи {lk['ms'][0]:.0f}/{lk['ms'][1]:.0f} мс (медиана/p95)"
            if lk["prewarm_ms"] is not None:
                line += f", прогрев рынка {lk['prewarm_ms']:.0f} мс"
        if lk["lag_late"]:
            line += f"; цикл опоздал > 100 мс {lk['lag_late']} раз"
        out.append(line)
    w = wallet_line()
    if w:
        out.append(w)
    return "\n".join(out)


def format_pnl(days=7):
    out = []
    for unit in BOT_UNITS:
        _, state_file, mode = bot_paths(unit)
        by_day = risk_state(state_file).get("realized_by_day", {})
        if not by_day:
            continue
        out.append(f"{unit} [{mode}]")
        for d in sorted(by_day)[-days:]:
            out.append(f"  {d}: {by_day[d]:+.2f}$")
        out.append(f"  итого: {sum(by_day.values()):+.2f}$")
    return "\n".join(out) or "пока нет закрытых окон"


def format_trades(n=10):
    rows = []
    for unit in BOT_UNITS:
        journal, _, _ = bot_paths(unit)
        if not journal:
            continue
        for e in events_since(journal, time.time() - 3 * 86400):
            if e["type"] == "settle":
                rows.append((e["t"], unit, e))
    rows.sort(key=lambda r: r[0])
    if not rows:
        return "сделок пока нет"
    out = []
    for t, unit, e in rows[-n:]:
        hhmm = datetime.fromtimestamp(t, timezone.utc).strftime("%m-%d %H:%M")
        pos = f"U{e.get('up', 0):.0f}/D{e.get('down', 0):.0f}" if "up" in e else f"{e.get('side', '')}"
        out.append(f"{hhmm} {unit.replace('pmbot-', '')} {e.get('key', '')} → {e.get('winner')} {pos} "
                   f"{e.get('pnl', 0):+.2f}$")
    return "\n".join(out)


def parse_cpu_stat(text):
    """First line of /proc/stat -> jiffies by kind, None if it is not there."""
    for line in text.splitlines():
        if line.startswith("cpu "):
            v = [int(x) for x in line.split()[1:]]
            v += [0] * (8 - len(v))
            user, nice, system, idle, iowait, irq, softirq, steal = v[:8]
            return {"idle": idle, "iowait": iowait, "steal": steal,
                    "total": user + nice + system + idle + iowait + irq + softirq + steal}
    return None


def cpu_shares(a, b):
    """Percent of the interval a -> b that the CPUs were busy / waiting for the disk / stolen by the hypervisor."""
    d = b["total"] - a["total"]
    if d <= 0:
        return None
    pct = lambda k: 100.0 * (b[k] - a[k]) / d  # noqa: E731
    return {"busy": 100.0 - pct("idle") - pct("iowait"), "iowait": pct("iowait"), "steal": pct("steal")}


def parse_psi(text):
    """/proc/pressure/{cpu,io,memory}: {'some': avg60, 'full': avg60} = % of the last 60 s that tasks waited."""
    out = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] in ("some", "full"):
            kv = dict(p.split("=", 1) for p in parts[1:] if "=" in p)
            if "avg60" in kv:
                out[parts[0]] = float(kv["avg60"])
    return out


def cpu_probe(cpu_s=0.25):
    """Burn cpu_s seconds of CPU time and return wall time / CPU time: ~1.0 on a free core, 2+ when this process had to
    wait for a CPU (a throttled burstable instance, a busy host or too many runnable tasks)."""
    w0, c0 = time.perf_counter(), time.process_time()
    x = 0
    while time.process_time() - c0 < cpu_s:
        for i in range(2000):
            x += i * i
    return (time.perf_counter() - w0) / max(time.process_time() - c0, 1e-9)


def short_cmd(args):
    """'/x/.venv/bin/python scripts/run_lock.py --config config/lock.toml' -> 'run_lock.py lock.toml'."""
    toks = args.split()
    name = next((os.path.basename(t) for t in toks if t.endswith(".py")), None)
    if name is None and "-m" in toks and toks.index("-m") + 1 < len(toks):
        name = toks[toks.index("-m") + 1]
    if name is None:
        name = os.path.basename(toks[0]) if toks else "?"
    m = re.search(r"--config\s+(\S+)", args)
    return name + (" " + os.path.basename(m.group(1)) if m else "")


def top_cpu(n=5):
    """Top processes by their average CPU share since start (ps pcpu = CPU time / elapsed time): [(pcpu, rss_mb, name)]."""
    try:
        out = subprocess.run(["ps", "-eo", "pcpu,rss,args", "--sort=-pcpu", "--no-headers"], capture_output=True,
                             text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    rows = []
    for line in out.splitlines()[:n + 15]:
        parts = line.split(None, 2)
        if len(rows) < n and len(parts) == 3 and not parts[2].startswith("["):          # kernel threads are '[kworker/0:1]'
            try:
                rows.append((float(parts[0]), int(parts[1]) // 1024, short_cmd(parts[2])))
            except ValueError:
                continue
    return rows


def _is_ec2():
    """True only when DMI / Xen say the machine is EC2 (or Lightsail): the metadata address is asked nowhere else."""
    for f in ("sys_vendor", "board_vendor", "bios_vendor"):
        try:
            if "amazon" in open(f"/sys/devices/virtual/dmi/id/{f}").read().lower():
                return True
        except OSError:
            pass
    try:
        return open("/sys/hypervisor/uuid").read().lower().startswith("ec2")
    except OSError:
        return False


def instance_type(timeout=1.0):
    """EC2 instance type from the instance metadata service (IMDSv2: a link-local address, no credentials are read);
    '' outside EC2, when PMBOT_NO_IMDS is set, or when the service is unreachable. 't3.*' / 't4g.*' = CPU credits."""
    if os.environ.get("PMBOT_NO_IMDS") or not _is_ec2():
        return ""
    import urllib.request
    base = "http://169.254.169.254/latest"
    try:
        req = urllib.request.Request(base + "/api/token", method="PUT", headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"})
        tok = urllib.request.urlopen(req, timeout=timeout).read().decode()
        req = urllib.request.Request(base + "/meta-data/instance-type", headers={"X-aws-ec2-metadata-token": tok})
        return urllib.request.urlopen(req, timeout=timeout).read().decode().strip()
    except Exception:  # noqa: BLE001  (IMDS disabled or no route: just no line)
        return ""


def load_report(sample_s=2.0):
    """Lines that say WHY a server is slow, not only that the load average is high (reports/48): CPU busy / disk wait /
    steal over `sample_s` seconds, the kernel's pressure numbers (PSI), a CPU speed probe and the top processes."""
    lines = []
    it = instance_type()
    if it:
        lines.append(f"тип сервера: {it}" + (" (с кредитами процессора: после их исчерпания ядро урезается)"
                                             if it.split(".")[0] in ("t2", "t3", "t3a", "t4g") else ""))
    try:
        a = parse_cpu_stat(open("/proc/stat").read())
        time.sleep(sample_s)
        b = parse_cpu_stat(open("/proc/stat").read())
        s = cpu_shares(a, b) if a and b else None
        if s:
            lines.append(f"проверка {sample_s:.0f} с: процессор занят {s['busy']:.0f} %, ждёт диск {s['iowait']:.0f} %, "
                         f"украден гипервизором {s['steal']:.0f} %")
    except (OSError, TypeError):
        pass
    try:
        psi = {k: parse_psi(open(f"/proc/pressure/{k}").read()) for k in ("cpu", "io", "memory")}
        if all(psi.values()):
            lines.append(f"давление за 60 с (доля времени, когда задачи ждали): ядро {psi['cpu'].get('some', 0):.0f} %, "
                         f"диск {psi['io'].get('some', 0):.0f} %, память {psi['memory'].get('some', 0):.0f} %")
    except OSError:
        pass
    r = cpu_probe()
    lines.append(f"проба скорости: 0.25 с работы заняли {0.25 * r:.2f} с на часах (x{r:.1f}; 1.0 норма, выше 1.5 — "
                 f"ядро урезано или занято)")
    top = top_cpu(12)                     # 26 Nov: every bot process (the owner decides what to stop or whether to buy a bigger server)
    if top:
        lines.append("топ по CPU (среднее с запуска): " + ", ".join(f"{n} {c:.0f} % ({m} МБ)" for c, m, n in top))
    return lines


def format_server():
    h = server_health()
    out = []
    if h.get("load"):
        out.append(f"CPU load: {h['load'][0]:.2f} / {h['load'][1]:.2f} / {h['load'][2]:.2f} (ядер: {h['cpus']})")
    if "mem_total_mb" in h:
        out.append(f"RAM: свободно {h['mem_avail_mb']} из {h['mem_total_mb']} МБ, swap занят {h['swap_used_mb']} МБ")
    out.append(f"диск: свободно {h['disk_free_gb']:.1f} из {h['disk_total_gb']:.1f} ГБ")
    if "rec_gb" in h:
        out.append(f"записи рекордера: {h['rec_gb']:.1f} ГБ")
    if "uptime_s" in h:
        out.append(f"аптайм сервера: {fmt_age(time.time() - h['uptime_s'])}")
    try:
        out.extend(load_report())
    except Exception:  # noqa: BLE001  (a diagnostic must never break the report)
        pass
    return "\n".join(out)
