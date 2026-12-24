"""Events of the daily 12:00 ET markets by slug: ev.py OUTDIR FIRST LAST -> above.json, range.json (format of reports/109_tools/events.py and reports/121_tools/range_events.py)."""
import calendar
import json
import math
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
OUT, D0, D1 = sys.argv[1:4]
MON = "january february march april may june july august september october november december".split()
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-script)"}


def get(u):
    for k in range(6):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40))
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(1 + 2 * k)
    print("ERR", u, err, flush=True)
    return None


def day(s):
    return calendar.timegm(time.strptime(s, "%Y-%m-%d"))


def bucket(title):
    t = str(title or "").replace(",", "").replace("$", "").strip()
    n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)]
    if t.startswith("<") and len(n) == 1:
        return 0.0, n[0]
    if t.startswith(">") and len(n) == 1:
        return n[0], math.inf
    if len(n) == 2 and n[0] < n[1]:
        return n[0], n[1]
    return None


def one(j):
    kind, coin, g = j
    slug = f"{coin}-{'above-on' if kind == 'above' else 'price-on'}-{MON[g.tm_mon - 1]}-{g.tm_mday}-{g.tm_year}"
    e = get(f"https://gamma-api.polymarket.com/events?slug={slug}")
    if not e:
        return kind, slug, None
    rows = []
    for m in e[0].get("markets") or []:
        try:
            op, outs = json.loads(m.get("outcomePrices") or "[]"), json.loads(m.get("outcomes") or "[]")
        except ValueError:
            continue
        win = outs[op.index("1")] if "1" in op else None
        r = dict(coin=coin, slug=slug, cid=m["conditionId"], end=m.get("endDate") or e[0].get("endDate"), win=win, vol=float(m.get("volume") or 0), fee=(m.get("feeSchedule") or {}).get("rate"), q=m.get("question"))
        if kind == "above":
            try:
                r["strike"] = float((m.get("groupItemTitle") or "").replace(",", "").replace("$", ""))
            except ValueError:
                continue
        else:
            b = bucket(m.get("groupItemTitle"))
            if not b:
                continue
            r["lo"], r["hi"] = b[0], b[1] if math.isfinite(b[1]) else None
        rows.append(r)
    return kind, slug, rows


jobs = [(k, c, time.gmtime(t)) for t in range(day(D0), day(D1) + 1, 86400) for k in ("above", "range") for c in ("bitcoin", "ethereum", "solana", "xrp")]
with ThreadPoolExecutor(8) as ex:
    res = list(ex.map(one, jobs))
for k in ("above", "range"):
    rows = [r for kk, _, rr in res if kk == k and rr for r in rr]
    json.dump(rows, open(f"{OUT}/{k}.json", "w"))
    miss = [s for kk, s, rr in res if kk == k and not rr]
    print(k, "markets", len(rows), "events", len({r["slug"] for r in rows}), "missing events", len(miss), miss[:3], miss[-3:], "unresolved", sum(r["win"] is None for r in rows), "fees", {r["fee"] for r in rows})
