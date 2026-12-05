"""Finance daily paper logger, "Финансы · дневные" (reports/118 section 3.2, reports/119): NO orders, no keys.

The rule under test (reports/118, `118_tools/bias/scripts/analysis_ud2.py`): in the daily finance markets (a stock, an index, a currency
pair or a commodity "Up or Down on <date>", and the "<stock> close(s) above K on <date>" ladders; US stocks end at 16:00 ET), the FIRST
moment in the last 10 minutes before the end (until 1 minute before it) when either side trades in [0.85, 0.95), buy that side and hold it
to resolution. On 1-minute LAST / MID prices of 2 921 markets (Dec 2025 - Dec 2026): 526 entries, 96.0 % won where the price implied
90.7 %, +4.3 % a dollar after 1 c and the 5 % fee (t 4.6 by day). Mid prices are not what a buyer pays, so this logger reads the real
book (POST /books) every `every_s` from `watch_s` before each end and makes a virtual FAK at the asks it sees: `budget_usd` of the
asks under `hi`, the fee rate x p x (1 - p) a share on top. The backtest's own price (the first mid in the band + 1 c) is logged next to it
on the same markets, so the two can be compared.

Close rules of reports/118 (judged by `verdict`): more than 9 lost of the first 100 entries (break-even ~7.9 %), or the return a dollar at
the real asks under +1 %, or a median of the dollars available under `hi` at the entry under $8. If it passes: live at $10 an entry, only
on the owner's word.

Pyth and the z-rule (reports/121): most of these markets resolve by a Pyth price (their resolutionSource names the feed, e.g.
Equity.US.AAPL/USD; "Up or Down" = today's close against the previous trading day's close, "closes above K" = the close against K;
the indices resolve by the official close and have no feed here). With a Pyth API key in the environment (Hermes asks for one since 26
Aug 2026; the unit reads it from the optional /etc/pmbot/pyth.env, never from the wallet's env file) the logger samples each feed every
poll from `pyth_watch_s` before the end and computes z = ln(S / ref) / (sigma * sqrt(tau)) like the crypto rules (sigma per second from
its own samples, tau = seconds to the close); a third virtual entry ("z") buys the side z favours the first time |z| >= z_min in the
entry zone, at the real asks <= z_cap. Without a key the Pyth part is off and nothing else changes.
"""
import json
import math
import os
import re
import time
import tomllib
import urllib.parse
from dataclasses import dataclass, fields

UA = "pmbot-research/1.0"
# the daily markets: "<x>-up-or-down-on-<date>" and the "<x>-close(s)-above-on-<date>" ladders; not the "...-opens-up-or-down-..." ones
# (decided at the open, hours before the end) and not the crypto daily Up/Down ("...-updown-1d-...", another rule, reports/113)
SLUG_RE = re.compile(r"-(up-or-down|close-above|closes-above)-on-")
SKIP_RE = re.compile(r"opens-up-or-down|updown")


@dataclass
class Cfg:
    out_dir: str = "data/findaily"
    tags: tuple = ("daily-close", "finance")   # Gamma tags read for the day's markets (the union)
    watch_s: int = 1200          # books are read from 20 min before a market's end ...
    after_s: int = 120           # ... to 2 min after it
    every_s: float = 10.0        # one POST /books for every watched token, every 10 s
    zone_lo_s: int = 600         # entries from end - 10 min ...
    zone_hi_s: int = 60          # ... to end - 1 min
    lo: float = 0.85             # the band [lo, hi) of the side's price
    hi: float = 0.95
    budget_usd: float = 10.0     # the virtual FAK: this many dollars of the asks under hi (reports/118: live at $10 an entry)
    min_usd: float = 1.0         # the exchange refuses a marketable buy under $1 (reports/69): a thinner book is no entry yet
    slip_mid: float = 0.01       # the backtest's cost: the mid + 1 c
    fee_rate: float = 0.05       # when Gamma shows no fee schedule (the finance markets: 0.05, taker only)
    discover_every_s: int = 600  # Gamma, for markets ending in the next horizon_h
    horizon_h: float = 30.0
    settle_every_s: int = 300    # Gamma, for the result of every market we entered
    settle_give_up_h: float = 72.0
    keep_days: float = 4.0       # watched markets are forgotten this long after their end (entries are kept for good)
    gate_n: int = 100            # the close rules are judged after this many entries
    gate_max_lost: int = 9
    gate_min_roi: float = 0.01
    gate_min_depth_usd: float = 8.0
    pyth: bool = True            # reports/121: Pyth prices and the z-rule, only when the key below is in the environment
    pyth_key_env: str = "PYTH_API_KEY"
    pyth_url: str = "https://hermes.pyth.network"
    pyth_watch_s: int = 3600     # feeds are sampled every poll from this long before a market's end (sigma from the samples)
    sigma_min_n: int = 30        # z needs at least this many sample returns of the feed
    z_min: float = 2.5           # the z-rule: |z| >= z_min in the entry zone ...
    z_cap: float = 0.97          # ... buys the favoured side's asks up to this price ($budget_usd, the same virtual FAK)


