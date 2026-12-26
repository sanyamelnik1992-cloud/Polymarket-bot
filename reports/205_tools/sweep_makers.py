"""Every maker of the deep orders in games: for each market of a week with an order that ran >= 15 c through the book, all public rows (takers and makers) of the seconds around it.
The wallets stay in this pickle on this computer (never printed, never committed): only hash tags are shown. python sweep_makers.py w49 w50 ..."""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, hashlib, os, pickle, threading, time
from concurrent.futures import ThreadPoolExecutor
from common import get, DATA
tag = lambda w: hashlib.sha256(w.lower().encode()).hexdigest()[:6]
def one(z):
    cid, times = z; lo, hi = min(times) - 3, max(times) + 4; rows, cur = [], None
    for _ in range(120):
        d = get(DATA + "/v2/trades", {"condition": cid, "taker_only": "false", "limit": 1000, **({"cursor": cur} if cur else {})})
        if d is None: return cid, rows, False
        for x in d["data"]:
            t = int(x["timestamp"])
            if t < lo: return cid, rows, True
            if any(a - 3 <= t <= a + 4 for a in times): rows.append((t, int(x["outcome_index"]), x["side"], float(x["price"]), float(x["size"]), x["transaction_hash"][-12:], tag(x["proxy_wallet"]), x["proxy_wallet"].lower()))
        cur = d["pagination"].get("next_cursor")
        if not cur or not d["pagination"].get("has_more") or not d["data"]: return cid, rows, True
    return cid, rows, False
for w in sys.argv[1:]:
    X = pickle.load(open(f"../rel_{w}.pkl" if os.path.exists(f"../rel_{w}.pkl") else f"rel_{w}.pkl", "rb")); M = collections.defaultdict(list)
    for r in X:
        if r["deep"] >= .15 - 1e-9 and r["sp"] != "nba": M[r["cid"]].append(r["t"])
    t0, L = time.time(), sorted(M.items())
    with ThreadPoolExecutor(24) as ex: R = list(ex.map(one, L))
    pickle.dump({"markets": M, "rows": {c: r for c, r, ok in R}, "bad": [c for c, r, ok in R if not ok]}, open(f"who2/mk_{w}.pkl", "wb"))
    print(w, len(L), "markets", sum(len(r) for _, r, _ in R), "rows", sum(not ok for *_, ok in R), "cut short", round(time.time() - t0), "s", flush=True)
