"""GPU rental-price monthly-average markets (Ornn index, data.ornn.com) -> series.json (daily settles of each index, scraped from the
public market page) + markets.json (the monthly events' strikes and results) + trades.json (public taker trades).

    python gpu_data.py OUTDIR MONTH-YEAR...        e.g. december-2026 (the series started with the December 2026 event)"""
import hashlib
import json
import os
import re
import sys
import time

import httpx

OUT, MONTHS = sys.argv[1], sys.argv[2:]
UA = {"User-Agent": "pmbot-research/1.0"}
CHIPS = {"b300": "b300", "h200": "h200", "b200": "b200", "h100": "h100"}
c = httpx.Client(headers=UA, timeout=60, follow_redirects=True)
series = {}
for chip in CHIPS:
    h = c.get(f"https://data.ornn.com/markets/{chip}").text
    m = re.search(r'\\"label\\":\\"[^"\\]+\\",\\"series\\":\[(.*?)\]', h)
    pts = re.findall(r'\\"timestamp\\":\\"([0-9T:.\-]+Z)\\",\\"value\\":([0-9.]+)', m.group(1)) if m else []
    series[chip] = [[t, float(v)] for t, v in pts]
    print(chip, len(pts), pts[:1], pts[-1:])
json.dump(series, open(os.path.join(OUT, "series.json"), "w"))
rows = []
for chip in CHIPS:
    for mon in MONTHS:
        slug = f"{chip}-average-rental-price-in-{mon}"
        ev = c.get("https://gamma-api.polymarket.com/events", params={"slug": slug}).json()
        if not ev:
            print("missing", slug)
            continue
        for mk in ev[0].get("markets") or []:
            op = json.loads(mk.get("outcomePrices") or "[]")
            k = re.findall(r"\$([\d.]+)", mk.get("groupItemTitle") or mk.get("question") or "")
            rows.append(dict(chip=chip, slug=slug, cid=mk["conditionId"], strike=float(k[0]) if k else None,
                             win="Yes" if op[:1] in (["1"], ["1.0"]) else ("No" if op[:1] in (["0"], ["0.0"]) else None),
                             end=mk.get("endDate"), vol=float(mk.get("volume") or 0), q=mk.get("question")))
        print(slug, len(ev[0].get("markets") or []), round(float(ev[0].get("volume") or 0)))
json.dump(rows, open(os.path.join(OUT, "markets.json"), "w"))
tr = {}
for r in rows:
    out, cur = [], None
    for _ in range(400):
        j = c.get(f"https://data-api.polymarket.com/v2/trades?condition={r['cid']}&limit=500&taker_only=true" + (f"&cursor={cur}" if cur else "")).json()
        d = j.get("data") or []
        out += [[int(x["timestamp"]), x["side"][0], x["outcome"], float(x["size"]), float(x["price"]),
                 hashlib.sha1((x.get("proxy_wallet") or "").lower().encode()).hexdigest()[:10]] for x in d]
        pg = j.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur:
            break
        time.sleep(0.1)
    tr[r["cid"]] = out
json.dump(tr, open(os.path.join(OUT, "trades.json"), "w"))
print("markets", len(rows), "trades", sum(len(v) for v in tr.values()))