def load_cfg(path):
    raw = tomllib.load(open(path, "rb"))
    names = {f.name for f in fields(Cfg)}
    bad = set(raw) - names
    if bad:
        raise ValueError(f"unknown keys in {path}: {sorted(bad)}")
    cfg = Cfg(**{k: (tuple(v) if isinstance(v, list) else v) for k, v in raw.items()})
    if not 0 < cfg.lo < cfg.hi < 1:
        raise ValueError("need 0 < lo < hi < 1")
    if not 0 < cfg.zone_hi_s < cfg.zone_lo_s <= cfg.watch_s:
        raise ValueError("need 0 < zone_hi_s < zone_lo_s <= watch_s")
    if cfg.every_s < 2:
        raise ValueError("every_s >= 2 (a public endpoint: be polite)")
    if not (cfg.zone_lo_s <= cfg.pyth_watch_s <= 6 * 3600 and 1 <= cfg.z_min <= 10 and 0.5 < cfg.z_cap < 1 and cfg.sigma_min_n >= 5):
        raise ValueError("need zone_lo_s <= pyth_watch_s <= 21600, 1 <= z_min <= 10, 0.5 < z_cap < 1, sigma_min_n >= 5")
    return cfg


def parse_t(s):
    """ISO time of Gamma ("2026-12-07T21:00:00Z", "2026-12-04 21:21:32.09+00") -> unix seconds, None if empty or bad."""
    if not s:
        return None
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T")).timestamp()
    except ValueError:
        return None


def _list(x):
    if isinstance(x, str):
        try:
            return json.loads(x)
        except ValueError:
            return None
    return x


def group_of(tags, slug=""):
    """stock / idx / fx / cmd: the kind of market, for the report's split."""
    tags = set(tags or ())
    if "forex" in tags:
        return "fx"
    if "commodities" in tags:
        return "cmd"
    if "indicies" in tags or "indices" in tags:
        return "idx"
    return "stock"


def wanted(event):
    slug = event.get("slug") or ""
    return bool(SLUG_RE.search(slug)) and not SKIP_RE.search(slug)


def pyth_symbol(url):
    """The Pyth feed a market resolves by, from its resolutionSource: 'https://pythdata.app/explore/Equity.US.AAPL%2FUSD' ->
    'Equity.US.AAPL/USD', 'https://app.pyth.com/explore/FX.USDXY' -> 'FX.USDXY'. None for any other source (the indices: WSJ)."""
    if not url:
        return None
    u = urllib.parse.urlparse(str(url))
    if "pyth" not in (u.netloc or "").lower() or "/explore/" not in u.path:
        return None
    sym = urllib.parse.unquote(u.path.split("/explore/", 1)[1]).strip("/")
    return sym or None


def strike_of(label):
    """'$760' / '1,234.5' -> 760.0 / 1234.5 (the K of a "closes above" market); None when there is no number."""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", str(label or ""))
    return float(m.group(0).replace(",", "")) if m else None


