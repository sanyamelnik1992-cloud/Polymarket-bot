"""Taker trades of every family market from 15.5 days before the deadline to the close.  python3 tr.py THREADS RATE   (wallets only as running numbers)
Rows: t, side (+1 BUY, -1 SELL), outcome index (0 Yes, 1 No), shares, price, wallet number inside the market."""
import sys, json, time, pickle, os, collections
from concurrent.futures import ThreadPoolExecutor
import numpy as np
D = "/tmp/claude-0/s/591621585521/scratchpad/night/agents/deadline/"
sys.path.insert(0, D)
import api
from api import get
thr = int(sys.argv[1]); api.RATE[0] = float(sys.argv[2])
OUT = D + "dl/tr75/"
os.makedirs(OUT, exist_ok=True)
F = pickle.load(open(D + "fam.pkl", "rb"))
now = 1798099200
S = [f for f in F if f["klass"] in ("event", "sport") and f["closed"] and 1727740800 <= f["T"] < now and f["closedTs"] and f["closedTs"] > f["T"] - 75 * 86400 and f["out"] is not None and f["cond"]]
S = [f for f in S if not os.path.exists(OUT + f["id"] + ".npy")]
U = "https://data-api.polymarket.com/v2/trades"
BACK = 76 * 86400


def flt(v):
    return 300 if v >= 1e8 else 100 if v >= 1e7 else 20 if v >= 1e6 else 0


def job(fs):
    cs = {f["cond"]: f for f in fs}
    stop = min(f["T"] for f in fs) - BACK
    am = flt(fs[0]["vol"])
    rows, who = collections.defaultdict(list), collections.defaultdict(dict)
    cur, pages = None, 0
    while pages < 1500:
        p = {"condition": ",".join(cs), "limit": 1000, "taker_only": "true"}
        if am:
            p.update(filter_type="CASH", filter_amount=am)
        if cur:
            p["cursor"] = cur
        r = get(U, p, timeout=60)
        if "_error" in r:
            return -1, pages
        d = r.get("data") or []
        pages += 1
        for q in d:
            f = cs.get(q["condition_id"])
            if f is None or q["outcome_index"] not in (0, 1):
                continue
            t = int(q["timestamp"])
            if t >= f["T"] - BACK:
                w = who[f["id"]]
                rows[f["id"]].append((t, 1 if q["side"] == "BUY" else -1, q["outcome_index"], float(q["size"]), float(q["price"]), w.setdefault(q["proxy_wallet"], len(w))))
        pg = r.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur or d[-1]["timestamp"] < stop:
            break
    n = 0
    for f in fs:
        a = np.array(rows.get(f["id"], []), dtype=float).reshape(-1, 6)[::-1]
        n += len(a)
        p = OUT + f["id"] + ".npy"
        np.save(p + ".tmp.npy", a); os.replace(p + ".tmp.npy", p)
    return n, pages


S.sort(key=lambda f: f["T"])
small = [f for f in S if f["vol"] < 1e4]
mid = [f for f in S if 1e4 <= f["vol"] < 5e4]
big = [f for f in S if f["vol"] >= 5e4]
J = [small[i:i + 10] for i in range(0, len(small), 10)] + [mid[i:i + 3] for i in range(0, len(mid), 3)] + [[f] for f in big]
import random
random.Random(5).shuffle(J)
print(len(S), "markets", len(J), "jobs", flush=True)
t0, n, tot, pg, bad = time.time(), 0, 0, 0, 0
with ThreadPoolExecutor(thr) as ex:
    for k, p in ex.map(job, J):
        n += 1; pg += p
        if k < 0:
            bad += 1
        else:
            tot += k
        if n % 100 == 0:
            print(n, "of", len(J), tot, "trades", pg, "pages", round(time.time() - t0), "s bad", bad, "err", api.ERR[0], flush=True)
print("DONE", n, tot, "trades", pg, "pages", round(time.time() - t0), "s bad", bad, flush=True)
