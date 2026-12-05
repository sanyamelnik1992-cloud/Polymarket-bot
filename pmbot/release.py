"""Recorder of scheduled releases (reports/118 section 3, reports/119): what a public number does to Polymarket's books.

No orders and no keys. Gamma gives the markets of the configured events, the CLOB market socket their books (the top 5 levels of
a token on every change of them) and their trades, the publisher's page / API the moment the number is visible there. One JSONL
file per release (`rec.jsonl` while recording, `rec.jsonl.gz` once it is over) with records "k" = "meta" (the markets), "b" (a book top), "tr" (a trade on the socket),
"poll" (one request to a source), "hit" (the first answer that showed the number, with a text snippet), "sys" (socket events);
after the window `trades.jsonl.gz` (the Data API's public trades of the window, wallets only as a short hash: the repository and
its server-reports branch are public) and the summary (`summary.json`, `summary.txt`, made by `summarize` / `format_summary`).

The summary answers report 118's questions: when the number was visible at the source, when the books moved, how fast the
winner's price got to 0.90 / 0.97, who traded first, and what a taker would have paid at +0.3 ... +10 s after the number was
visible (the visible asks only: nobody else is in the race, so it is an upper bound).
"""
import datetime as dt
import gzip
import hashlib
import html
import json
import re
import tomllib
import zlib
from dataclasses import dataclass, field

UA = "pmbot-research/1.0"            # a generic client name, no personal details (BLS answers 403 to fake browser names)
TOP_N = 5
DELAYS_S = (0.3, 0.5, 1.0, 2.0, 3.0, 5.0, 10.0)


def parse_t(s):
    """ISO time ('2026-12-10T13:30:00Z') or epoch seconds -> epoch seconds."""
    if isinstance(s, (int, float)):
        return float(s)
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


@dataclass
class Source:
    name: str
    url: str
    kind: str                     # "title" | "appear" | "bls_api"
    pattern: str = ""             # title: regex whose group 1 is the period shown; appear: a sentence to keep from the page
    expect: str = ""              # title: the period that means "released"; bls_api: "<year> M<mm>" of the first series
    every_s: float = 0.5          # title / appear: one request every this many seconds
    start_s: float = -10.0        # relative to t0
    stop_s: float = 60.0
    after_s: float = 5.0          # keep asking this long after the first hit (does the answer flicker between caches?)
    series: list = field(default_factory=list)       # bls_api
    offsets: list = field(default_factory=list)      # bls_api: request times relative to t0 (25 requests a day without a key)
    max_bad: int = 3              # stop this source after so many 403 / 429 answers (never hammer a refusing site)


@dataclass
class Release:
    name: str
    t0: float                     # the scheduled release time, epoch seconds
    events: list                  # Gamma event slugs
    pre_s: float = 900.0          # books from this long before t0
    post_s: float = 1800.0        # to this long after
    budget_usd: float = 50.0      # paper taker budget per token in the summary
    max_price: float = 0.97       # ... at asks up to this price
    sources: list = field(default_factory=list)


def load_config(path):
    """(out_dir, [Release]) sorted by t0."""
    with open(path, "rb") as f:
        c = tomllib.load(f)
    out = []
    for r in c.get("release", []):
        srcs = [Source(**s) for s in r.get("source", [])]
        for s in srcs:
            if s.kind not in ("title", "appear", "bls_api"):
                raise ValueError(f"unknown source kind {s.kind}")
            if s.kind == "bls_api" and len(s.offsets) > 20:
                raise ValueError("bls_api: at most 20 requests (25 a day without a key)")
            if s.kind != "bls_api" and s.every_s < 0.5:
                raise ValueError("at most 2 requests a second to a publisher's page")
        kw = {k: r[k] for k in ("pre_s", "post_s", "budget_usd", "max_price") if k in r}
        out.append(Release(name=r["name"], t0=parse_t(r["t0"]), events=list(r["events"]), sources=srcs, **kw))
    return c.get("out_dir", "data/release"), sorted(out, key=lambda r: r.t0)


