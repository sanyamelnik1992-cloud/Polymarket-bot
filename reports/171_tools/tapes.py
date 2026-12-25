#!/usr/bin/env python3
"""The tapes of the study (reports/171): closed events of the exchange without games, esports, crypto, weather and "up or down", with every taker trade. No wallets are kept.
python tapes.py DIR FROM TO [TAGS]        (days of the events' end, 2026-05-01 2026-12-23; TAGS = 102516,102134: the markets on prices instead, without those of a single hour)
-> DIR/events.json   [event id, slug, end, volume, [[condition id, end, closed, outcome prices, fee type], ...]]
-> DIR/tapes/<event id>.json.gz   [[time, number of the market, outcome, 1 = bought / 0 = sold, price, shares], ...]"""
import calendar
import gzip
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

GAMMA, TRADES = "https://gamma-api.polymarket.com/events/keyset", "https://data-api.polymarket.com/v2/trades"
C = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=60, limits=httpx.Limits(max_connections=8))
lock, free = threading.Lock(), [0.0]


def get(url, params, rps=8.0):
    for k in range(6):
        with lock:
            t = free[0] = max(time.time(), free[0] + 1 / rps)
        time.sleep(max(0.0, t - time.time()))
        try:
            r = C.get(url, params=params)
            if r.status_code == 200:
                return r.json()
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(min(20, 1.2 * 2 ** k))
    raise SystemExit(f"no answer: {url} {params}")


def js(x):
    return json.loads(x) if isinstance(x, str) and x else x or []


def day(d, tag=None):
    out, cur = [], None
    while True:
        q = {"limit": 100, "closed": "true", **({"tag_id": tag, "exclude_tag_id": 102127} if tag else {"exclude_tag_id": [1, 64, 21, 84, 102127]}), "end_date_min": f"{d}T00:00:00Z", "end_date_max": f"{d}T23:59:59Z"}
        j = get(GAMMA, {**q, **({"after_cursor": cur} if cur else {})})
        for e in j.get("events") or []:
            out.append([str(e["id"]), e["slug"], e.get("endDate"), float(e.get("volume") or 0),
                        [[m.get("conditionId"), m.get("endDate"), m.get("closedTime"), js(m.get("outcomePrices")), m.get("feeType")] for m in e.get("markets") or []]])
        cur = j.get("next_cursor")
        if not cur or not j.get("events"):
            return out


def tape(d, e):
    f = os.path.join(d, "tapes", e[0] + ".json.gz")
    if os.path.exists(f):
        return
    idx, rows, cur = {m[0]: i for i, m in enumerate(e[4])}, [], None
    while True:
        j = get(TRADES, {"event_id": e[0], "limit": 1000, "taker_only": "true", **({"cursor": cur} if cur else {})})
        rows += [[r["timestamp"], idx[r["condition_id"]], r["outcome_index"], int(r["side"] == "BUY"), r["price"], r["size"]] for r in j.get("data") or [] if r["condition_id"] in idx]
        p = j.get("pagination") or {}
        cur = p.get("next_cursor")
        if not j.get("data") or not p.get("has_more") or not cur:
            break
    with gzip.open(f + ".tmp", "wt", 5) as g:
        json.dump(rows, g)
    os.replace(f + ".tmp", f)


def main():
    d, a, b = sys.argv[1], *(calendar.timegm(time.strptime(x, "%Y-%m-%d")) for x in sys.argv[2:4])
    os.makedirs(os.path.join(d, "tapes"), exist_ok=True)
    with ThreadPoolExecutor(6) as ex:
        days, tags = [time.strftime("%Y-%m-%d", time.gmtime(t)) for t in range(a, b + 1, 86400)], sys.argv[4].split(",") if len(sys.argv) > 4 else [None]
        ev = list({e[0]: e for r in ex.map(day, days * len(tags), [t for t in tags for _ in days]) for e in r if not (tags[0] and e[1].endswith("-et"))}.values())
        with open(os.path.join(d, "events.json"), "w") as f:
            json.dump(ev, f)
        print(len(ev), "events")
        for i, _ in enumerate(ex.map(lambda e: tape(d, e), [e for e in ev if e[3] <= 2e6 and e[4]])):
            if i % 500 == 0:
                print(i, "tapes", flush=True)


if __name__ == "__main__":
    main()
