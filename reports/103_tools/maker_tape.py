"""reports/103: every fill of a sample of crypto Up/Down windows WITH the maker side (who rested the order that was hit).

  python maker_tape.py FROM TO OUT.json [asset=btc] [kind=5m] [step=1]     FROM / TO = YYYY-MM-DD HH:MM (UTC), TO exclusive

data-api v2 `trades?condition=...&taker_only=false` gives taker AND maker rows of every match, `taker_only=true` the taker rows only;
a row of the first list that is not in the second one (same transaction, wallet, side, outcome, size) is a MAKER fill. Every `step`-th
window of the range. Output: {"wallets": [...], "windows": {start: {"win": "Up"/"Down"/None, "rows": [[ts, w, side, out, size, price,
taker, tx]]}}} with w / tx indexes into the wallet / transaction tables (side "B"/"S", out "U"/"D", taker 1/0). Public data only."""
import calendar
import json
import sys
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

DUR = {"5m": 300, "15m": 900}


def ts_of(s):
    d, t = s.split(" ")
    y, m, dd = map(int, d.split("-"))
    hh, mm = map(int, t.split(":"))
    return calendar.timegm((y, m, dd, hh, mm, 0))


def get(u, tries=6):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "research-script"}), timeout=40) as r:
                return json.load(r)
        except Exception:  # noqa: BLE001
            time.sleep(1 + 2 * i)
    return {}


def pages(cid, taker_only):
    rows, cur = [], None
    for _ in range(120):
        j = get(f"https://data-api.polymarket.com/v2/trades?condition={cid}&limit=500&taker_only={'true' if taker_only else 'false'}"
                + (f"&cursor={cur}" if cur else ""))
        d = j.get("data") or []
        rows += d
        pg = j.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur:
            break
    return rows


def window(args):
    asset, kind, start = args
    ev = get(f"https://gamma-api.polymarket.com/events?slug={asset}-updown-{kind}-{start}")
    if not ev:
        return start, None
    m = ev[0]["markets"][0]
    outs = json.loads(m["outcomes"]) if isinstance(m["outcomes"], str) else m["outcomes"]
    pr = json.loads(m["outcomePrices"]) if isinstance(m.get("outcomePrices"), str) else m.get("outcomePrices")
    win = (outs[0] if float(pr[0]) > 0.5 else outs[1]) if m.get("closed") and pr else None
    allr, tk = pages(m["conditionId"], False), pages(m["conditionId"], True)
    key = lambda r: (r["transaction_hash"], r["proxy_wallet"].lower(), r["side"], r["outcome"], round(float(r["size"]), 4))  # noqa: E731
    left = Counter(key(r) for r in tk)
    out = []
    for r in allr:
        k = key(r)
        taker = 1 if left[k] > 0 else 0
        if taker:
            left[k] -= 1
        out.append((int(r["timestamp"]), r["proxy_wallet"].lower(), "B" if r["side"] == "BUY" else "S",
                    "U" if r["outcome"] == "Up" else "D", float(r["size"]), float(r["price"]), taker, r["transaction_hash"]))
    return start, {"win": None if win is None else ("U" if win == "Up" else "D"), "rows": out}


def main():
    a, b, path = ts_of(sys.argv[1]), ts_of(sys.argv[2]), sys.argv[3]
    asset = sys.argv[4] if len(sys.argv) > 4 else "btc"
    kind = sys.argv[5] if len(sys.argv) > 5 else "5m"
    step = int(sys.argv[6]) if len(sys.argv) > 6 else 1
    d = DUR[kind]
    starts = list(range(a - a % d, b, d))[::step]
    W, wal, txs = {}, {}, {}
    with ThreadPoolExecutor(8) as ex:
        for i, (st, w) in enumerate(ex.map(window, [(asset, kind, s) for s in starts])):
            if w is None:
                continue
            rows = []
            for ts, wa, sd, ou, sz, px, tk, tx in w["rows"]:
                rows.append([ts, wal.setdefault(wa, len(wal)), sd, ou, sz, px, tk, txs.setdefault(tx, len(txs))])
            W[st] = {"win": w["win"], "rows": rows}
            if i % 20 == 0:
                print("done", i, len(starts), time.strftime("%H:%M:%S"), flush=True)
    names = [None] * len(wal)
    for k, v in wal.items():
        names[v] = k
    json.dump({"asset": asset, "kind": kind, "wallets": names, "windows": W}, open(path, "w"))
    print("windows", len(W), "rows", sum(len(w["rows"]) for w in W.values()), "wallets", len(names))


if __name__ == "__main__":
    main()
