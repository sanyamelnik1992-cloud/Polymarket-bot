#!/usr/bin/env python3
"""Every quiet or finance event (pmbot/traps.py `family`: exactly the bot's choice) with 20 000 or more traded that was open at some time since FROM.
Volumes of the exchange count SHARES, not dollars (checked on 3 985 markets: volume / shares traded = 1.00).

python events.py DIR 2026-10-01 2026-12-26
-> DIR/events.json   [[slug, event id, end, volume, "quiet" / "finance", [[condition id, slug, end, closed at, outcome prices, volume, fee rate, start], ...]], ...]"""
import collections
import datetime as dt
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

from common import GAMMA, get
from pmbot import traps as T

OUT = {}


def market(m, e):
    return [m["conditionId"].lower(), m["slug"], m.get("endDate") or e.get("endDate"), m.get("closedTime"), json.loads(m.get("outcomePrices") or "[]"), float(m.get("volumeNum") or 0),
            float((m.get("feeSchedule") or {}).get("rate") or 0), m.get("startDate") or m.get("createdAt")]


def scan(q):
    cur, n = None, 0
    while True:
        d = get(GAMMA + "/events/keyset", {**q, "limit": 50, "volume_min": 20000, **({"after_cursor": cur} if cur else {})})
        if d is None:
            raise SystemExit(f"no answer: {q}")
        for e in d["events"]:
            n += 1
            f = T.family([t.get("slug") for t in e.get("tags") or []])
            if f:
                OUT[e["id"]] = [e["slug"], e["id"], e.get("endDate"), float(e.get("volume") or 0), f, [market(m, e) for m in e.get("markets") or [] if m.get("conditionId") and m.get("slug")]]
        cur = d.get("next_cursor")
        if not cur or not d["events"]:
            return n


if __name__ == "__main__":
    d, a, z = sys.argv[1], dt.date.fromisoformat(sys.argv[2]), dt.date.fromisoformat(sys.argv[3])
    jobs = [{"closed": "false"}, {"closed": "true", "end_date_min": f"{z}T00:00:00Z"}]            # open ones; closed ones that were decided before their end
    while a < z:                                                                               # one slice a day: the big weeks do not come through in one go
        jobs.append({"closed": "true", "end_date_min": f"{a}T00:00:00Z", "end_date_max": f"{a + dt.timedelta(days=1)}T00:00:00Z"})
        a += dt.timedelta(days=1)
    with ThreadPoolExecutor(6) as ex:
        n = sum(ex.map(scan, jobs))
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "events.json"), "w") as f:
        json.dump(list(OUT.values()), f)
    print(n, "events read,", len(OUT), "of our families,", sum(len(e[5]) for e in OUT.values()), "markets", dict(collections.Counter(e[4] for e in OUT.values())))
