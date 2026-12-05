"""Public trades of BTC up/down windows, maker + taker rows in API order (taker row first in each tx, makers in reverse match order).
   python3 fetch_mk2.py kind start_ts,start_ts,...   -> tape/{asset}_{kind}_{start}.json.gz"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from r110 import W, DATA  # noqa: E402  (work folder and the server's data folder: see README)

import calendar, json, sys, time, urllib.request, gzip, os
from concurrent.futures import ThreadPoolExecutor
OUT = W + '/tape'
def get(u, tries=7):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "research-script"}), timeout=40) as r:
                return json.load(r)
        except Exception:
            time.sleep(1.5 + 2 * i)
    return None
def window(args):
    asset, kind, start = args
    path = f"{OUT}/{asset}_{kind}_{start}.json.gz"
    if os.path.exists(path):
        return start, 'cached'
    ev = get(f"https://gamma-api.polymarket.com/events?slug={asset}-updown-{kind}-{start}")
    if not ev:
        return start, None
    m = ev[0]["markets"][0]
    outs = json.loads(m["outcomes"]) if isinstance(m["outcomes"], str) else m["outcomes"]
    pr = json.loads(m["outcomePrices"]) if isinstance(m.get("outcomePrices"), str) else m.get("outcomePrices")
    win = (outs[0] if float(pr[0]) > 0.5 else outs[1]) if m.get("closed") and pr else None
    if win is None:
        return start, None
    rows, cur, ok = [], None, True
    for _ in range(400):
        j = get(f"https://data-api.polymarket.com/v2/trades?condition={m['conditionId']}&limit=500&taker_only=false" + (f"&cursor={cur}" if cur else ""))
        if j is None:
            ok = False; break
        d = j.get("data") or []
        for r in d:
            rows.append([int(r["timestamp"]), r["proxy_wallet"].lower(), "B" if r["side"] == "BUY" else "S", "U" if r["outcome"] == "Up" else "D",
                         float(r["size"]), float(r["price"]), r["transaction_hash"], r.get("name") or ""])
        pg = j.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur:
            break
    if not ok:
        return start, None
    json.dump({"start": start, "win": "U" if win == "Up" else "D", "fee": m.get("feeSchedule"), "created": m.get("acceptingOrdersTimestamp"), "rows": rows}, gzip.open(path, "wt"))
    return start, len(rows)
def main():
    kind = sys.argv[1]; asset = sys.argv[3] if len(sys.argv) > 3 else 'btc'
    starts = [int(x) for x in sys.argv[2].split(',')]
    n = 0
    with ThreadPoolExecutor(6) as ex:
        for i, (st, w) in enumerate(ex.map(window, [(asset, kind, s) for s in starts])):
            if w is not None: n += 1
            if i % 10 == 0: print("done", i, len(starts), w, time.strftime("%H:%M:%S"), flush=True)
    print("windows ok", n, "of", len(starts), flush=True)
main()
