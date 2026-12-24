"""Pick the deadline family from the crawl.  python3 select_fam.py  -> fam.pkl (list of dicts)"""
import pickle, re, collections, random, sys, json, datetime as dt
D = "/tmp/claude-0/s/591621585521/scratchpad/night/agents/deadline/"
sys.path.insert(0, D)
from fam import *


def ts(s):
    if not s:
        return None
    s = s.strip().replace("Z", "+00:00").replace(" ", "T")
    if re.search(r"[+-]\d\d$", s):
        s += ":00"
    s = re.sub(r"\.(\d{1,6})\d*", lambda g: "." + g.group(1).ljust(6, "0"), s)
    x = dt.datetime.fromisoformat(s)
    return (x if x.tzinfo else x.replace(tzinfo=dt.timezone.utc)).timestamp()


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


M = pickle.load(open(D + "markets_all.pkl", "rb"))
F, skip = [], collections.Counter()
for m in M:
    q = m.get("question") or ""
    if m.get("outcomes") != '["Yes", "No"]':
        skip["not yes/no"] += 1; continue
    f = form(q)
    if not f:
        skip["no deadline form"] += 1; continue
    if (m.get("volumeNum") or 0) < 100:
        skip["volume < 100"] += 1; continue
    end = ts(m.get("endDate"))
    if not end:
        skip["no end date"] += 1; continue
    k = klass(m)
    if k == "event" and (re.search(r"closest .*race|\bcounty\b.*\brace\b|\bwin\b.*\bin 20\d\d\?|\bview count\b|\btimes in\b|\+ times\b|#1 ai\b", q, re.I)):
        k = "election" if re.search(r"race|win", q, re.I) else "number"
    T, how = deadline(q, end)
    px = m.get("outcomePrices")
    try:
        px = [float(x) for x in json.loads(px)]
    except Exception:
        px = None
    out = None
    if m.get("closed") and px and sorted(px) == [0.0, 1.0]:
        out = int(px[0] == 1.0)
    fs = m.get("feeSchedule") or {}
    ev = m["ev"]
    F.append(dict(id=m["id"], cond=m.get("conditionId"), q=q, title=ev["title"], ev=ev["id"], evslug=ev["slug"], slug=m.get("slug"), tags=ev["tags"], series=ev["series"], T=T, how=how, form=f, klass=k, topic=topic(ev["tags"]),
                  out=out, px=px, closed=bool(m.get("closed")), closedTs=ts(m.get("closedTime")), end=end, vol=m.get("volumeNum") or 0, fee=float(fs.get("rate") or 0), feeType=m.get("feeType"), negRisk=bool(m.get("negRisk")),
                  created=ts(m.get("acceptingOrdersTimestamp") or m.get("startDate") or m.get("createdAt")), desc=m.get("description") or "", tok=m.get("clobTokenIds"), uma=m.get("umaResolutionStatus"), umas=m.get("umaResolutionStatuses"),
                  umaEnd=ts(m.get("umaEndDate")) if m.get("umaEndDate") else None, bid=m.get("bestBid"), ask=m.get("bestAsk"), last=m.get("lastTradePrice"), nmk=ev["n"], group=m.get("groupItemTitle"), liq=m.get("liquidityNum")))
print(skip)
pickle.dump(F, open(D + "fam.pkl", "wb"))
now = dt.datetime(2026, 12, 24, 8, tzinfo=dt.timezone.utc).timestamp()
c = collections.Counter((f["klass"], f["closed"], f["T"] < now) for f in F)
for k, n in sorted(c.items()): print(n, k)
print(collections.Counter(f["topic"] for f in F if f["klass"] == "event"))
by = collections.defaultdict(lambda: [0, 0, 0.0, 0])
for f in F:
    if f["klass"] in ("event", "sport") and f["closed"]:
        b = by[dt.datetime.fromtimestamp(f["T"] - 6 * 3600, dt.timezone.utc).strftime("%Y-%m")]
        b[0] += 1; b[1] += (f["out"] == 1); b[2] += f["vol"]; b[3] += f["out"] is None
for k in sorted(by): print(k, by[k][0], "yes", by[k][1], "volume $m", round(by[k][2] / 1e6, 1), "no outcome", by[k][3])
