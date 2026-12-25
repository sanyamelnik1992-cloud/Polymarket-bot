"""Quiet markets in which a side is suddenly sold far below its price of an hour ago (reports/171). PAPER only, no orders, no keys.

The rule, frozen on 24 Dec 2026 23:00 UTC (found on May - Sep 2026, checked on Oct - Dec 2026 and on Nov 2024 - Apr 2026):
- every market but games, esports, crypto, prices of finance, temperature and "up or down"; event volume up to $2M; at least 24 h before the scheduled end;
- value of a side = the middle of the last trade at an ask and the last trade at a bid that are at least one hour old (one of them when the other is missing);
- signal: somebody buys at least 5 shares of the side at 0.05-0.95 and at least 20 cents under that value, while the market is quiet: fewer than 10 trades in the last
  hour, this one included. After a signal the side is left alone for 24 h, after a purchase until the shares are gone;
- purchase: 1 to 60 minutes after that trade, from the asks that still stand at least 20 cents under the same value (>= 5 shares), at most two open purchases an event;
- sale: our own ask rests 3 cents under the old value (at most 0.97). After 24 h the rest goes to the bids, as soon as the spread is 10 cents or less, after 72 h at any
  spread. A market that is decided before pays out.
Two groups are recorded beside the exam: "loud" = the same purchase with 10 trades or more in the last hour (usually news); "small" = the same rule for quiet dips of 10 to 20 cents
(on the tapes +3.2..+4.7 cents a share in 2026, three times as many signals), with places of its own, so that it never blocks a purchase of the exam.
"held" is a second result of the same purchase: never sold to a bid, only at our own ask or by the payout. "taker" is a third one, written on 25 Dec, for a version with money that never lets an
order rest: sold as soon as somebody bids at most 5 cents less than the old value, else like the first one after 24 and 72 h (on the tapes of 2026 about 80 % of the first result).

Being first (25 Dec 2026, before the first purchase on the server): on the tapes the FIRST buyer of such an offer earns as much as the later ones (+10.7 cents, 4 172 offers October -
December), and only every third offer leaves something for a second one. So the bot also looks at the best prices of all markets every few seconds. Group "first", with an exam of its own:
an ask at least 20 cents under the same value, nobody's purchase needed, in a quiet market, when
- the last ask trade and the last bid trade are both known and at most 20 cents apart (else the value means little), and
- in that half hour somebody had bid at least what the side costs now: in new markets the two old trades are often two jokes of $10 ("8 or more rate hikes": bought at 0.75, offered at
  0.15 the next night, bid 0.06 all the time), and
- the ask has just fallen: in the half hour before the fall (we look every few seconds; it may take two minutes) the best ask of the side was always at least 10 cents higher. An ask
  that has stood there for days is no dip, nor is one that goes away for a moment and comes back, as the quotes of the market makers do;
and it is ours only if it still stands in the book a second later. "first10" = dips of 10 to 20 cents (the ask fell by 5 or more, the two old trades at most 20 cents apart), "firstx" = 20
cents and more under a value that is less certain (one of the two trades missing, the two far apart, or no such bid): both beside the exam."""
import bisect
import re
import time
import tomllib
from dataclasses import dataclass, fields

from pmbot.dates import DAY, MONTHS, js, take, ts

HOUR = 3600.0
EXCLUDE_TAGS = [1, 64, 21, 84, 102127]                         # sports, esports, crypto, weather, up or down
PRICE_TAGS = {"finance-updown", "pyth-finance", "gpu-prices", "ornn", "multi-strikes", "hit-price"}

