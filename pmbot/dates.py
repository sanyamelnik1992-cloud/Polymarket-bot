"""Questions with a date ("Will X happen by December 31?"): the side "nothing happens" that suddenly became cheap (reports/169). PAPER only, no orders, no keys.

The rule, frozen on 24 Dec 2026 12:00 UTC (fitted on deadlines Oct 2024 - Sep 2026, checked on later ones):
- a Yes / No question with a date in its text, about an event (no prices, counts, mentions, elections, games), 3 to 75 days before that date;
- S = the side "nothing happens": No, or Yes of "... through December 31?" and of "Will X not ...?";
- signal: S was at >= 0.90 at the last trade at least 24 h ago, and now somebody buys it at an ask of 0.65-0.85 (at least 5 shares);
- purchase: from the asks of 0.65-0.85 that stand in the book at least a minute (and at most 6 h) after that trade, once a question;
- sale: our own ask rests at 0.93; it counts as filled only when S trades above it or somebody bids it. Otherwise the shares wait for the payout.
The group "book" is the same purchase without a trade of anybody else: an ask in the band that we only see in the book. It is recorded and not examined."""
import bisect
import datetime as dt
import json
import re
import time
import tomllib
from dataclasses import dataclass, fields

DAY = 86400.0
U = dt.timezone.utc
EXCLUDE_TAGS = [100639, 102127, 84, 1312, 104152]            # games, up or down, weather, crypto prices, finance up or down

# ---------------------------------------------------------------------------------------------------------------------------------
# The family of questions: the study's own definitions (reports/169_tools), unchanged
MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
MON3 = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
MI = {m[:3]: i + 1 for i, m in enumerate(MONTHS.split("|"))}
MO = rf"(?:{MONTHS}|{MON3})\.?"
DATE = rf"{MO}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*20\d\d)?"
P_BY = re.compile(rf"\b(?:by|before|until|prior to|on or before|no later than)\s+(?:the\s+)?(?:end\s+of\s+|eo(?:y|m)\b|{DATE}|{MO}\b|20\d\d|q[1-4]\b|midnight|(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:new year|christmas|thanksgiving|halloween|labor day|easter)|\d{{1,2}}/\d{{1,2}}|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{MO})", re.I)
P_IN = re.compile(rf"\bin\s+(?:{MO}(?:\s+20\d\d)?|20\d\d|q[1-4](?:\s+20\d\d)?|h[12]\s+20\d\d|the\s+(?:first|second)\s+half)\s*\??\s*$|\b(?:this|next)\s+(?:week|month|year|weekend)\b|\bduring\s+{MO}\b|\bin\s+{MO}\s*(?:20\d\d)?\s*\?", re.I)
P_THR = re.compile(rf"\bthrough\s+(?:the\s+end\s+of\s+)?(?:{DATE}|{MO}|20\d\d)", re.I)
P_BET = re.compile(rf"\b(?:between|from)\s+{DATE}\s*(?:and|to|-|–)\s*(?:{DATE}|\d{{1,2}})", re.I)


def form(q):
    if P_THR.search(q):
        return "through"
    if P_BY.search(q):
        return "by"
    if P_BET.search(q):
        return "between"
    if P_IN.search(q):
        return "in"
    return None


YEND = re.compile(r"\b20(\d\d)\b")


def dst(y, m, d):
    """New York daylight saving on that date (second Sunday of March .. first Sunday of November)."""
    def nth(mon, n):
        x = dt.date(y, mon, 1)
        return x + dt.timedelta(days=(6 - x.weekday()) % 7 + 7 * (n - 1))
    return nth(3, 2) <= dt.date(y, m, d) < nth(11, 1)


def et_end(y, m, d):
    """23:59:59 New York time of that date in unix seconds"""
    off = 4 if dst(y, m, d) else 5
    return int(dt.datetime(y, m, d, 23, 59, 59, tzinfo=dt.timezone.utc).timestamp()) + off * 3600