def wallet_tag(addr):
    """A short stable tag of a public wallet address (the same wallet groups together, the address is not published)."""
    return hashlib.sha1(str(addr or "").lower().encode()).hexdigest()[:10] if addr else ""


# ---------------------------------------------------------------- books
class Books:
    """Price -> size maps of the subscribed tokens, kept from the market socket's "book" and "price_change" events."""

    def __init__(self):
        self.bids, self.asks = {}, {}

    def apply(self, ev):
        """Apply one socket event; returns the tokens whose book changed."""
        t = ev.get("event_type")
        if t == "book":
            a = ev["asset_id"]
            self.bids[a] = {float(x["price"]): float(x["size"]) for x in ev.get("bids", []) if float(x["size"]) > 0}
            self.asks[a] = {float(x["price"]): float(x["size"]) for x in ev.get("asks", []) if float(x["size"]) > 0}
            return {a}
        if t == "price_change":
            out = set()
            for c in ev.get("price_changes", []):
                a = c["asset_id"]
                side = (self.bids if c["side"] == "BUY" else self.asks).setdefault(a, {})
                p, s = float(c["price"]), float(c["size"])
                if s <= 0:
                    side.pop(p, None)
                else:
                    side[p] = s
                out.add(a)
            return out
        return set()

    def top(self, a, n=TOP_N):
        """(bids best first, asks best first), each [[price, size], ...] of at most n levels."""
        b = sorted(self.bids.get(a, {}).items(), key=lambda x: -x[0])[:n]
        k = sorted(self.asks.get(a, {}).items())[:n]
        return [[p, round(s, 4)] for p, s in b], [[p, round(s, 4)] for p, s in k]


# ---------------------------------------------------------------- sources
def page_text(body):
    """Visible text of an HTML page, one line."""
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", body)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t).strip()


def check_answer(src, code, body):
    """(hit, value, snippet) for one answer of a source. value: what the answer showed (period, decision...)."""
    if code != 200 or not body:
        return False, None, None
    if src.kind == "bls_api":
        try:
            js = json.loads(body)
            ser = js["Results"]["series"]
        except (ValueError, KeyError, TypeError):
            return False, None, None
        vals = {}
        for s in ser:
            data = s.get("data") or []
            vals[s["seriesID"]] = [[d["year"], d["period"], d["value"]] for d in data[:14]]
        first = vals.get(src.series[0]) if src.series else None
        latest = f"{first[0][0]} {first[0][1]}" if first else None
        return latest == src.expect, latest, vals if latest == src.expect else None
    text = page_text(body)
    if src.kind == "title":
        m = re.search(src.pattern, text)
        val = m.group(1).strip().upper() if m else None
        if val is None or val != src.expect.upper():
            return False, val, None
        i = m.start()
        return True, val, text[i:i + 4000]
    # appear: the page exists (the publisher answers 404 before the release); keep the sentence of `pattern` and what follows
    # it (the FOMC statement's vote is in its last paragraph)
    val = snip = None
    if src.pattern:
        m = re.search(src.pattern, text)
        if m:
            val, snip = m.group(0)[:200], text[m.start():m.start() + 3000]
    return len(body) > 500, val or "", snip or text[:3000]


def cpi_numbers(text):
    """Headline numbers of a BLS CPI release page (the first sentences of its summary): {'mom', 'yoy', 'core_mom', 'core_yoy'}."""
    out = {}

    def num(verb, x):
        if x is None:
            return 0.0
        v = float(x)
        return -v if verb in ("decreased", "fell", "declined") else v
    m = re.search(r"CPI-U\)\s+(increased|rose|decreased|fell|declined|was unchanged)(?:\s+([\d.]+)\s+percent)?\s+on a seasonally adjusted basis", text)
    if m:
        out["mom"] = num(m.group(1), m.group(2))
    m = re.search(r"all items index\s+(increased|rose|decreased|fell|declined)\s+([\d.]+)\s+percent\s+(?:before seasonal adjustment|over the last 12 months|for the 12 months)", text)
    if m:
        out["yoy"] = num(m.group(1), m.group(2))
    m = re.search(r"index for all items less food and energy\s+(rose|increased|fell|decreased|declined|was unchanged)(?:\s+([\d.]+)\s+percent)?", text)
    if m:
        out["core_mom"] = num(m.group(1), m.group(2))
    m = re.search(r"all items less food and energy index\s+(rose|increased|fell|decreased|declined)\s+([\d.]+)\s+percent over the last 12 months", text)
    if m:
        out["core_yoy"] = num(m.group(1), m.group(2))
    return out


