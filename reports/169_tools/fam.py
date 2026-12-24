"""Select the deadline family and classify.  Used as a module."""
import re, datetime as dt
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


# ---------------------------------------------------------------- the date in the question
ET_OFF = 4  # hours behind UTC in summer; 5 in winter: see et_end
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
    """(unix seconds of the deadline, how it was found) from the question; `end` = Gamma end date in unix seconds"""
    e = dt.datetime.fromtimestamp(end - 5 * 3600, dt.timezone.utc)     # the New York date of the end stamp
    if e.hour < 1 and False:
        pass
    q0 = q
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


# ---------------------------------------------------------------- classes that are not "something happens by a date"
X_COUNT = re.compile(r"(#|\bnumber|\bhow many|\bcount|\btotal)\b.*(tweets?|posts?|truth social)|# ?(tweets|posts)|\bpost(?:s)? \d|\bpost [\d,]+(?:-|–|\+| or more)|\btweets?\b.*\d+(?:-|–)\d+", re.I)
X_PRICE = re.compile(r"\bvaluation\b|\bhit \(?(?:high|low|\$)|\bhit \$|\bhit__|\b(?:close|closes|closed|finish|settle|settles|trade|trades|open|opens)\b[^?]*\b(?:above|below|over|under|at|between)\b[^?]*\$?\d|\bmarket cap\b|\b(?:price|prices) (?:hit|be|of|above|below)|\byield\b|\btreasury\b.*\d\.\d|\bdip to\b|\breach(?:es)? \$|\ball[- ]time high\b|\bper gallon\b|\b(?:gas|gold|silver|crude|oil|wti|brent|bitcoin|btc|ethereum|eth|solana|xrp|dogecoin|usd|euro?|rial|ruble|rupiah|yen|won|lira|peso|s&p|spx|nasdaq|dow|vix|gpu)\b[^?]*\b(?:hit|reach|above|below|touch|cross|exceed|fall to|drop to)\b[^?]*\d|\bFDV\b|\bfloor price\b", re.I)
X_ECON = re.compile(r"\b(?:cpi|ppi|pce|gdp|inflation|unemployment rate|payrolls?|jobs added|jobs report|pmi|jolts|retail sales|durable goods|consumer sentiment|job openings|initial claims|housing starts|eggs?)\b", re.I)
X_RANK = re.compile(r"\bnetflix\b|\bspotify\b|\bbox office\b|\bbillboard\b|\btop (?:song|artist|show|movie|album)|#1 (?:song|movie|show|free app|app|hit)|\btop free app|\bbest ai\b|\bbest .{0,25}\bmodel\b|\b(?:second|third|fourth|fifth)[- ]best\b|\bhave the (?:best|top|largest|most)\b|\btop ai\b|\bapp store\b|\bmost[- ](?:watched|streamed|searched|subscribed)\b|\bdomestic gross\b|\brotten tomatoes\b|\bmetacritic\b|\blargest company\b|\barena score\b|\bviews\b|\bsubscribers\b|\bfollowers\b|\bmonthly listeners\b|\bapproval\b", re.I)
X_NUM = re.compile(r"\bhow many\b|\bnumber of\b|# of|\bbetween [\d,.]+\s*(?:%|k|m|b)?\s*(?:and|-|–)|\b[\d,.]+\s*(?:-|–)\s*[\d,.]+\s*(?:%|k|m|days|times|ships|vessels|launches|tests|attacks|strikes|tornado|earthquakes|people|deaths|cases|incidents|flights|transits|jobs)", re.I)
X_ELEC = re.compile(r"\bwin (?:the|a|an|at least|\d|between)\b.*\b(?:election|primary|seat|race|house|senate|nomination|governor|mayor|vote|district|presiden|award|oscar|grammy|emmy|prize|championship|cup|league|title|game|series|tournament|open|draft|division|mvp|trophy|ballon)|\bvote share\b|\bmargin\b|\bturnout\b|\badvance (?:from|to)\b|\bseats?\b.*\bwin\b", re.I)
X_MENT = re.compile(r"\b(?:say|says|said|mention|mentions|mentioned|post|posts|tweet|tweets|utter)\b\s+[\"“'‘]|\bsay\b|\bmentions?\b.*(?:\bin\b|\bby\b|\bthis\b|\bduring\b)|\bnyt\b.*\bheadlines?\b|\bin (?:a|the) headline", re.I)


def klass(m):
    q, t = m["question"], m["ev"]["title"] or ""
    tags = set(m["ev"]["tags"] or [])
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
    return "event"