def markets_of(event, fee_default=0.05):
    """The two-outcome markets of a wanted event, as plain dicts (the state file keeps them)."""
    if not wanted(event):
        return []
    tags = [t.get("slug") for t in event.get("tags") or () if isinstance(t, dict)]
    grp = group_of(tags, event.get("slug"))
    out = []
    for m in event.get("markets") or ():
        toks, outs = _list(m.get("clobTokenIds")), _list(m.get("outcomes"))
        if not toks or not outs or len(toks) != 2 or len(outs) != 2 or not m.get("conditionId"):
            continue
        end = parse_t(m.get("endDate")) or parse_t(event.get("endDate"))
        if end is None:
            continue
        fs = m.get("feeSchedule") or {}
        rate = fs.get("rate")
        label = m.get("groupItemTitle") or ""
        above = "above" in (event.get("slug") or "")
        out.append({"cid": m["conditionId"], "slug": event.get("slug"), "q": m.get("question"),
                    "label": label, "group": grp, "end": end,
                    "toks": [str(toks[0]), str(toks[1])], "outs": [str(outs[0]), str(outs[1])],
                    "tick": float(m.get("orderPriceMinTickSize") or 0.01),
                    "fee": float(rate) if rate is not None else fee_default,
                    "sym": pyth_symbol(m.get("resolutionSource") or event.get("resolutionSource")),
                    "k": strike_of(label) if above else None})
    return out


def top(levels, n, desc):
    """CLOB book levels [{"price", "size"}] -> [[p, s], ...] best first (bids high to low, asks low to high)."""
    out = []
    for lv in levels or ():
        try:
            p, s = float(lv["price"]), float(lv["size"])
        except (KeyError, TypeError, ValueError):
            continue
        if s > 0:
            out.append([p, s])
    out.sort(key=lambda x: -x[0] if desc else x[0])
    return out[:n]


def fak(asks, hi, budget, fee_rate, eps=1e-9):
    """A virtual FAK BUY into `asks` ([[p, s]] low to high): every ask under `hi`, until `budget` dollars of notional.
    Returns (shares, avg price, notional, fee, depth): depth = the dollars of all asks under hi (the capacity check of reports/118)."""
    shares = notional = fee = depth = 0.0
    left = budget
    for p, s in asks:
        if p >= hi - eps:
            break
        depth += p * s
        if left <= eps:
            continue
        q = min(s, left / p)
        shares += q
        notional += q * p
        fee += fee_rate * p * (1 - p) * q
        left -= q * p
    avg = notional / shares if shares > 0 else None
    return shares, avg, notional, fee, depth


def best(book, k):
    lv = book.get(k) or []
    return lv[0][0] if lv else None


def decide_ask(m, books, now, cfg):
    """The virtual entry at the real asks, or None. `books`: token -> {"b": [[p, s]], "k": [[p, s]]}. The side whose best ask is
    in [lo, hi) (the higher one if both are: the favourite); a book with less than min_usd under hi is not an entry yet."""
    rel = m["end"] - now
    if not cfg.zone_hi_s <= rel <= cfg.zone_lo_s:
        return None
    cand = []
    for i, tok in enumerate(m["toks"]):
        a = best(books.get(tok) or {}, "k")
        if a is not None and cfg.lo <= a < cfg.hi:
            cand.append((a, i))
    if not cand:
        return None
    a, i = max(cand)
    bk = books[m["toks"][i]]
    shares, avg, notional, fee, depth = fak(bk.get("k") or [], cfg.hi, cfg.budget_usd, m.get("fee", cfg.fee_rate))
    if notional < cfg.min_usd - 1e-9:
        return {"thin": True, "side": i, "ask": a, "depth": round(depth, 2)}
    b = best(bk, "b")
    return {"t": now, "rel": round(rel, 1), "side": i, "ask": a, "bid": b, "shares": round(shares, 4), "avg": round(avg, 5),
            "notional": round(notional, 4), "fee": round(fee, 5), "cost": round(notional + fee, 4), "depth": round(depth, 2)}


def decide_mid(m, books, now, cfg):
    """The backtest's own entry (reports/118): the first poll in the zone where a side's MID is in [lo, hi), at the mid + slip_mid plus
    the fee, no size limit. Logged next to the real-ask entry on the same markets."""
    rel = m["end"] - now
    if not cfg.zone_hi_s <= rel <= cfg.zone_lo_s:
        return None
    cand = []
    for i, tok in enumerate(m["toks"]):
        bk = books.get(tok) or {}
        b, a = best(bk, "b"), best(bk, "k")
        if b is None or a is None:
            continue
        mid = (a + b) / 2
        if cfg.lo <= mid < cfg.hi:
            cand.append((mid, i))
    if not cand:
        return None
    mid, i = max(cand)
    px = mid + cfg.slip_mid
    fee = m.get("fee", cfg.fee_rate) * mid * (1 - mid)
    return {"t": now, "rel": round(rel, 1), "side": i, "mid": round(mid, 4), "cost1": round(px + fee, 5)}