def bls_changes(vals):
    """From the BLS API values of a hit: CPI-U SA m/m, NSA y/y, core SA m/m, core NSA y/y (percent, one decimal as BLS rounds)
    and the average egg price; missing series are left out."""
    def idx(series):
        rows = vals.get(series) or []
        return {(int(y), p): float(v) for y, p, v in rows if p.startswith("M") and v not in ("-", "")}
    out = {}
    for key, ser, kind in (("mom", "CUSR0000SA0", "m"), ("yoy", "CUUR0000SA0", "y"), ("core_mom", "CUSR0000SA0L1E", "m"),
                           ("core_yoy", "CUUR0000SA0L1E", "y")):
        d = idx(ser)
        if not d:
            continue
        (y, p) = max(d)
        m = int(p[1:])
        prev = (y, f"M{m - 1:02d}") if (kind == "m" and m > 1) else ((y - 1, "M12") if kind == "m" else (y - 1, p))
        if prev in d:
            out[key] = round(100.0 * (d[(y, p)] / d[prev] - 1.0), 1)
    eggs = vals.get("APU0000708111") or []
    if eggs:
        out["eggs"] = float(eggs[0][2])
    return out


def poll_times(src, t0, now):
    """Request times of a source still ahead of `now` (epoch seconds)."""
    if src.kind == "bls_api":
        return [t0 + o for o in src.offsets if t0 + o >= now - 0.5]
    out, t = [], t0 + src.start_s
    while t <= t0 + src.stop_s + 1e-9:
        if t >= now - 0.5:
            out.append(t)
        t += src.every_s
    return out


# ---------------------------------------------------------------- summary
def read_records(path):
    """The records of a recording (plain .jsonl, or .jsonl.gz); a line cut by a kill is skipped, a cut gzip ends the reading there."""
    out = []
    opener = gzip.open if str(path).endswith(".gz") else open
    try:
        with opener(path, "rt") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass                                   # a line cut by a kill
    except (OSError, EOFError, zlib.error):
        pass
    return out


def _book_at(series, t):
    """The last book row of a token at or before t (ms), or None. series: [(t, bids, asks)] sorted by t."""
    lo, hi, best = 0, len(series) - 1, None
    while lo <= hi:
        mid = (lo + hi) // 2
        if series[mid][0] <= t:
            best, lo = series[mid], mid + 1
        else:
            hi = mid - 1
    return best


def _buy(asks, budget, max_price, fee_rate):
    """Walk visible asks up to max_price and a dollar budget: (shares, cost incl. the taker fee)."""
    shares = cost = 0.0
    for p, s in asks:
        if p > max_price or cost >= budget:
            break
        take = min(s, (budget - cost) / (p + fee_rate * p * (1 - p)))
        shares += take
        cost += take * (p + fee_rate * p * (1 - p))
    return shares, cost


