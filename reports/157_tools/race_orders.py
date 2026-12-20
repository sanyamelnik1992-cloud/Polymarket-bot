"""Ступени 15m live, read-only: the order path by period (decision -> order sent -> answer) and the fill share;
for the misses, who took the ask: public trades of our side at <= our limit around the decision (another taker),
or none (the seller pulled it). Usage: python3 -I race15.py <journal_root> <since_unix> <cut1_unix> <cut2_unix> <trades_since_unix>"""
import collections
import datetime as dt
import json
import os
import statistics as stx
import sys
import time
import urllib.request

ROOT = sys.argv[1]
SINCE, CUT1, CUT2, TSINCE = (float(x) for x in sys.argv[2:6])
UA = {"User-Agent": "research-client/1.0"}
orders = []
traces = {}
for d in sorted(os.listdir(ROOT)):
    f = os.path.join(ROOT, d, "events.jsonl")
    if not os.path.exists(f):
        continue
    with open(f, errors="replace") as fh:
        for line in fh:
            if '"lock_entry"' not in line and '"lock_miss"' not in line and '"quote_trace"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("t", 0) < SINCE:
                continue
            if r["type"] == "quote_trace":
                traces[(r.get("key"), r.get("decision_ms"))] = r
            elif not r.get("maker"):
                orders.append(r)


def q(xs, p):
    xs = sorted(x for x in xs if isinstance(x, (int, float)))
    if not xs:
        return None
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def period(t):
    return "A old engine (to 14 Dec 12:00)" if t < CUT1 else "B NEX, before the 17 Dec checks" if t < CUT2 else "C NEX + reservation + recheck"


per = collections.defaultdict(list)
for r in orders:
    per[period(r["t"])].append(r)
print("== order path by period (ms): median / p90 ==")
for k in sorted(per):
    rs = per[k]
    fill = sum(r["type"] == "lock_entry" for r in rs)
    line = f"{k}: {len(rs)} orders, filled {fill} ({100 * fill / len(rs):.0f} %)"
    for f in ("queue_ms", "risk_ms", "prepare_ms", "post_ms", "ms", "book_age_ms"):
        xs = [r.get(f) for r in rs]
        if any(isinstance(x, (int, float)) for x in xs):
            line += f" | {f} {q(xs, .5)} / {q(xs, .9)}"
    print(line)
    for typ in ("lock_entry", "lock_miss"):
        xs = [r.get("ms") for r in rs if r["type"] == typ]
        if xs:
            print(f"    {typ}: answer ms median {q(xs, .5)}, own time before the post (queue+prepare) median "
                  f"{q([(r.get('queue_ms') or 0) + (r.get('prepare_ms') or 0) for r in rs if r['type'] == typ], .5)}")


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read())


def market(key):
    coin, start = key.split("-")
    m = get(f"https://gamma-api.polymarket.com/markets?slug={coin}-updown-15m-{start}&closed=true")
    return m[0] if m else None


def trades(cid):
    out, cur = [], None
    for _ in range(40):
        url = f"https://data-api.polymarket.com/v2/trades?condition={cid}&limit=500" + (f"&cursor={cur}" if cur else "")
        d = get(url)
        rows = d.get("data") if isinstance(d, dict) else d
        out += rows or []
        cur = d.get("next_cursor") if isinstance(d, dict) else None
        if not cur or not rows:
            break
        time.sleep(0.2)
    return out


print("== misses: what happened to the ask ==")
shown = False
for r in orders:
    if r["type"] != "lock_miss" or r["t"] < TSINCE:
        continue
    key, side, lim = r["key"], r["side"], r["limit"]
    dec = r.get("decision_ms") or int(r["t"] * 1000 - (r.get("ms") or 0))
    tr = traces.get((key, r.get("decision_ms")))
    trace_txt = ""
    if tr:
        bits = []
        for s in tr["samples"]:
            cheap = sum(sz for px, sz in s["asks"] if px <= lim + 1e-9)
            bits.append(f"+{s['target_ms']}ms {cheap:.0f} sh <= {lim}")
        trace_txt = "; book: " + ", ".join(bits)
    try:
        m = market(key)
        oc = json.loads(m["outcomes"])
        want = "Up" if side == "U" else "Down"
        rows = trades(m["conditionId"])
    except Exception as ex:  # noqa: BLE001
        print(key, "trades error", type(ex).__name__)
        continue
    if not shown and rows:
        print("   (trade fields:", sorted(k for k in rows[0].keys()), ")")
        shown = True
    near = []
    for x in rows:
        ts = x.get("timestamp") or x.get("match_time") or 0
        ts = float(ts)
        ts = ts * 1000 if ts < 1e12 else ts
        if not -3000 <= ts - dec <= 8000:
            continue
        outcome = x.get("outcome")
        price = float(x.get("price", 0))
        sidex = x.get("side")
        if outcome == want and sidex == "BUY" and price <= lim + 1e-9:
            near.append((round((ts - dec) / 1000, 1), price, round(float(x.get("size", 0)), 1)))
    end = dt.datetime.utcfromtimestamp(int(key.split("-")[1]) + 900)
    print(f"{key} end {end:%d %b %H:%M} {side} limit {lim} ask {r.get('ask')} x {r.get('ask_sz')} | own {r.get('queue_ms')}+{r.get('prepare_ms')} ms, "
          f"post {r.get('post_ms')} ms | trades of our side <= limit, -3..+8 s: {len(near)} {near[:8]}{trace_txt}")
    time.sleep(0.3)