def pyth_value(parsed):
    """One parsed Hermes price update -> (price, conf, publish_time) or None."""
    try:
        p = parsed["price"]
        sc = 10.0 ** int(p["expo"])
        return float(p["price"]) * sc, float(p.get("conf") or 0) * sc, int(p["publish_time"])
    except (KeyError, TypeError, ValueError):
        return None


def sigma_per_s(samples, min_n=30):
    """Per-second sigma of a feed from its (t, price) samples: sqrt(sum of squared log returns / sum of the time steps). A repeated
    publish time adds nothing; None with fewer than min_n returns."""
    ss = dt = 0.0
    n = 0
    for (t0, p0), (t1, p1) in zip(samples, samples[1:]):
        if t1 <= t0 or p0 <= 0 or p1 <= 0:
            continue
        r = math.log(p1 / p0)
        ss += r * r
        dt += t1 - t0
        n += 1
    if n < min_n or dt <= 0 or ss <= 0:
        return None
    return math.sqrt(ss / dt)


def z_of(S, ref, sigma, tau):
    """z = ln(S / ref) / (sigma * sqrt(tau)): > 0 = above the reference (Up / Yes). None when a number is missing."""
    if not S or not ref or not sigma or tau is None or tau <= 0 or S <= 0 or ref <= 0:
        return None
    return math.log(S / ref) / (sigma * math.sqrt(tau))


def side_up(m):
    """Index of the outcome that wins above the reference ("Up" / "Yes"), None for an unknown pair."""
    outs = [str(o).lower() for o in m.get("outs") or ()]
    for i, o in enumerate(outs):
        if o in ("up", "yes"):
            return i
    return None


def decide_z(m, books, now, cfg, z):
    """The z-rule's virtual entry, or None: in the entry zone, |z| >= z_min, the side z favours, $budget_usd of its asks <= z_cap
    (a thinner book is not an entry yet: {"thin": True})."""
    rel = m["end"] - now
    if z is None or not cfg.zone_hi_s <= rel <= cfg.zone_lo_s or abs(z) < cfg.z_min:
        return None
    up = side_up(m)
    if up is None:
        return None
    i = up if z > 0 else 1 - up
    bk = books.get(m["toks"][i]) or {}
    a = best(bk, "k")
    if a is None or a > cfg.z_cap + 1e-9:
        return None
    shares, avg, notional, fee, depth = fak(bk.get("k") or [], cfg.z_cap + 1e-6, cfg.budget_usd, m.get("fee", cfg.fee_rate))
    if notional < cfg.min_usd - 1e-9:
        return {"thin": True, "side": i, "ask": a, "depth": round(depth, 2)}
    return {"t": now, "rel": round(rel, 1), "side": i, "ask": a, "z": round(z, 3), "shares": round(shares, 4), "avg": round(avg, 5),
            "notional": round(notional, 4), "fee": round(fee, 5), "cost": round(notional + fee, 4), "depth": round(depth, 2)}


def payout(prices, side):
    """What one share of `side` pays from Gamma's resolved outcomePrices ([1, 0], [0, 1] or a 50-50 tie), None while unresolved."""
    try:
        p = [float(x) for x in prices]
    except (TypeError, ValueError):
        return None
    if len(p) != 2:
        return None
    if sorted(p) == [0.0, 1.0] or p == [0.5, 0.5]:
        return p[side]
    return None


def settle(entry, prices):
    """Fill entry["res"] once the market resolved; returns True when it did."""
    done = False
    if entry.get("ask") and entry["ask"].get("shares") and entry.get("res_ask") is None:
        pay = payout(prices, entry["ask"]["side"])
        if pay is not None:
            a = entry["ask"]
            entry["res_ask"] = {"pay": pay, "pnl": round(a["shares"] * pay - a["cost"], 4)}
            done = True
    if entry.get("mid") and entry.get("res_mid") is None:
        pay = payout(prices, entry["mid"]["side"])
        if pay is not None:
            entry["res_mid"] = {"pay": pay, "roi": round(pay / entry["mid"]["cost1"] - 1, 5)}
            done = True
    if entry.get("zr") and entry["zr"].get("shares") and entry.get("res_z") is None:
        pay = payout(prices, entry["zr"]["side"])
        if pay is not None:
            entry["res_z"] = {"pay": pay, "pnl": round(entry["zr"]["shares"] * pay - entry["zr"]["cost"], 4)}
            done = True
    return done


