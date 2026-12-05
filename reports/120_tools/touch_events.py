"""'What price will <coin> hit ...' touch ladders (daily / weekly / monthly) -> markets.json, one row per strike.

    python touch_events.py OUT.json SERIES_ID[,SERIES_ID...] [MAX_EVENTS_PER_SERIES]

Each market: "Will Bitcoin reach $X on <date>?" (up, Binance 1m High >= X) or "... dip to $X" (down, 1m Low <= X) during the
event's period in ET; it resolves YES at once on a touch. Period start = end - 1 day / 7 days (from the slug kind), or the market's own
start when it was listed later (a strike re-listed after it resolved counts touches from its listing only).
Public Gamma API only, generic client name."""
import json
import re
import sys
import time

import httpx

OUT, SIDS = sys.argv[1], sys.argv[2].split(",")
NMAX = int(sys.argv[3]) if len(sys.argv) > 3 else 40
UA = {"User-Agent": "pmbot-research/1.0"}


def ts(s):
    from datetime import datetime
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


rows = []
with httpx.Client(headers=UA, timeout=40) as c:
    for sid in SIDS:
        evs = c.get("https://gamma-api.polymarket.com/events", params={"series_id": sid, "limit": 100, "order": "endDate",
                                                                      "ascending": "false"}).json()
        evs = [e for e in evs if e.get("closed")][:NMAX]
        for e in evs:
            ee = (c.get("https://gamma-api.polymarket.com/events", params={"slug": e["slug"]}).json() or [{}])[0]
            slug = ee.get("slug", "")
            kind = "d" if "-hit-on-" in slug else ("m" if "-hit-in-" in slug else "w")
            coin = slug.split("-will-")[1].split("-hit")[0] if "-will-" in slug else "?"
            end = ts(ee["endDate"])
            start = end - (86400 if kind == "d" else 7 * 86400 if kind == "w" else 0)
            for m in ee.get("markets") or []:
                q = m.get("question") or ""
                git = m.get("groupItemTitle") or ""
                k = re.findall(r"[\d,]+(?:\.\d+)?", git.replace("$", ""))
                if not k:
                    continue
                strike = float(k[0].replace(",", ""))
                down = "↓" in git or "dip" in q.lower()
                op = json.loads(m.get("outcomePrices") or "[]")
                win = None
                if op in (["1", "0"], ["1.0", "0.0"]):
                    win = "Yes"
                elif op in (["0", "1"], ["0.0", "1.0"]):
                    win = "No"
                # a strike can be listed again later in the period (weekly ladders re-list resolved strikes at ~17:57 UTC): such a
                # market counts touches only from its own start (checked on the weekly events of Oct 26 - Nov 29)
                mst = ts(m["startDate"]) if m.get("startDate") else start
                rows.append(dict(sid=sid, slug=slug, kind=kind, coin=coin, cid=m["conditionId"], strike=strike, down=down,
                                 q=q, end=end, start=max(start, mst), estart=start, win=win, toks=json.loads(m.get("clobTokenIds") or "[]"),
                                 outs=json.loads(m.get("outcomes") or "[]"), vol=float(m.get("volume") or 0),
                                 closed_t=ts(m["closedTime"]) if m.get("closedTime") else None))
            print(slug, len(ee.get("markets") or []), flush=True)
            time.sleep(0.15)
json.dump(rows, open(OUT, "w"))
print("markets", len(rows), "resolved", sum(1 for r in rows if r["win"]))
