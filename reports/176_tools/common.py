"""Shared by the tools of reports/176: polite requests, times, the t value by event. All data is public; wallet addresses are never written down."""
import calendar
import collections
import json
import os
import sys
import threading
import time

import httpx
import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
GAMMA, DATA = "https://gamma-api.polymarket.com", "https://data-api.polymarket.com"
DAY = 86400.0
loc = threading.local()


def ts(s):
    """'2026-12-31T00:00:00Z' -> unix seconds, None when there is none."""
    try:
        return float(calendar.timegm(time.strptime(s[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S"))) if s else None
    except ValueError:
        return None


def get(url, params):
    """One GET, repeated on a hiccup. None after seven failures."""
    if not hasattr(loc, "c"):
        loc.c = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=60)
    for k in range(7):
        try:
            r = loc.c.get(url, params=params)
            if r.status_code == 200:
                return r.json()
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.5 * 2 ** k)
    return None


def trades(conditions, start, end, pages=80):
    """Every public trade row of some markets between two moments, takers and makers (taker_only=false), newest first. The exchange takes `start` and `end` but does not use them
    (25 Dec 2026): the reading stops by itself at the first row that is older. -> (rows, complete?)"""
    rows, cur = [], None
    for _ in range(pages):
        d = get(DATA + "/v2/trades", {"condition": ",".join(conditions), "taker_only": "false", "limit": 1000, "start": int(start), "end": int(end), **({"cursor": cur} if cur else {})})
        if d is None:
            return rows, False
        rows += [x for x in d["data"] if start <= int(x["timestamp"]) < end]
        cur = d["pagination"].get("next_cursor")
        if not cur or not d["pagination"].get("has_more") or not d["data"] or int(d["data"][-1]["timestamp"]) < start:
            return rows, True
    return rows, False


def t_by(values, groups):
    """t of the mean when everything of one group (an event, a day) counts as one observation."""
    v, e = np.array(values, float), collections.defaultdict(float)
    for g, x in zip(groups, v - v.mean()):
        e[g] += x
    s = sum(q * q for q in e.values()) ** 0.5
    return v.mean() / (s / len(v)) if s > 1e-9 else float("nan")


def load(path):
    with open(path) as f:
        return json.load(f)