def _t_stat(xs):
    n = len(xs)
    if n < 2:
        return None
    mu = sum(xs) / n
    var = sum((x - mu) ** 2 for x in xs) / (n - 1)
    return mu / math.sqrt(var / n) if var > 0 else None


def summarize(entries, cfg, now=None):
    """Totals of the settled entries: the real-ask rule, the backtest's mid rule on the same markets, by kind of market and by day,
    and the verdict of the close rules (reports/118)."""
    now = now or time.time()
    ask = [e for e in entries if e.get("res_ask") is not None]
    ask.sort(key=lambda e: e["ask"]["t"])
    mid = [e for e in entries if e.get("res_mid") is not None]
    open_ = [e for e in entries if (e.get("ask") and e.get("res_ask") is None) or (e.get("mid") and e.get("res_mid") is None)
             or (e.get("zr") and e.get("res_z") is None)]
    s = {"t": now, "n": len(ask), "open": len(open_)}
    if ask:
        cost = sum(e["ask"]["cost"] for e in ask)
        pnl = sum(e["res_ask"]["pnl"] for e in ask)
        lost = sum(1 for e in ask if e["res_ask"]["pay"] < 0.5)
        days = {}
        for e in ask:
            d = time.strftime("%Y-%m-%d", time.gmtime(e["end"]))
            days.setdefault(d, 0.0)
            days[d] += e["res_ask"]["pnl"] / max(1e-9, e["ask"]["cost"])
        s.update(cost=round(cost, 2), pnl=round(pnl, 2), roi=round(pnl / cost, 4) if cost else None, lost=lost,
                 price=round(sum(e["ask"]["avg"] for e in ask) / len(ask), 4),
                 implied_lost=round(sum(1 - e["ask"]["avg"] for e in ask), 1),
                 depth_med=sorted(e["ask"]["depth"] for e in ask)[len(ask) // 2],
                 notional_med=sorted(e["ask"]["notional"] for e in ask)[len(ask) // 2],
                 t_day=_t_stat(list(days.values())), days=len(days))
        by = {}
        for e in ask:
            g = by.setdefault(e.get("group", "?"), {"n": 0, "lost": 0, "cost": 0.0, "pnl": 0.0})
            g["n"] += 1
            g["lost"] += e["res_ask"]["pay"] < 0.5
            g["cost"] += e["ask"]["cost"]
            g["pnl"] += e["res_ask"]["pnl"]
        s["by_group"] = {k: {**v, "cost": round(v["cost"], 2), "pnl": round(v["pnl"], 2)} for k, v in sorted(by.items())}
    if mid:
        rois = [e["res_mid"]["roi"] for e in mid]
        s["mid"] = {"n": len(mid), "lost": sum(1 for e in mid if e["res_mid"]["pay"] < 0.5), "roi": round(sum(rois) / len(rois), 4)}
        both = [e for e in ask if e.get("res_mid") is not None]
        if both:
            s["mid"]["common"] = len(both)
            s["mid"]["roi_common_mid"] = round(sum(e["res_mid"]["roi"] for e in both) / len(both), 4)
            s["mid"]["roi_common_ask"] = round(sum(e["res_ask"]["pnl"] / e["ask"]["cost"] for e in both) / len(both), 4)
    zr = [e for e in entries if e.get("res_z") is not None]
    if zr:
        cost = sum(e["zr"]["cost"] for e in zr)
        pnl = sum(e["res_z"]["pnl"] for e in zr)
        s["z"] = {"n": len(zr), "lost": sum(1 for e in zr if e["res_z"]["pay"] < 0.5), "cost": round(cost, 2), "pnl": round(pnl, 2),
                  "roi": round(pnl / cost, 4) if cost else None,
                  "price": round(sum(e["zr"]["avg"] for e in zr) / len(zr), 4)}
    s["verdict"] = verdict(ask, cfg)
    return s


def verdict(ask, cfg):
    """reports/118 close rules, judged after gate_n entries (the earlier counts are shown as progress)."""
    n = len(ask)
    first = ask[:cfg.gate_n]
    lost = sum(1 for e in first if e["res_ask"]["pay"] < 0.5)
    if lost > cfg.gate_max_lost:
        return f"закрыть: проиграно {lost} из первых {len(first)} (порог {cfg.gate_max_lost})"
    if n < cfg.gate_n:
        return f"идёт: {n} из {cfg.gate_n} входов, проиграно {lost}"
    cost = sum(e["ask"]["cost"] for e in ask)
    roi = sum(e["res_ask"]["pnl"] for e in ask) / cost if cost else 0.0
    depth = sorted(e["ask"]["depth"] for e in ask)[n // 2]
    if roi < cfg.gate_min_roi:
        return f"закрыть: доход {roi * 100:+.1f} % на доллар по ask (нужно >= {cfg.gate_min_roi * 100:.0f} %)"
    if depth < cfg.gate_min_depth_usd:
        return f"закрыть: медиана доступного ${depth:.1f} < ${cfg.gate_min_depth_usd:.0f}"
    return (f"проходит: {n} входов, проиграно {lost} из первых {len(first)}, {roi * 100:+.1f} % на доллар; "
            "дальше живыми по $10 на вход, только по слову владельца")


GROUP_RU = {"stock": "акции", "idx": "индексы", "fx": "валюты", "cmd": "сырьё"}


def format_summary(s):
    lines = ["Финансы · дневные: бумажный логгер (отчёты 118, 119). Без заявок.",
             "Правило: первый момент за 10 мин до конца (до последней минуты), когда сторона стоит 0.85–0.95; покупка по реальным ask, $10, комиссия 0.05·p·(1−p)."]
    if not s.get("n"):
        lines.append(f"Закрытых входов пока нет (открыто {s.get('open', 0)}).")
    else:
        roi = s.get("roi")
        lines.append(f"Входов {s['n']} (открыто {s['open']}), проиграно {s['lost']} при {s['implied_lost']} по цене; "
                     f"средняя цена {s['price']:.3f}; итог {s['pnl']:+.2f}$ на {s['cost']:.2f}$ = {roi * 100:+.1f} % на доллар"
                     + (f", t по дням {s['t_day']:.1f}" if s.get("t_day") is not None else "") + f" ({s['days']} дн.)")
        lines.append(f"Доступно под 0.95 в момент входа: медиана ${s['depth_med']:.1f}; куплено на медиану ${s['notional_med']:.2f}.")
        for g, v in (s.get("by_group") or {}).items():
            lines.append(f"  {GROUP_RU.get(g, g)}: {v['n']} входов, проиграно {v['lost']}, {v['pnl']:+.2f}$ на {v['cost']:.2f}$")
    m = s.get("mid")
    if m:
        lines.append(f"Как в бэктесте (середина + 1 ц): {m['n']} входов, проиграно {m['lost']}, {m['roi'] * 100:+.1f} % на доллар"
                     + (f"; на общих {m['common']}: середина {m['roi_common_mid'] * 100:+.1f} %, реальные ask {m['roi_common_ask'] * 100:+.1f} %"
                        if m.get("common") else ""))
    z = s.get("z")
    if z:
        lines.append(f"Правило по z (Pyth, отчёт 121): {z['n']} входов, проиграно {z['lost']}, средняя цена {z['price']:.3f}, "
                     f"итог {z['pnl']:+.2f}$ на {z['cost']:.2f}$" + (f" = {z['roi'] * 100:+.1f} % на доллар" if z.get("roi") is not None else ""))
    if s.get("pyth"):
        lines.append(s["pyth"])
    lines.append(f"Вердикт: {s.get('verdict', '')}")
    return "\n".join(lines)


def status_note(s, next_end=None, now=None):
    """The one-line note of /status."""
    now = now or time.time()
    parts = []
    if s.get("n"):
        parts.append(f"входов {s['n']}, проиграно {s['lost']}, {s['roi'] * 100:+.1f} % на $")
    else:
        parts.append("входов пока нет")
    if s.get("open"):
        parts.append(f"открыто {s['open']}")
    if next_end:
        parts.append("следующее закрытие " + time.strftime("%d.%m %H:%M UTC", time.gmtime(next_end)))
    return " · ".join(parts)


def atomic_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)
