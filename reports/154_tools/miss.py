"""Read-only: windows where a live lock unit tried to buy and the FAK found nothing (lock_miss), never entered.
Outcome from any unit's settle, else Gamma (public). Prints by model p band and by NEX period."""
import collections, datetime, glob, json, sys, time, urllib.request

unit = sys.argv[1]
dur = int(sys.argv[2]) if len(sys.argv) > 2 else 900
tag = {900: "15m", 300: "5m"}[dur]
NEX = datetime.datetime(2026, 12, 14, tzinfo=datetime.timezone.utc).timestamp()

winners = {}
for f in glob.glob("data/journal-*/*/events.jsonl"):
    with open(f) as fh:
        for line in fh:
            if '"settle"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") == "settle" and e.get("winner"):
                winners[e["key"]] = e["winner"]

entries, misses, fills = {}, collections.defaultdict(list), {}
for f in sorted(glob.glob(f"data/journal-{unit}/*/events.jsonl")):
    with open(f) as fh:
        for line in fh:
            if '"lock_entry"' not in line and '"lock_miss"' not in line and '"settle"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            t = e.get("type")
            if t == "lock_entry":
                entries.setdefault(e["key"], e)
            elif t == "lock_miss":
                misses[e["key"]].append(e)
            elif t == "settle":
                fills[e["key"]] = e


def gamma(key):
    coin, start = key.rsplit("-", 1)
    slug = f"{coin}-updown-{tag}-{start}"
    try:
        req = urllib.request.Request("https://gamma-api.polymarket.com/markets?closed=true&slug=" + slug, headers={"User-Agent": "research"})
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.load(r)
        if not d:
            return None
        m = d[0]
        prices = json.loads(m.get("outcomePrices") or "[]")
        outs = json.loads(m.get("outcomes") or "[]")
        if not m.get("closed") or len(prices) != 2:
            return None
        for o, p in zip(outs, prices):
            if float(p) > 0.99:
                return o
    except Exception as ex:  # noqa: BLE001
        return None
    return None


rows = []
for key, ms in misses.items():
    m0 = ms[0]
    later = key in entries
    w = winners.get(key)
    if w is None and not later:
        w = gamma(key)
        time.sleep(0.15)
    rows.append((key, m0, later, w, len(ms)))

def band(p):
    return "p>=.99" if p >= 0.99 else "p.97-.99" if p >= 0.97 else "p.95-.97" if p >= 0.95 else "p<.95"

agg = collections.defaultdict(lambda: [0, 0, 0, 0.0, 0])   # windows, outcome known, won, gross c a share at the seen ask, unknown
later_n = 0
for key, m0, later, w, n in rows:
    if later:
        later_n += 1
        continue
    p, ask, side = m0.get("p") or 0, m0.get("ask") or 0, m0.get("side")
    period = "NEX" if m0["t"] >= NEX else "old"
    for k in ((band(p), period), (band(p), "all"), ("ALL", period), ("ALL", "all")):
        a = agg[k]
        a[0] += 1
        if w is None:
            a[4] += 1
            continue
        a[1] += 1
        won = (w[0].upper() == side[0].upper())
        a[2] += won
        a[3] += (1 - ask) if won else -ask
print(f"== {unit}: windows with a miss {len(rows)}, of them entered later {later_n}, entered windows {len(entries)}")
for k in sorted(agg):
    n, known, won, gross, unk = agg[k]
    cps = 100 * gross / known if known else 0
    print(f"  {k[0]:9s} {k[1]:4s} missed {n:4d} known {known:4d} lost {known - won:3d} gross {cps:+6.2f} c/share at the seen ask (unknown {unk})")
# the missed windows at p >= 0.95 in detail (NEX period)
print("  NEX-period misses not entered later:")
for key, m0, later, w, n in sorted(rows, key=lambda r: r[1]["t"]):
    if later or m0["t"] < NEX:
        continue
    ts = datetime.datetime.utcfromtimestamp(m0["t"]).strftime("%m-%d %H:%M:%S")
    print(f"   {ts} {key} {m0.get('side')} p {m0.get('p')} ask {m0.get('ask')} sz {m0.get('ask_sz')} lim {m0.get('limit')} rel {m0.get('rel')} tries {n} -> {w}")
