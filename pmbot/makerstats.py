"""The live maker's results since its first real-money launch, read from its journals (reports/102).

Owner, 1 Dec: "Сделай отчет чисто от начала запуска реальных денег в тг а то не сильно понятно по цифрам". The maker's own
report (`notify.maker_report`, every 30 minutes) is ONE interval; this is the whole story in one place: the money by launch
("тест") and by day, what the orders did, how fast the exchange answered, the paper twin on the same windows and how far the
test is from its verdict.

Read-only, and never run by the live maker: the control bot (scripts/tg_bot.py: /makerall and the digest hours) calls it, so a
slow journal read cannot delay an order. A journal line is `{"t":<s>,"type":"<kind>",...}` written in time order (pmbot/bot/
journal.py), so a line's time and kind are read from its first bytes and only the wanted kinds are parsed; a big journal (the
paper twin's) is entered by a binary search on the time instead of being read from its start.
"""
import json
import os
import time
from datetime import datetime, timezone

from . import ops

UNIT = "pmbot-maker-live"
TWIN = "pmbot-maker-v2"            # the paper twin of the live rule (notify.TWINS)
WINDOW_S = 300                     # the maker quotes BTC 5-minute windows only (fairmaker._check_maker)
VERDICT_WINDOWS = 300              # reports/94, 98, 100: windows with a position the live test needs for a verdict
TYPES = frozenset({"start", "mm_config", "settle", "mm_fill", "mm_markout", "order_placed", "order_cancelled", "mm_exec",
                   "order_rejected", "mm_report", "kill"})
LAT_OPS = ("place", "cancel", "ping", "http_place", "http_cancel", "http_ping")
# a window is won when its pnl > 0 and lost when it is < 0, exactly as the 30-minute report (makerreport.Interval) and the hourly server
# report count them: a dust fill of 0.01 share that lost a tenth of a cent is a lost window there too, so the numbers agree everywhere


# ---------------------------------------------------------------- reading journals
def _head(line):
    """(t, kind) of a journal line without parsing it, or (None, None) when it is not one (a cut line)."""
    if not line.startswith(b'{"t":'):
        return None, None
    i = line.find(b",", 5)
    if i < 0:
        return None, None
    j = line.find(b'"type":"', i, i + 10)
    if j < 0:
        return None, None
    k = line.find(b'"', j + 8)
    try:
        return float(line[5:i]), line[j + 8:k].decode()
    except ValueError:
        return None, None


def _seek_since(f, size, since_ts):
    """A byte offset a little before the first line with t >= since_ts (the file is in time order): binary search on the
    lines' times, 25 short reads for a gigabyte."""
    lo, hi = 0, size
    while hi - lo > 65536:
        mid = (lo + hi) // 2
        f.seek(mid)
        f.readline()                                        # the rest of the line the offset fell into
        t, _ = _head(f.readline())
        if t is None or t >= since_ts:                       # (a broken line or the end: look earlier, never skip data)
            hi = mid
        else:
            lo = mid
    return lo


def read_since(journal_dir, since_ts=0.0, types=TYPES, until_ts=None):
    """The parsed events of `types` with since_ts <= t < until_ts from every run of a journal, oldest first."""
    out = []
    for d in ops.run_dirs(journal_dir):
        path = os.path.join(d, "events.jsonl")
        try:
            if os.path.getmtime(path) < since_ts:
                continue
            size = os.path.getsize(path)
            with open(path, "rb") as f:
                if since_ts > 0 and size > 1_000_000:
                    pos = _seek_since(f, size, since_ts)
                    f.seek(pos)
                    if pos:
                        f.readline()
                for line in f:
                    t, kind = _head(line)
                    if t is None or t < since_ts:
                        continue
                    if until_ts is not None and t >= until_ts:
                        break
                    if kind not in types:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    e["_run"] = os.path.basename(d)
                    out.append(e)
        except OSError:
            continue
    out.sort(key=lambda e: e.get("t", 0))
    return out


def run_spans(journal_dir):
    """[(run name, first t, last t)] of every run of a journal: when the process was alive (a 'run' is one start of the unit)."""
    out = []
    for d in ops.run_dirs(journal_dir):
        path = os.path.join(d, "events.jsonl")
        try:
            size = os.path.getsize(path)
            with open(path, "rb") as f:
                first, _ = _head(f.readline())
                f.seek(max(0, size - 65536))
                last = None
                for line in f.read().splitlines():
                    t, _ = _head(line)
                    last = t if t is not None else last
        except OSError:
            continue
        if first is not None and last is not None:
            out.append((os.path.basename(d), first, last))
    return out