# What a market is about, by the slug of its event, the first that fits. "price" and "esports" are not traded, the rest only sorts the results.
_COIN = r"\b(?:btc|eth|sol|xrp|bnb|doge|hype|zec|bitcoin|ethereum|solana|dogecoin|hyperliquid|zcash)\b"
_PRICE = r"(?:price|close|closes|above|below|reach|hit|dip|week|fall|rise|yield|ath|all-time-high|largest)"
FAMS = [
    ("price", rf"up-or-down|{_COIN}.*\b{_PRICE}\b|\b(?:gold|silver|crude|oil|wti|brent|natgas|natural-gas|treasury|gas|nvda|tsla|aapl|googl|msft|amzn|pltr|meta|spx|sp-500|s-p-500|nasdaq|ndx|dow|vix|eurusd|usdjpy|usdkrw|stock|stocks)\b.*\b{_PRICE}\b"
              r"|\b(?:nikkei|kospi|yield|mortgage-rate|usd[a-z]{3}|[a-z]{3}usd)\b|\bclose-above\b|\bcloses-above\b|\bclose-at\b|-finish-week|weekly-close|market-cap\b|largest-company|\bipo-price|rental-price|\bgpu\b|\bh100\b|\bh200\b|\bb200\b|\bb300\b|\brtx\b|^[a-z0-9]{1,8}-(?:etf-)?(?:above|week)-(?:on-|in-)?" + rf"(?:{MONTHS})" + r"\b"),
    ("weather", r"temperature|precipitation|\brain|\bsnow|hurricane|tornado|\bstorm|earthquake|megaquake|volcano|hottest|sea-ice"),
    ("tweets", r"-of-tweets|tweets-|number-of-tweets|posts-from|truth-social-posts|post-on-x|how-many-.*posts"),
    ("mentions", r"what-will-.*-say|say-during|will-.*-say\b|\bmention|-say-"),
    ("esports", r"counter-strike|league-of-legends|\bdota|esports|valorant"),
    ("earnings", r"earnings|\beps\b|quarterly-revenue|\bkpi"),
    ("economy", r"\bfed-|fomc|\bcpi\b|inflation|unemployment|\bjobs\b|payroll|\bgdp\b|jolts|rate-cut|interest-rate|tariff|recession|\bpce\b|\becb\b|\bboe\b|\bboj\b|bank-of"),
    ("culture", r"box-office|opening-weekend|billboard|spotify|netflix|rotten|album|\bsong|movie|grammy|oscar|emmy|golden-globe|top-artist|youtube|mrbeast|game-awards|time-person|poty|google-search|searched"),
    ("ai", r"\bgpt|openai|anthropic|claude|gemini|\bgrok|\bllm|ai-model|text-arena|humanity|frontier|mythos|kimi|qwen|deepseek|\bai\b"),
    ("geopolitics", r"strike|\biran|israel|ukrain|russia|\bgaza|hamas|houthi|hezbollah|ceasefire|military|invade|nuclear|hormuz|lebanon|syria|venezuela|\bcuba|taiwan|\bnato\b|\bwar\b|missile|\bdrone|airspace|ship-traffic|transit|strait|\bcanal"),
    ("politics", r"election|president|nominee|senate|governor|\bhouse\b|parliament|minister|mayor|primary|\bpoll|approval|trump|\bvote|\bseats|\bparty\b|cabinet|out-as|resign|impeach|congress|\bbill|supreme-court|shutdown|pardon")]
FAMS = [(n, re.compile(r)) for n, r in FAMS]


def fam(slug):
    return next((n for n, r in FAMS if r.search(slug.lower())), "other")


@dataclass
class Cfg:
    out_dir: str = "data/dips"
    drop: float = 0.20               # under the value of an hour ago
    small: float = 0.10              # dips from here up to `drop` go to the group "small" (0 = off)
    lo: float = 0.05
    hi: float = 0.95                 # hi not included
    quiet: int = 10                  # fewer trades than this in the last hour
    end_h: float = 24.0
    wait_s: float = 60.0
    expire_s: float = 3600.0
    min_shares: float = 5.0
    shares: int = 50                 # paper; the summary also works out a small wallet
    per_event: int = 2
    back: float = 0.03               # our resting ask: this far under the old value
    top: float = 0.97
    exit_h: float = 24.0
    spread: float = 0.10
    last_h: float = 72.0
    take: float = 0.05               # the result "taker": sold to any bid from this far under the old value on
    event_volume: float = 2e6        # at most
    look_s: float = 10.0             # the best prices of all markets, this often ("first"); 0 = off
    ends_s: float = 60.0             # the same for markets within `ends` of 0 or 1
    ends: float = 0.05
    apart: float = 0.20              # "first": the last ask trade and the last bid trade are at most this far from each other
    fell: float = 0.5                # "first": the best ask is lower than all of the last half hour by at least this part of the dip we ask for (10 of 20 cents)
    again_s: float = 1.0             # "first": only what stands in the book this much later too is ours
    tape_s: float = 45.0
    list_s: float = 10800.0
    slow_s: float = 300.0