def summarize(records, trades=(), budget=50.0, max_price=0.97):
    """Everything the release report shows, from the recorded records (and the Data API trades)."""
    meta = next((r for r in records if r.get("k") == "meta"), None)
    if not meta:
        return {"error": "no meta record"}
    t0 = float(meta["t0"]) * 1000.0
    budget = float(meta.get("budget_usd", budget))
    max_price = float(meta.get("max_price", max_price))
    books = {}
    for r in records:
        if r.get("k") == "b":
            books.setdefault(r["a"], []).append((r["t"], r["bids"], r["asks"]))
    for s in books.values():
        s.sort(key=lambda x: x[0])
    hits = {}
    for r in records:
        if r.get("k") == "poll" and r.get("hit") and r["src"] not in hits:
            hits[r["src"]] = r
    polls = {}
    for r in records:
        if r.get("k") == "poll":
            p = polls.setdefault(r["src"], {"n": 0, "codes": {}, "ms": []})
            p["n"] += 1
            p["codes"][str(r.get("code"))] = p["codes"].get(str(r.get("code")), 0) + 1
            if r.get("ms") is not None:
                p["ms"].append(r["ms"])
    t_vis = min((h["rx"] for h in hits.values()), default=None)
    numbers = {}
    for r in records:
        if r.get("k") == "hit" and r.get("numbers") and r["src"] not in numbers:
            numbers[r["src"]] = r["numbers"]
    out = {"release": meta.get("release"), "t0": meta["t0"], "budget": budget, "max_price": max_price,
           "t_vis_ms": None if t_vis is None else round(t_vis - t0),
           "sources": {k: {"first_hit_ms": round(h["rx"] - t0), "sent_ms": round(h["t"] - t0), "value": h.get("val"),
                           "requests": polls.get(k, {}).get("n", 0), "codes": polls.get(k, {}).get("codes", {}),
                           "median_ms": (sorted(polls[k]["ms"])[len(polls[k]["ms"]) // 2] if polls.get(k, {}).get("ms") else None)}
                       for k, h in hits.items()},
           "no_hit_sources": {k: {"requests": v["n"], "codes": v["codes"]} for k, v in polls.items() if k not in hits},
           "numbers": numbers, "events": []}
    ws_trades = [r for r in records if r.get("k") == "tr"]
    base = t_vis if t_vis is not None else t0
    for ev in meta["events"]:
        mk = ev["markets"]
        rows = []
        for m in mk:
            yes = books.get(m["yes"], [])
            end = yes[-1] if yes else None
            bid_end = end[1][0][0] if end and end[1] else 0.0
            pre = _book_at(yes, t0 - 1000)
            ask_pre = pre[2][0][0] if pre and pre[2] else None
            bid_pre = pre[1][0][0] if pre and pre[1] else None
            rows.append((m, bid_end, ask_pre, bid_pre))
        win = max(rows, key=lambda x: x[1]) if rows else None
        e = {"slug": ev["slug"], "markets": len(mk), "winner": None}
        if win and win[1] >= 0.9:
            m = win[0]
            e["winner"] = m["label"]
            yes = books.get(m["yes"], [])
            e["winner_pre"] = {"bid": win[3], "ask": win[2]}
            first_move = None
            for t, b, a in yes:
                if t < t0:
                    continue
                ask = a[0][0] if a else None
                if win[2] is not None and ask is not None and abs(ask - win[2]) >= 0.05:
                    first_move = t
                    break
            e["winner_ask_moved_5c_ms"] = None if first_move is None else round(first_move - t0)
            for lvl in (0.90, 0.97):
                tt = next((t for t, b, a in yes if t >= t0 and b and b[0][0] >= lvl), None)
                e[f"winner_bid_{int(lvl * 100)}_ms"] = None if tt is None else round(tt - t0)
            fee = float(m.get("fee_rate") or 0.0)
            paper = {}
            for d in DELAYS_S:
                t = base + d * 1000.0
                sh = cost = 0.0
                bk = _book_at(yes, t)
                if bk:
                    s, c = _buy(bk[2], budget, max_price, fee)
                    sh, cost = sh + s, cost + c
                for lm, _, _, _ in rows:
                    if lm is m:
                        continue
                    nb = _book_at(books.get(lm["no"], []), t)
                    if nb:
                        s, c = _buy(nb[2], budget, max_price, fee)
                        sh, cost = sh + s, cost + c
                paper[str(d)] = {"shares": round(sh, 2), "cost": round(cost, 2), "profit": round(sh - cost, 2)}
            e["paper_after_visible"] = paper
        toks = {m["yes"] for m in mk} | {m["no"] for m in mk}
        after = sorted((r for r in ws_trades if r["a"] in toks and r["t"] >= t0), key=lambda r: r["t"])
        e["first_trade_ms"] = round(after[0]["t"] - t0) if after else None
        e["trades_60s"] = sum(1 for r in after if r["t"] < t0 + 60000)
        e["usd_60s"] = round(sum(r["p"] * r["s"] for r in after if r["t"] < t0 + 60000), 2)
        moved = [t for m in mk for t, _, _ in books.get(m["yes"], []) if t >= t0]
        e["first_book_change_ms"] = round(min(moved) - t0) if moved else None
        out["events"].append(e)
    if trades:
        first = sorted((t for t in trades if t.get("ts", 0) * 1000 >= t0), key=lambda t: t["ts"])[:20]
        out["first_public_trades"] = [{"s_after": round(t["ts"] - t0 / 1000.0, 1), "side": t.get("side"), "price": t.get("price"),
                                       "size": t.get("size"), "w": t.get("w"), "label": t.get("label")} for t in first]
        w = {}
        for t in trades:
            if t0 <= t.get("ts", 0) * 1000 < t0 + 60000:
                w[t.get("w")] = w.get(t.get("w"), 0.0) + float(t.get("price", 0)) * float(t.get("size", 0))
        out["top_wallets_60s"] = sorted(([k, round(v, 2)] for k, v in w.items()), key=lambda x: -x[1])[:10]
    return out


def format_summary(s):
    """Plain text of a summary (Russian, for the owner and the brothers)."""
    if s.get("error"):
        return f"релиз: {s['error']}"
    t0 = dt.datetime.fromtimestamp(s["t0"], dt.timezone.utc)
    L = [f"Релиз {s['release']} · {t0:%d %b %H:%M:%S} UTC (бумага, без заявок)"]
    if s["t_vis_ms"] is None:
        L.append("цифра у источника: не поймана")
    else:
        L.append(f"цифра у источника видна через {s['t_vis_ms'] / 1000:+.2f} с от времени релиза")
    for k, v in s["sources"].items():
        L.append(f"  {k}: первый ответ с цифрой {v['first_hit_ms'] / 1000:+.2f} с (запрос ушёл {v['sent_ms'] / 1000:+.2f} с), "
                 f"значение {v['value']}, запросов {v['requests']}, коды {v['codes']}, медиана ответа {v['median_ms']} мс")
    for k, v in s.get("no_hit_sources", {}).items():
        L.append(f"  {k}: цифру не показал, запросов {v['requests']}, коды {v['codes']}")
    for k, v in (s.get("numbers") or {}).items():
        L.append(f"  числа по {k}: {v}")
    for e in s["events"]:
        L.append(f"\n{e['slug']} ({e['markets']} рынков): победитель {e['winner'] or 'не ясен к концу записи'}")
        L.append(f"  первое изменение книги после релиза {_sec(e['first_book_change_ms'])}, первая сделка {_sec(e['first_trade_ms'])}, "
                 f"сделок за 60 с {e['trades_60s']} на ${e['usd_60s']}")
        if e["winner"]:
            L.append(f"  победитель до релиза: bid {e['winner_pre']['bid']} / ask {e['winner_pre']['ask']}; ask сдвинулся на 5 ц "
                     f"{_sec(e['winner_ask_moved_5c_ms'])}; bid ≥ 0.90 {_sec(e['winner_bid_90_ms'])}, ≥ 0.97 {_sec(e['winner_bid_97_ms'])}")
            L.append(f"  бумажная покупка по видимым ask (Yes победителя + No проигравших, до ${s['budget']:.0f} на токен, "
                     f"цена ≤ {s['max_price']}) через N с после появления цифры (верхняя граница: гонки нет):")
            for d, v in e["paper_after_visible"].items():
                L.append(f"    +{d} с: {v['shares']} акций за ${v['cost']} → прибыль ${v['profit']}")
    if s.get("first_public_trades"):
        L.append("\nпервые публичные сделки после релиза (время блокчейна, на 2-3 с позже сделки):")
        for t in s["first_public_trades"][:10]:
            L.append(f"  +{t['s_after']} с {t['side']} {t['size']} @ {t['price']} ({t['label']}) кошелёк {t['w']}")
    if s.get("top_wallets_60s"):
        L.append(f"самые крупные кошельки за первые 60 с ($): {s['top_wallets_60s'][:5]}")
    return "\n".join(L)


def _sec(ms):
    return "нет" if ms is None else f"{ms / 1000:+.2f} с"