def launch_marks(unit=UNIT):
    """[(time, tag)] oldest first: the one-time start markers deploy/install_units.sh leaves in data/state (.started-<unit> for the
    first launch, .started-<unit>@test2 for the next one); their modification time is when that launch began."""
    state_dir = os.path.join(ops.REPO, "data", "state")
    out = []
    try:
        for n in os.listdir(state_dir):
            if n == f".started-{unit}" or n.startswith(f".started-{unit}@"):
                out.append((os.path.getmtime(os.path.join(state_dir, n)), n.partition("@")[2]))
    except OSError:
        pass
    return sorted(out)


# ---------------------------------------------------------------- numbers
def _q(xs, f):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(f * len(xs)))] if xs else None


def _lat(xs):
    return {"n": len(xs), "med": _q(xs, 0.5), "p95": _q(xs, 0.95)} if xs else None


def window_end(key):
    """Epoch second a window of the key 'btc-1796148600' ends."""
    return int(str(key).rsplit("-", 1)[1]) + WINDOW_S


def day_of(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


def rule_label(mm_config):
    """Which maker rule a run quoted (its mm_config record): 'v3' (k_time), 'v2' (dog_spread + gate_bp), else the old one."""
    m = (mm_config or {}).get("maker") or {}
    if (m.get("k_time") or 0) > 0:
        return "v3"
    if (m.get("dog_spread") or 0) > 0 and (m.get("gate_bp") or 0) > 0:
        return "v2"
    return "старое"


def stats(ev, hours=0.0):
    """Everything the report says about the events of one launch (or of all of them)."""
    settles = {}
    for e in ev:
        if e["type"] == "settle" and e.get("key") not in settles:      # a window settled twice (a restart) counts once
            settles[e["key"]] = e
    pnls = [float(s.get("pnl") or 0.0) for s in settles.values()]
    ups = [float(s.get("up") or 0.0) for s in settles.values()]
    dns = [float(s.get("down") or 0.0) for s in settles.values()]
    fills = [e for e in ev if e["type"] == "mm_fill"]
    shares = sum(float(e["size"]) for e in fills)
    notional = sum(float(e["size"]) * float(e["price"]) for e in fills)
    placed = [e for e in ev if e["type"] == "order_placed"]
    cancels = [e for e in ev if e["type"] == "order_cancelled"]
    rejected = {}
    for e in ev:
        if e["type"] == "order_rejected":
            rejected[e.get("code") or "?"] = rejected.get(e.get("code") or "?", 0) + 1
    mo = {}
    for e in ev:
        if e["type"] == "mm_markout" and e.get("d") is not None:
            a = mo.setdefault(int(e["h"]), [0.0, 0.0])
            a[0] += float(e["d"]) * float(e["size"])
            a[1] += float(e["size"])
    lat = {}
    for e in ev:
        if e["type"] != "mm_report":
            continue
        for op, x in ((e.get("lat") or {}).items()):
            if op in LAT_OPS and isinstance(x, dict) and x.get("n"):
                a = lat.setdefault(op, [0, 0.0, 0.0])
                a[0] += x["n"]
                a[1] += x["n"] * float(x.get("med") or 0.0)
                a[2] += x["n"] * float(x.get("p95") or 0.0)
    rules = []
    for e in ev:
        if e["type"] == "mm_config":
            r = rule_label(e)
            if r not in rules:
                rules.append(r)
    by_day = {}
    for k, p in zip(settles, pnls):
        try:
            day = day_of(window_end(k))
        except (ValueError, IndexError, OverflowError, OSError):
            continue                                                   # a key that is not '<asset>-<epoch>'
        a = by_day.setdefault(day, [0, 0.0])
        a[0] += 1
        a[1] += p
    kills = [e for e in ev if e["type"] == "kill"]
    return {
        "windows": len(pnls), "won": sum(p > 0 for p in pnls), "lost": sum(p < 0 for p in pnls), "pnl": sum(pnls),
        "best": max(pnls) if pnls else None, "worst": min(pnls) if pnls else None,
        "paired": sum(1 for u, d in zip(ups, dns) if u > 1e-9 and d > 1e-9),
        "paired_shares": sum(min(u, d) for u, d in zip(ups, dns)), "unpaired_shares": sum(abs(u - d) for u, d in zip(ups, dns)),
        "cost": sum(float(s.get("cost") or 0.0) for s in settles.values()),
        "fills": len(fills), "shares": shares, "notional": notional, "avg_price": notional / shares if shares else None,
        "per_share_c": 100 * sum(pnls) / shares if shares else None,
        "orders": len(placed), "filled_orders": len({e.get("order_id") for e in ev if e["type"] == "mm_exec"}),
        "rejected": rejected, "cancel_calls": len(cancels), "cancel_late": sum(1 for e in cancels if e.get("not_canceled")),
        "place_ms": _lat([e["latency_ms"] for e in placed if e.get("latency_ms") is not None]),
        "cancel_ms": _lat([e["latency_ms"] for e in cancels if e.get("latency_ms") is not None]),
        "reported_ms": {op: {"n": a[0], "med": a[1] / a[0], "p95": a[2] / a[0]} for op, a in lat.items()},
        "markout_c": {h: 100 * a[0] / a[1] for h, a in sorted(mo.items()) if a[1]},
        "rules": rules, "hours": hours, "by_day": by_day, "keys": list(settles),
        "kills": [{"t": e["t"], "reason": e.get("reason", "")} for e in kills],
        "last_order_t": placed[-1]["t"] if placed else None,
    }


def hours_in(spans, t0, t1, first_order=None):
    """Hours the process was alive inside [t0, t1). With `first_order` ({run name: t of its first order}) only the time from each
    run's first order on: after a cold start the maker waits ~30 minutes for Binance history before it quotes, and the pace of
    windows is a pace of quoting."""
    total = 0.0
    for name, a, b in spans:
        if first_order is not None:
            if name not in first_order:
                continue
            a = max(a, first_order[name])
        total += max(0.0, min(b, t1) - max(a, t0))
    return total / 3600.0


def twin_compare(live_keys, live_pnl, twin=TWIN, t0=0.0, t1=None):
    """The paper twin's windows since a launch against the live ones: {"windows", "won", "lost", "pnl", "common", "live", "paper"}, or None
    when the twin has no journal or no closed window in that time."""
    journal = ops.bot_paths(twin)[0]
    if not journal:
        return None
    seen = {}
    for e in read_since(journal, t0, {"settle"}, t1):
        seen.setdefault(e["key"], float(e.get("pnl") or 0.0))
    if not seen:
        return None
    common = [k for k in live_keys if k in seen]
    return {"windows": len(seen), "won": sum(p > 0 for p in seen.values()), "lost": sum(p < 0 for p in seen.values()),
            "pnl": sum(seen.values()), "common": len(common),
            "live": sum(live_pnl.get(k, 0.0) for k in common), "paper": sum(seen[k] for k in common)}


def build(unit=UNIT, twin=TWIN, now=None):
    """The data of the report, or None when the unit has no journal yet:
    {"launches": [...], "total": stats, "days": [(day, n, pnl)], "twin": ..., "last": newest mm_report, ...}."""
    now = now or time.time()
    journal = ops.bot_paths(unit)[0]
    if not journal:
        return None
    ev = read_since(journal, 0.0)
    if not ev:
        return None
    spans = run_spans(journal)
    # a launch begins with the first run that started within 10 minutes before its marker or after it (the marker is touched right
    # after `systemctl start`, a few seconds before or after the process opens its journal); no such run yet -> the marker itself
    starts = [next((a for _n, a, _b in spans if a >= m - 600), m) for m, _tag in launch_marks(unit)]
    starts[0:1] = [min(starts[0], ev[0]["t"])] if starts else [ev[0]["t"]]       # the first launch owns everything before its marker
    first_order = {}
    for e in ev:
        if e["type"] == "order_placed":
            first_order[e["_run"]] = min(e["t"], first_order.get(e["_run"], e["t"]))
    launches = []
    for i, t0 in enumerate(starts):
        t1 = starts[i + 1] if i + 1 < len(starts) else float("inf")
        part = [e for e in ev if t0 <= e["t"] < t1]
        if not part:
            continue
        st = stats(part, hours_in(spans, t0, t1))
        st.update(n=len(launches) + 1, t0=t0, t1=t1, quote_hours=hours_in(spans, t0, t1, first_order))
        launches.append(st)
    total = stats(ev, sum(l["hours"] for l in launches))
    total["quote_hours"] = sum(l["quote_hours"] for l in launches)
    last = launches[-1]
    live_pnl = {e["key"]: float(e.get("pnl") or 0.0) for e in ev if e["type"] == "settle" and e["t"] >= last["t0"]}
    twin_cmp = twin_compare(last["keys"], live_pnl, twin, last["t0"]) if twin else None
    rep = max((e for e in ev if e["type"] == "mm_report"), key=lambda e: e["t"], default=None)
    rate = last["windows"] / last["quote_hours"] if last["quote_hours"] >= 1.5 and last["windows"] >= 5 else None
    return {"unit": unit, "now": now, "first_t": ev[0]["t"], "launches": launches, "total": total,
            "days": sorted((d, a[0], a[1]) for d, a in total["by_day"].items()), "today": day_of(now),
            "twin": twin_cmp, "twin_unit": twin, "last": rep,
            "gate": {"need": VERDICT_WINDOWS, "have": last["windows"], "rate_per_h": rate,
                     "eta_days": (VERDICT_WINDOWS - last["windows"]) / rate / 24 if rate and last["windows"] < VERDICT_WINDOWS else None}}