def load_cfg(path):
    with open(path, "rb") as f:
        d = tomllib.load(f)
    c = Cfg()
    known = {x.name for x in fields(Cfg)}
    for k, v in d.items():
        if k not in known:
            raise ValueError(f"unknown key {k}: this bot is paper only")
        setattr(c, k, type(getattr(c, k))(v))
    if not (0.05 <= c.drop < 1 and 0 < c.lo < c.hi < 1 and c.quiet >= 1 and c.wait_s >= 60 and c.expire_s > c.wait_s and c.min_shares >= 5 and c.shares >= 5 and 0 <= c.back < c.drop
            and (c.small == 0 or c.back < c.small < c.drop) and c.per_event >= 1 and c.exit_h <= c.last_h and 0 <= c.take < (c.small or c.drop) and c.tape_s >= 20
            and (c.look_s == 0 or 5 <= c.look_s <= c.ends_s) and 0 <= c.ends < 0.2 and 0 < c.apart <= 0.5 and 0 < c.fell <= 1 and 0.5 <= c.again_s <= 10):
        raise ValueError("bad limits")
    return c


def markets(e, cfg, now):
    """The markets of one event (as Gamma gives it) in which a signal could still come."""
    tags, slug = {t.get("slug") for t in e.get("tags") or []}, e.get("slug") or ""
    f = fam(slug)
    if f in ("price", "esports") or tags & PRICE_TAGS or float(e.get("volume") or 0) > cfg.event_volume:
        return []
    out = []
    for m in e.get("markets") or []:
        toks, end = js(m.get("clobTokenIds")), ts(m.get("endDate") or e.get("endDate"))
        if m.get("closed") or m.get("acceptingOrders") is False or len(toks) != 2 or not m.get("conditionId") or not end or end < now + cfg.end_h * HOUR:
            continue
        out.append({"cid": m["conditionId"], "id": str(m["id"]), "ev": str(e["id"]), "slug": slug, "f": f, "q": m.get("question") or "", "outs": js(m.get("outcomes")), "toks": toks, "T": int(end),
                    "fee": float((m.get("feeSchedule") or {}).get("rate") or 0), "nr": bool(m.get("negRisk") or e.get("negRisk"))})
    return out


