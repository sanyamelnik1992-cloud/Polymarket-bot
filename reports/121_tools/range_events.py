"""The 12:00 ET range buckets "What price will <coin> be on <date>?" (slug <coin>-price-on-<month>-<day>-<year>, neg-risk; Binance
1m close of the candle closing at 12:00 ET, a value exactly on a boundary goes to the higher bracket) -> markets.json, one row per
bucket in the format of reports/109_tools/trades.py (cid, end ISO, win, coin) plus lo / hi.

    python range_events.py OUT.json SERIES_ID[,SERIES_ID...] [MAX_EVENTS]       (BTC 10041, ETH 10065, SOL 10107, XRP 10247)"""
import json
import math
import re
import sys
import time

import httpx

OUT, SIDS = sys.argv[1], sys.argv[2].split(",")
NMAX = int(sys.argv[3]) if len(sys.argv) > 3 else 40


def bucket(title):
    """'<50,000' -> (0, 50000); '50,000-52,000' -> (50000, 52000); '>68,000' -> (68000, inf); None if not a bucket."""
    t = str(title or "").replace(",", "").replace("$", "").strip()
    n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)]
    if t.startswith("<") and len(n) == 1:
        return 0.0, n[0]
    if t.startswith(">") and len(n) == 1:
        return n[0], math.inf
    if len(n) == 2 and n[0] < n[1]:
        return n[0], n[1]
    return None


rows = []
with httpx.Client(headers={"User-Agent": "pmbot-research/1.0"}, timeout=40) as c:
    for sid in SIDS:
        evs = c.get("https://gamma-api.polymarket.com/events", params={"series_id": sid, "limit": 100, "order": "endDate",
                                                                      "ascending": "false"}).json()
        evs = [e for e in evs if e.get("closed")][:NMAX]
        for e in evs:
            ee = (c.get("https://gamma-api.polymarket.com/events", params={"slug": e["slug"]}).json() or [{}])[0]
            coin = ee.get("slug", "").split("-price-on-")[0]
            for m in ee.get("markets") or []:
                b = bucket(m.get("groupItemTitle"))
                if not b:
                    continue
                op = json.loads(m.get("outcomePrices") or "[]")
                win = "Yes" if op[:1] in (["1"], ["1.0"]) else ("No" if op[:1] in (["0"], ["0.0"]) else None)
                rows.append(dict(coin=coin, slug=ee["slug"], cid=m["conditionId"], lo=b[0], hi=b[1] if math.isfinite(b[1]) else None,
                                 end=m.get("endDate") or ee.get("endDate"), win=win, vol=float(m.get("volume") or 0),
                                 q=m.get("question")))
            print(ee.get("slug"), len(ee.get("markets") or []), flush=True)
            time.sleep(0.15)
json.dump(rows, open(OUT, "w"))
print("buckets", len(rows), "resolved", sum(1 for r in rows if r["win"]))