def last_day(y, m):
    n = dt.date(y + (m == 12), m % 12 + 1, 1)
    return (n - dt.timedelta(days=1)).day


def deadline(q, end):
    """(unix seconds of the deadline, how it was found) from the question; `end` = the exchange's end date in unix seconds"""
    e = dt.datetime.fromtimestamp(end - 5 * 3600, dt.timezone.utc)     # the New York date of the end stamp
    before = re.search(r"\b(?:before|prior to)\b", q, re.I) is not None
    ds = list(re.finditer(rf"\b({MONTHS}|{MON3})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:\s*(?:,|\s)\s*(20\d\d))?(?!\d)", q, re.I))
    if ds:
        g = ds[-1]
        m, d = MI[g.group(1)[:3].lower()], int(g.group(2))
        # "October 1 - 31" / "June 1-7"
        r = re.match(r"\s*(?:-|–|to|and)\s*(\d{1,2})(?:st|nd|rd|th)?\b(?!:)", q[g.end():])
        if r and 1 <= int(r.group(1)) <= 31:
            d = int(r.group(1))
        if 1 <= d <= 31:
            if g.group(3):
                ys = [int(g.group(3))]
            else:
                yy = YEND.search(q[g.end():])
                ys = [2000 + int(yy.group(1))] if yy else [e.year - 1, e.year, e.year + 1]
            best = None
            for y in ys:
                try:
                    t = et_end(y, m, min(d, last_day(y, m)))
                except ValueError:
                    continue
                if best is None or abs(t - end) < abs(best - end):
                    best = t
            if best:
                if before and re.search(rf"\b(?:before|prior to)\s+(?:the\s+end\s+of\s+)?{MO}\s+\d", q, re.I) and "end of" not in q.lower():
                    best -= 86400
                return best, "day"
    g = re.search(rf"\b(before|prior to|by|in|until|through|during|end of)\s+(?:the\s+)?(?:end\s+of\s+)?({MONTHS})\b(?:\s*,?\s*(20\d\d))?", q, re.I)
    if g:
        m = MI[g.group(2)[:3].lower()]
        ys = [int(g.group(3))] if g.group(3) else [e.year - 1, e.year, e.year + 1]
        best = None
        w = g.group(1).lower()
        for y in ys:
            if w in ("before", "prior to") and "end of" not in g.group(0).lower():
                y2, m2 = (y, m - 1) if m > 1 else (y - 1, 12)
            else:
                y2, m2 = y, m
            t = et_end(y2, m2, last_day(y2, m2))
            if best is None or abs(t - end) < abs(best - end):
                best = t
        return best, "month"
    g = re.search(r"\b(before|by|in|until|through|during|end of|for)\s+(?:the\s+)?(?:end\s+of\s+)?(20\d\d)\b", q, re.I)
    if g:
        y = int(g.group(2))
        if g.group(1).lower() == "before" and "end of" not in g.group(0).lower():
            y -= 1
        return et_end(y, 12, 31), "year"
    g = re.search(r"\b[qQ]([1-4])\b(?:\s*,?\s*(20\d\d))?", q)
    if g:
        y = int(g.group(2)) if g.group(2) else e.year
        m = 3 * int(g.group(1))
        return et_end(y, m, last_day(y, m)), "quarter"
    return end, "end"