class Tape:
    """The trades of one market: time, price of outcome 0, shares, True when somebody BOUGHT outcome 0 there (or sold outcome 1) = an ask of outcome 0, else one of its bids."""

    def __init__(self):
        self.t, self.p, self.n, self.a, self.seen = [], [], [], [], {}

    def add(self, rows):
        """rows of the public trades -> times of those we did not have, in order"""
        new = []
        for r in rows:
            o = int(r["outcome_index"])
            k = f"{str(r.get('transaction_hash'))[-12:]}{o}{r['side'][:1]}{float(r['size']):g}@{float(r['price']):g}"
            if o in (0, 1) and k not in self.seen:
                self.seen[k] = int(r["timestamp"])
                p = float(r["price"])
                new.append((int(r["timestamp"]), p if o == 0 else round(1 - p, 6), float(r["size"]), (r["side"] == "BUY") == (o == 0)))
        new.sort(key=lambda x: x[0])
        for t, p, n, a in new:
            i = bisect.bisect_right(self.t, t)
            for x, v in zip((self.t, self.p, self.n, self.a), (t, p, n, a)):
                x.insert(i, v)
        return sorted({x[0] for x in new})

    def old(self, t):
        """(index of the last ask, index of the last bid) at least an hour before t; None = none"""
        i, k = bisect.bisect_right(self.t, t - HOUR) - 1, {}
        while i >= 0 and len(k) < 2:
            k.setdefault(self.a[i], i)
            i -= 1
        return k.get(True), k.get(False)

    def value(self, t):
        """price of outcome 0 by the trades at least an hour before t"""
        k = [self.p[i] for i in self.old(t) if i is not None]
        return sum(k) / len(k) if k else None

    def apart(self, t):
        """distance of the last ask trade from the last bid trade that are at least an hour old; None = one of them is missing"""
        i, k = self.old(t)
        return None if i is None or k is None else abs(self.p[i] - self.p[k])

    def dump(self):
        return [self.t, self.p, self.n, [int(x) for x in self.a], self.seen]

    @classmethod
    def of(cls, x):
        tp = cls()
        tp.t, tp.p, tp.n, tp.a, tp.seen = list(x[0]), list(x[1]), list(x[2]), [bool(q) for q in x[3]], dict(x[4])
        return tp

    def dip(self, i, c, drop=None):
        """(side, its value, its ask) when trade i was an offer far (c.drop, or `drop`) under the value of an hour before, else None"""
        if self.n[i] < c.min_shares:
            return None
        v = self.value(self.t[i])
        if v is None:
            return None
        s, w, p = (0, v, self.p[i]) if self.a[i] else (1, 1 - v, 1 - self.p[i])
        return (s, w, p) if c.lo - 1e-9 <= p < c.hi - 1e-9 and w - p >= (drop or c.drop) - 1e-9 else None

    def burst(self, t):
        """trades in the hour up to t"""
        return bisect.bisect_right(self.t, t) - bisect.bisect_right(self.t, t - HOUR)

    def trim(self, t):
        """forget what is more than three hours old, except the last ask and the last bid before that"""
        keep = set(k for k in self.old(t - 2 * HOUR) if k is not None)
        j = bisect.bisect_right(self.t, t - 3 * HOUR)
        if j > len(keep):
            q = sorted(keep) + list(range(j, len(self.t)))
            self.t, self.p, self.n, self.a = ([x[i] for i in q] for x in (self.t, self.p, self.n, self.a))
            self.seen = {k: x for k, x in self.seen.items() if x > t - 3 * HOUR}

    def above(self, s, since, target, c):
        """[(time, shares)]: who bought the side s above our resting ask after `since`"""
        i = bisect.bisect_right(self.t, since)
        return [(self.t[j], self.n[j]) for j in range(i, len(self.t)) if self.a[j] == (s == 0) and (self.p[j] if s == 0 else 1 - self.p[j]) > target + 0.0005 and self.n[j] >= c.min_shares]


def offers(asks, v, c, drop=None):
    """The asks [(price, shares), ...] that stand far enough (c.drop, or `drop`) under the value v; [] when they hold fewer than 5 shares."""
    a = sorted((float(p), float(n)) for p, n in asks if c.lo - 1e-9 <= float(p) <= v - (drop or c.drop) + 1e-9)
    return a if sum(n for _, n in a) >= c.min_shares else []


def both(a, b):
    """what stands in both looks at a book: [(price, the smaller size)]"""
    b = dict(b)
    return [(p, min(n, b[p])) for p, n in a if p in b]


def target(v, c):
    return round(min(v - c.back, c.top), 4)


def fee(rate, p, n=1.0):
    return n * rate * p * (1 - p)


def sell(bids, n, rate):
    """(dollars after the fee, shares) for up to n shares sold into the bids, the best price first"""
    got = take(sorted(((float(p), float(x)) for p, x in bids), reverse=True), int(n))
    return sum(p * x - fee(rate, p, x) for p, x in got), sum(x for _, x in got)


# ---------------------------------------------------------------------------------------------------------------------------------
# Results. The exam was written on 24 Dec 2026, before the first purchase.
EXAM = {"n1": 100, "n": 200, "days": 14, "min_c": 3.0, "t": 2.5, "n2": 400}
GROUPS = {"first": "первым, прямо из стакана", "quiet": "вслед за чужой покупкой (тихий рынок)", "first10": "первым, провалы на 10-20 центов (вне экзамена)",
          "firstx": "первым, старая цена ненадёжна (вне экзамена)", "small": "вслед, провалы на 10-20 центов (вне экзамена)", "loud": "после новостей (вне экзамена)"}
MARK = {"first": " [первым]", "quiet": "", "first10": " [первым, 10-20 ц]", "firstx": " [первым, цена ненадёжна]", "small": " [10-20 ц]", "loud": " [новости]"}
EXAMS = ("first", "quiet")                                      # each of the two is judged by the same rules, alone


