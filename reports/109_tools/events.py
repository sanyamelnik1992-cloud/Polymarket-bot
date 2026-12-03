"""Daily '<coin> above ___ on <date>' events (Binance 1m close at 12:00 ET) -> markets.json: one row per strike."""
import json, subprocess, sys, time, calendar
OUT = sys.argv[1]
coins = sys.argv[2].split(",")
d0, d1 = sys.argv[3], sys.argv[4]          # YYYY-MM-DD inclusive range of event dates
MON = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]


def get(u, tries=5):
    for k in range(tries):
        r = subprocess.run(["curl", "-sS", "-m", "60", u], capture_output=True, text=True).stdout
        try:
            return json.loads(r)
        except Exception:
            time.sleep(1 + k)
    return None


def days(a, b):
    y, m, d = map(int, a.split("-")); t = calendar.timegm((y, m, d, 0, 0, 0))
    y, m, d = map(int, b.split("-")); t1 = calendar.timegm((y, m, d, 0, 0, 0))
    while t <= t1:
        yield time.gmtime(t); t += 86400


rows = []
for c in coins:
    for g in days(d0, d1):
        slug = f"{c}-above-on-{MON[g.tm_mon - 1]}-{g.tm_mday}-{g.tm_year}"
        ev = get(f"https://gamma-api.polymarket.com/events?slug={slug}")
        if not ev:
            print("missing", slug, flush=True); continue
        ev = ev[0]
        for m in ev.get("markets") or []:
            op = json.loads(m.get("outcomePrices") or "[]")
            outs = json.loads(m.get("outcomes") or "[]")
            toks = json.loads(m.get("clobTokenIds") or "[]")
            k = float((m.get("groupItemTitle") or "nan").replace(",", "").replace("$", ""))
            win = outs[op.index("1")] if "1" in op else None
            rows.append(dict(coin=c, slug=slug, cid=m["conditionId"], strike=k, end=m.get("endDate"), win=win,
                             vol=float(m.get("volume") or 0), closed=m.get("closed"), fee=m.get("feeSchedule"),
                             q=m.get("question"), toks=toks, outs=outs))
        print(slug, len(ev.get("markets") or []), flush=True)
json.dump(rows, open(OUT, "w"))
print("markets", len(rows))