# classes that are not "something happens by a date"
X_COUNT = re.compile(r"(#|\bnumber|\bhow many|\bcount|\btotal)\b.*(tweets?|posts?|truth social)|# ?(tweets|posts)|\bpost(?:s)? \d|\bpost [\d,]+(?:-|–|\+| or more)|\btweets?\b.*\d+(?:-|–)\d+", re.I)
X_PRICE = re.compile(r"\bvaluation\b|\bhit \(?(?:high|low|\$)|\bhit \$|\bhit__|\b(?:close|closes|closed|finish|settle|settles|trade|trades|open|opens)\b[^?]*\b(?:above|below|over|under|at|between)\b[^?]*\$?\d|\bmarket cap\b|\b(?:price|prices) (?:hit|be|of|above|below)|\byield\b|\btreasury\b.*\d\.\d|\bdip to\b|\breach(?:es)? \$|\ball[- ]time high\b|\bper gallon\b|\b(?:gas|gold|silver|crude|oil|wti|brent|bitcoin|btc|ethereum|eth|solana|xrp|dogecoin|usd|euro?|rial|ruble|rupiah|yen|won|lira|peso|s&p|spx|nasdaq|dow|vix|gpu)\b[^?]*\b(?:hit|reach|above|below|touch|cross|exceed|fall to|drop to)\b[^?]*\d|\bFDV\b|\bfloor price\b", re.I)
X_ECON = re.compile(r"\b(?:cpi|ppi|pce|gdp|inflation|unemployment rate|payrolls?|jobs added|jobs report|pmi|jolts|retail sales|durable goods|consumer sentiment|job openings|initial claims|housing starts|eggs?)\b", re.I)
X_RANK = re.compile(r"\bnetflix\b|\bspotify\b|\bbox office\b|\bbillboard\b|\btop (?:song|artist|show|movie|album)|#1 (?:song|movie|show|free app|app|hit)|\btop free app|\bbest ai\b|\bbest .{0,25}\bmodel\b|\b(?:second|third|fourth|fifth)[- ]best\b|\bhave the (?:best|top|largest|most)\b|\btop ai\b|\bapp store\b|\bmost[- ](?:watched|streamed|searched|subscribed)\b|\bdomestic gross\b|\brotten tomatoes\b|\bmetacritic\b|\blargest company\b|\barena score\b|\bviews\b|\bsubscribers\b|\bfollowers\b|\bmonthly listeners\b|\bapproval\b", re.I)
X_NUM = re.compile(r"\bhow many\b|\bnumber of\b|# of|\bbetween [\d,.]+\s*(?:%|k|m|b)?\s*(?:and|-|–)|\b[\d,.]+\s*(?:-|–)\s*[\d,.]+\s*(?:%|k|m|days|times|ships|vessels|launches|tests|attacks|strikes|tornado|earthquakes|people|deaths|cases|incidents|flights|transits|jobs)", re.I)
X_ELEC = re.compile(r"\bwin (?:the|a|an|at least|\d|between)\b.*\b(?:election|primary|seat|race|house|senate|nomination|governor|mayor|vote|district|presiden|award|oscar|grammy|emmy|prize|championship|cup|league|title|game|series|tournament|open|draft|division|mvp|trophy|ballon)|\bvote share\b|\bmargin\b|\bturnout\b|\badvance (?:from|to)\b|\bseats?\b.*\bwin\b", re.I)
X_MENT = re.compile(r"\b(?:say|says|said|mention|mentions|mentioned|post|posts|tweet|tweets|utter)\b\s+[\"“'‘]|\bsay\b|\bmentions?\b.*(?:\bin\b|\bby\b|\bthis\b|\bduring\b)|\bnyt\b.*\bheadlines?\b|\bin (?:a|the) headline", re.I)

X_RACE = re.compile(r"closest .*race|\bcounty\b.*\brace\b|\bwin\b.*\bin 20\d\d\?|\bview count\b|\btimes in\b|\+ times\b|#1 ai\b", re.I)


def klass(q, title, tags):
    """what a question with a date is about; only "event" and "sport" are traded"""
    t, tags = title or "", set(tags or [])
    s = q + " | " + t
    if X_COUNT.search(s) or "tweets-markets" in tags:
        return "posts"
    if X_PRICE.search(q) or "valuation" in t.lower() or tags & {"multi-strikes", "hit-price", "equities", "commodities", "privates"} and re.search(r"\bhit|above|below|\$\d", s, re.I):
        return "price"
    if X_ECON.search(s) or tags & {"macro-indicators", "inflation", "jobs-report", "cpi"} and re.search(r"\d", q):
        return "econ"
    if X_RANK.search(s):
        return "rank"
    if X_MENT.search(q) or "mention-markets" in tags:
        return "mention"
    if X_NUM.search(s):
        return "number"
    if X_ELEC.search(q):
        return "election"
    if tags & {"sports", "nba", "nfl", "mlb", "nhl", "soccer", "esports", "golf", "tennis", "f1", "ufc", "boxing", "cfb", "epl"}:
        return "sport"
    return "election" if X_RACE.search(q) else "event"