ACC = {"got": ("left", "got", "t_out"), "held": ("hleft", "held", "h_out"), "taker": ("tleft", "taker", "k_out")}         # a result -> its shares left, its dollars, its last sale


def closed(p, k="got"):
    return p[ACC[k][0]] == 0


def result(p, k="got"):
    """dollars a share of a closed purchase"""
    return (p[k] - p["cost"]) / p["n"]


def stats(rows, k="got"):
    """(mean in cents, t) of closed purchases; the error counts the purchases of an event, and of a day, as one: the larger of the two"""
    v = [100 * result(p, k) for p in rows]
    if not v:
        return 0.0, 0.0
    m, se = sum(v) / len(v), 0.0
    for key in (lambda p: p["ev"], lambda p: int(p["t"] // DAY)):
        g = {}
        for p, x in zip(rows, v):
            g[key(p)] = g.get(key(p), 0.0) + x - m
        se = max(se, sum(x * x for x in g.values()) ** 0.5 / len(v))
    return m, m / se if se > 1e-9 else 0.0


def exam(rows):
    """rows = the purchases of a group in the order of purchase -> (verdict, closed ones counted, mean cents, t, days)"""
    e = EXAM
    for n in (e["n1"], e["n"], e["n2"]):
        done = [p for p in rows[:n] if closed(p)]
        m, t = stats(done)
        days = len({int(p["t"] // DAY) for p in done})
        if len(done) < n:
            return "running", len(done), m, t, days
        if n == e["n1"]:
            if m <= 0:
                return "failed", n, m, t, days
        elif m >= e["min_c"] and t >= e["t"] and days >= e["days"]:
            return "passed", n, m, t, days
        elif n == e["n"] and m <= 1.0:
            return "failed", n, m, t, days
    return "failed", n, m, t, days


def wallet(rows, k="got", start=300.0, frac=0.03, per_event=2):
    """One wallet: 3 % of its start a purchase (never more shares than the paper bot got), money locked until the end of the purchase -> (profit, deepest fall, purchases, days)"""
    rows = sorted((p for p in rows if closed(p, k)), key=lambda p: p["t"])
    cash, eq, top, low, op, n = start, 0.0, 0.0, 0.0, [], 0
    out = ACC[k][2]

    def pay(until):
        nonlocal cash, eq, top, low
        for o in sorted((x for x in op if x[0] <= until), key=lambda x: x[0]):
            cash += o[1] + o[2]
            eq += o[2]
            top, low = max(top, eq), min(low, eq - max(top, eq))
            op.remove(o)
    for p in rows:
        pay(p["t"])
        c1 = p["cost"] / p["n"]
        x = min(p["n"], int(frac * start / c1))
        if x < 5 or x * c1 > cash or sum(o[3] == p["ev"] for o in op) >= per_event:
            continue
        cash -= x * c1
        n += 1
        op.append((p[out], x * c1, x * result(p, k), p["ev"]))
    pay(float("inf"))
    return eq, low, n, (max(p[out] for p in rows) - rows[0]["t"]) / DAY if rows else 0.0


def second(rows, k):
    """The second or the third result of the purchases of a group."""
    d = [p for p in rows if closed(p, k)]
    m, t = stats(d, k)
    return {"closed": len(d), "cents": round(m, 2), "t": round(t, 1), "usd": round(sum(p[k] - p["cost"] for p in d), 2), "wallet300": round(wallet(rows, k)[0], 2)}


def summarize(pos, now):
    s = {"t": round(now), "groups": {}}
    for g in GROUPS:
        r = sorted((p for p in pos.values() if p["g"] == g), key=lambda p: p["t"])
        d = [p for p in r if closed(p)]
        (m, t), w = stats(d), wallet(r)
        s["groups"][g] = {"bought": len(r), "closed": len(d), "lost": sum(result(p) < 0 for p in d), "cents": round(m, 2), "t": round(t, 1), "usd": round(sum(p["got"] - p["cost"] for p in d), 2),
                          "target": sum(p["how"] == "target" for p in d), "bid": sum(p["how"] == "bid" for p in d), "paid": sum(p["how"] == "paid" for p in d), "open": len(r) - len(d),
                          "open_usd": round(sum(p["cost"] * p["left"] / p["n"] for p in r if not closed(p)), 2),
                          "open_mark": round(sum(p["got"] + p["left"] * p["mid"] - p["cost"] for p in r if not closed(p) and p.get("mid") is not None), 2),
                          **{k: second(r, k) for k in ("held", "taker")},
                          "wallet300": {"usd": round(w[0], 2), "low": round(w[1], 2), "n": w[2], "days": round(w[3], 1)}}
    f = {}
    for p in pos.values():
        if p["g"] in EXAMS and closed(p):
            x = f.setdefault(p["f"], [0, 0.0])
            x[0], x[1] = x[0] + 1, x[1] + 100 * result(p)
    s["fams"] = {k: [n, round(c / n, 1)] for k, (n, c) in sorted(f.items(), key=lambda q: -q[1][0])}
    s["exam"] = {}
    for g in EXAMS:
        v = exam(sorted((p for p in pos.values() if p["g"] == g), key=lambda p: p["t"]))
        s["exam"][g] = {"verdict": v[0], "n": v[1], "cents": round(v[2], 2), "t": round(v[3], 1), "days": v[4]}
    return s


def text(s, pos):
    f = lambda t: time.strftime("%d %b %H:%M", time.gmtime(t))                  # noqa: E731
    out = [f"«Резкий провал», бумага. {f(s['t'])} UTC", ""]
    for g, name in GROUPS.items():
        x = s["groups"][g]
        out.append(f"{name}: куплено {x['bought']}, закрыто {x['closed']} (в минусе {x['lost']}; по цели {x['target']}, в стакан {x['bid']}, выплата {x['paid']})"
                   + (f", в среднем {x['cents']:+.1f} цента на акцию (t {x['t']:.1f}), ${x['usd']:+.2f}" if x["closed"] else "") + (f"; открыто {x['open']} на ${x['open_usd']:.0f} (по середине стакана ${x['open_mark']:+.2f})" if x["open"] else ""))
        w = x["wallet300"]
        for k, what in ("held", "если не продавать в стакан"), ("taker", "без висящих заявок, продажа только в стакан"):
            h = x[k]
            if h["closed"]:
                out.append(f"  {what}: закрыто {h['closed']}, {h['cents']:+.1f} цента (t {h['t']:.1f}), ${h['usd']:+.2f}")
        if x["closed"]:
            out.append(f"  кошелёк $300, 3 % на покупку: ${w['usd']:+.2f} за {w['days']:.1f} дн., {w['n']} покупок, просадка ${w['low']:.0f}")
    if s["fams"]:
        out.append("  темы (закрыто, центов на акцию): " + ", ".join(f"{k} {n} / {c:+.1f}" for k, (n, c) in s["fams"].items()))
    out.append("")
    for g in EXAMS:
        e = s["exam"][g]
        out.append(f"экзамен «{GROUPS[g]}»: {dict(running='идёт', passed='СДАН', failed='НЕ СДАН')[e['verdict']]}, закрыто {e['n']} из {EXAM['n']} за {e['days']} дн. (нужно {EXAM['days']}), {e['cents']:+.1f} цента, t {e['t']:.1f}")
    out += [f"(сдан при ≥ +{EXAM['min_c']:.0f} и t ≥ {EXAM['t']}; после {EXAM['n1']} покупок минус = закрываем)", ""]
    for p in sorted(pos.values(), key=lambda p: -p["t"])[:40]:
        how = {"target": "продано по цели", "bid": "продано в стакан", "paid": "выплата"}
        r = f"{how[p['how']]} {f(p['t_out'])} ${p['got'] - p['cost']:+.2f}" if closed(p) else f"держим {p['left']}, середина {p.get('mid')}"
        out.append(f"{f(p['t'])}  {p['n']} x {p['out']} по {p['cost'] / p['n']:.3f} (час назад {p['v']:.2f}, цель {p['tg']:.2f}, сделок за час {p['burst']}){MARK[p['g']]}  {r}  | {p['q'][:110]}")
    return "\n".join(out) + "\n"