# the side "nothing happens"
INV = re.compile(r"^\s*(?:will\s+(?:the\s+|there\s+)?(?:be\s+)?)?no\b(?! longer| cards?\b)|\bnot (?:ipo|be released|strike|raid|launch|occur|happen|meet|lower|sign|announce|announced|extradited|be arrested|be scheduled|return|be formed|be reached|close|end|invade|be confirmed|be out|leave|be held|be announced|release|visit|pass|be passed|be signed|complete|be reported|be scored|shake|be shut|be a new)\b|\bnot by\b|\bwithout failure\b|\bmake no\b|\bimpose no\b|\bhave no token\b|^No (?:release|airdrop|token|data)", re.I)


def inverted(q, form):
    """True when Yes is the side "nothing happens" """
    return form == "through" or bool(INV.search(q))


TOP = [("mideast", {"iran", "israel", "middle-east", "gaza", "hamas", "lebanon", "hezbollah", "houthis", "yemen", "syria", "strait-of-hormuz", "hormuz", "saudi-arabia", "qatar", "israel-x-iran", "iraq"}),
       ("ukraine", {"ukraine", "russia", "ukraine-map", "putin", "zelenskyy"}),
       ("geopol", {"geopolitics", "military-action", "military-strikes", "military", "china", "taiwan", "north-korea", "venezuela", "cuba", "world", "world-affairs", "foreign-policy", "nato", "diplomacy-ceasefire", "india", "pakistan"}),
       ("ai", {"ai", "openai", "anthropic", "claude", "chatgpt", "gemini", "google", "xai", "grok", "ai-releases", "deepseek", "big-tech", "tech"}),
       ("crypto", {"crypto", "airdrops", "token-launch", "tge", "defi", "bitcoin", "ethereum", "pre-market"}),
       ("courts", {"courts", "scotus", "supreme-court", "epstein", "legal", "trials", "crime", "pardons"}),
       ("uspol", {"politics", "trump", "us-politics", "congress", "trump-presidency", "elections", "doge", "government-shutdown", "immigration", "cabinet"}),
       ("business", {"business", "finance", "economy", "ipo", "ipos", "stocks", "fed", "acquisitions", "earnings", "tariffs"}),
       ("culture", {"pop-culture", "culture", "celebrities", "music", "movies", "youtube", "gaming", "video-games", "gta-vi", "tv", "streaming", "awards"})]


def topic(tags):
    s = set(tags or [])
    for n, k in TOP:
        if s & k:
            return n
    return "other"


def theme(title):
    """the title of the event without dates and small words: "Iran strike by ...?" of every month is one theme"""
    t = (title or "").lower()
    t = re.sub(r"\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b\.?", " ", t)
    t = re.sub(r"\b20\d\d\b|\d+(st|nd|rd|th)?\b", " ", t)
    t = re.sub(r"[^a-z ]", " ", t)
    t = re.sub(r"\b(by|before|end|of|in|the|a|an|will|on|or|prior|to|et|pm|this|week|month|year|who|which|what|when|next|x)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ---------------------------------------------------------------------------------------------------------------------------------
@dataclass
class Cfg:
    out_dir: str = "data/dates"
    lo: float = 0.65
    hi: float = 0.85                 # the band of the asks, hi not included
    before: float = 0.90             # S at the last trade at least a day ago
    days_from: float = 3.0
    days_to: float = 75.0
    wait_s: float = 60.0
    expire_s: float = 21600.0
    min_shares: float = 5.0
    target: float = 0.93
    shares: int = 50                 # paper; the summary also works out a small wallet
    poll_s: float = 60.0
    list_s: float = 21600.0
    slow_s: float = 600.0            # trades and results of what we hold
    event_volume: float = 500.0
    market_volume: float = 100.0


def load_cfg(path):
    with open(path, "rb") as f:
        d = tomllib.load(f)
    c = Cfg()
    known = {x.name for x in fields(Cfg)}
    for k, v in d.items():
        if k not in known:
            raise ValueError(f"unknown key {k}: this bot is paper only")
        setattr(c, k, type(getattr(c, k))(v))
    if not (0.5 <= c.lo < c.hi <= c.before < c.target < 1 and 0 < c.days_from < c.days_to and c.wait_s >= 60 and c.expire_s > c.wait_s and c.min_shares >= 5 and c.shares >= 5 and c.poll_s >= 20):
        raise ValueError("bad limits")
    return c


def js(x):
    return json.loads(x) if isinstance(x, str) else (x or [])


def ts(s):
    """a time of Gamma in unix seconds ("2026-12-26T23:59:00Z", "2026-12-24 08:01:44.12+00")"""
    if not s:
        return None
    s = s.strip().replace("Z", "+00:00").replace(" ", "T")
    if re.search(r"[+-]\d\d$", s):
        s += ":00"
    s = re.sub(r"\.(\d{1,6})\d*", lambda g: "." + g.group(1).ljust(6, "0"), s)
    x = dt.datetime.fromisoformat(s)
    return (x if x.tzinfo else x.replace(tzinfo=U)).timestamp()


def family(e, cfg, now):
    """The questions of one event (as Gamma gives it) that can give a signal within the next days."""
    tags = [t.get("slug") for t in e.get("tags") or []]
    title, out = e.get("title") or "", []
    if float(e.get("volume") or 0) < cfg.event_volume:
        return out
    for m in e.get("markets") or []:
        q, toks = m.get("question") or "", js(m.get("clobTokenIds"))
        if m.get("closed") or m.get("acceptingOrders") is False or js(m.get("outcomes")) != ["Yes", "No"] or len(toks) != 2:
            continue
        f, end = form(q), ts(m.get("endDate"))
        if not f or not end or float(m.get("volumeNum") or 0) < cfg.market_volume or klass(q, title, tags) not in ("event", "sport"):
            continue
        T, how = deadline(q, end)
        if not now + cfg.days_from * DAY <= T <= now + (cfg.days_to + 1) * DAY:
            continue
        s = 0 if inverted(q, f) else 1
        out.append({"id": str(m["id"]), "cid": m.get("conditionId"), "slug": m.get("slug"), "q": q, "title": title, "tok": toks[s], "s": s, "T": int(T), "fee": float((m.get("feeSchedule") or {}).get("rate") or 0),
                    "vol": round(float(m.get("volumeNum") or 0)), "topic": topic(tags), "theme": theme(title or q), "nr": bool(m.get("negRisk"))})
    return out


class Tape:
    """The trades of one question in terms of S: time, price of S, shares, whether a taker BOUGHT S (hit an ask of S)."""

    def __init__(self, s):
        self.s, self.t, self.p, self.n, self.b, self.read = s, [], [], [], [], 0.0

    def add(self, rows):
        """rows of the public trades; only what is newer than what we have"""
        last = self.t[-1] if self.t else 0
        new = sorted((int(r["timestamp"]), r["side"] == "BUY", int(r["outcome_index"]), float(r["size"]), float(r["price"])) for r in rows if int(r["timestamp"]) > last)
        for t, buy, o, n, p in new:
            self.t.append(t)
            self.p.append(p if o == self.s else round(1 - p, 6))
            self.n.append(n)
            self.b.append(buy == (o == self.s))
        return len(new)

    def day_before(self, t):
        """the price of S at the last trade at least 24 h before t; None = there was none"""
        i = bisect.bisect_right(self.t, t - DAY) - 1
        return self.p[i] if i >= 0 else None


def armed(tape, cfg, now):
    """The first trade of the last six hours, at least a minute old, in which somebody bought S in the band while S had been >= 0.90 a day before that trade: (time, price), else None."""
    for i in range(bisect.bisect_left(tape.t, now - cfg.expire_s), len(tape.t)):
        t, p = tape.t[i], tape.p[i]
        if t > now - cfg.wait_s:
            return None
        if tape.b[i] and tape.n[i] >= cfg.min_shares and cfg.lo - 1e-9 <= p < cfg.hi - 1e-9 and (tape.day_before(t) or 0) >= cfg.before - 1e-9:
            return t, p
    return None


def offers(asks, cfg):
    """The asks [(price, shares), ...] we may buy: those of the band, if the best one is in it and there are at least 5 shares."""
    a = sorted((float(p), float(n)) for p, n in asks)
    if not a or a[0][0] < cfg.lo - 1e-9:
        return []
    a = [x for x in a if x[0] < cfg.hi - 1e-9]
    return a if sum(n for _, n in a) >= cfg.min_shares else []


def take(asks, want):
    """what an order for `want` whole shares gets: [(price, shares), ...], the best price first"""
    out = []
    for p, n in asks:
        k = min(int(n + 1e-9), want - sum(x for _, x in out))
        if k > 0:
            out.append((p, k))
    return out


def sold_at_target(tape, cfg, since):
    """time of the first trade after `since` in which somebody bought S above our resting ask (>= 5 shares), else None"""
    for i in range(bisect.bisect_right(tape.t, since + 5), len(tape.t)):
        if tape.b[i] and tape.n[i] >= cfg.min_shares and tape.p[i] > cfg.target + 0.0005:
            return tape.t[i]
    return None


# ---------------------------------------------------------------------------------------------------------------------------------
# Results. The exam was written on 24 Dec 2026, before the first purchase. Break-even is about 15 lost of 100.
EXAM = {"n": 100, "ok": 8, "fail": 13, "n2": 200, "ok2": 20, "min_c": 3.0}


def result(p):
    """dollars a share after the fee of a closed position"""
    return (p["got"] - p["cost"]) / p["n"]


def closed(p):
    return p.get("got") is not None


def lost(p):
    return result(p) < -0.3


def exam(rows):
    """rows = the positions of the group "trade" in the order of purchase -> (verdict, counted, lost, mean cents)"""
    for n, ok in ((EXAM["n"], EXAM["ok"]), (EXAM["n2"], EXAM["ok2"])):
        r = rows[:n]
        done = [p for p in r if closed(p)]
        bad = sum(map(lost, done))
        mean = 100 * sum(map(result, done)) / len(done) if done else 0.0
        if n == EXAM["n"] and bad >= EXAM["fail"] or n == EXAM["n2"] and bad > ok:
            return "failed", len(done), bad, mean
        if len(done) < n:
            return "running", len(done), bad, mean
        if bad <= ok and mean >= EXAM["min_c"]:
            return "passed", len(done), bad, mean
    return "failed", len(done), bad, mean


def wallet(rows, start=300.0, frac=0.05, a_topic=6):
    """One wallet: 5 % of it a purchase (never more shares than the paper bot got), one open position a theme, six a topic. -> (profit, deepest fall, purchases, days)"""
    cash, eq, top, low, op, n = start, start, start, 0.0, [], 0
    rows = sorted((p for p in rows if closed(p)), key=lambda p: p["t"])

    def pay(until):
        nonlocal cash, eq, top, low
        for o in sorted(x for x in op if x[0] <= until):
            cash += o[1]
            eq += o[1] - o[2]
            top = max(top, eq)
            low = min(low, eq - top)
            op.remove(o)
    for p in rows:
        pay(p["t"])
        k = min(p["n"], int(frac * eq / (p["cost"] / p["n"])))
        c = k * p["cost"] / p["n"]
        if k < 5 or c > cash or any(o[3] == p["theme"] for o in op) or sum(o[4] == p["topic"] for o in op) >= a_topic:
            continue
        cash -= c
        n += 1
        op.append((p["t_out"], k * p["got"] / p["n"], c, p["theme"], p["topic"]))
    pay(float("inf"))
    return eq - start, low, n, (max(p["t_out"] for p in rows) - rows[0]["t"]) / DAY if rows else 0.0


GROUPS = {"trade": "по правилу", "book": "только по стакану (вне экзамена)"}


def summarize(pos, now):
    s = {"t": round(now), "groups": {}}
    for g in GROUPS:
        r = sorted((p for p in pos.values() if p["group"] == g and p.get("n")), key=lambda p: p["t"])
        d = [p for p in r if closed(p)]
        w = wallet(r)
        s["groups"][g] = {"bought": len(r), "closed": len(d), "lost": sum(map(lost, d)), "sold": sum(p["how"] == "sold" for p in d), "cents": round(100 * sum(map(result, d)) / len(d), 2) if d else None,
                          "usd": round(sum(p["got"] - p["cost"] for p in d), 2), "open": len(r) - len(d), "open_usd": round(sum(p["cost"] for p in r if not closed(p)), 2),
                          "open_mark": round(sum(p["n"] * p["bid"] - p["cost"] for p in r if not closed(p) and p.get("bid") is not None), 2),
                          "wallet300": {"usd": round(w[0], 2), "low": round(w[1], 2), "n": w[2], "days": round(w[3], 1)}}
    v = exam(sorted((p for p in pos.values() if p["group"] == "trade" and p.get("n")), key=lambda p: p["t"]))
    s["exam"] = {"verdict": v[0], "n": v[1], "lost": v[2], "cents": round(v[3], 2)}
    return s


def text(s, pos):
    f = lambda t: time.strftime("%d %b %H:%M", time.gmtime(t))                  # noqa: E731
    out = [f"«Вопросы с датой», бумага. {f(s['t'])} UTC", ""]
    for g, name in GROUPS.items():
        x = s["groups"][g]
        out.append(f"{name}: куплено {x['bought']}, закрыто {x['closed']}, проиграно {x['lost']}, продано по цели {x['sold']}"
                   + (f", в среднем {x['cents']:+.1f} цента на акцию, ${x['usd']:+.2f}" if x["closed"] else "") + (f"; открыто {x['open']} на ${x['open_usd']:.0f} (сейчас ${x['open_mark']:+.2f})" if x["open"] else ""))
        w = x["wallet300"]
        if x["closed"]:
            out.append(f"  кошелёк $300, 5 % на покупку: ${w['usd']:+.2f} за {w['days']:.0f} дн., {w['n']} покупок, просадка ${w['low']:.0f}")
    e = s["exam"]
    out += ["", f"экзамен: {dict(running='идёт', passed='СДАН', failed='НЕ СДАН')[e['verdict']]}, закрыто {e['n']} из {EXAM['n']}, проиграно {e['lost']} (сдан при ≤ {EXAM['ok']}, закрываем при ≥ {EXAM['fail']})", ""]
    for p in sorted((p for p in pos.values() if p.get("n")), key=lambda p: -p["t"])[:40]:
        r = f"{dict(sold='продано по цели', paid='выплата')[p['how']]} {f(p['t_out'])} ${p['got'] - p['cost']:+.2f}" if closed(p) else f"открыто, bid {p.get('bid')}"
        out.append(f"{f(p['t'])}  {p['n']} x {'No' if p['s'] else 'Yes'} по {p['cost'] / p['n']:.3f} (вчера {p['day']:.2f}){'' if p['group'] == 'trade' else ' [стакан]'}  {r}  | {p['q'][:110]}")
    return "\n".join(out) + "\n"
