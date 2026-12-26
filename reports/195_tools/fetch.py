"""All public trades of some wallets (by tag) for the last days, maker and taker marked. Stays on this computer. python who2/fetch.py DAYS TAG ..."""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import pickle, time
from concurrent.futures import ThreadPoolExecutor
from common import get, DATA
A = pickle.load(open("who2/pnl.pkl", "rb"))["addr"]; now = time.time(); since = now - float(sys.argv[1]) * 86400
def side(a, only):
    rows, cur, ok = [], None, False
    for _ in range(400):
        d = get(DATA + "/v2/trades", {"user": a, "taker_only": only, "limit": 1000, **({"cursor": cur} if cur else {})})
        if d is None: break
        rows += d["data"]; cur = d["pagination"].get("next_cursor")
        if not d["data"] or not cur or not d["pagination"].get("has_more") or int(d["data"][-1]["timestamp"]) < since: ok = True; break
    return [r for r in rows if int(r["timestamp"]) >= since], ok
def one(tg):
    t0 = time.time(); allr, ok = side(A[tg], "false"); tk, ok2 = side(A[tg], "true"); T = {(r["transaction_hash"], r["asset"] if "asset" in r else r.get("token_id"), r["price"], r["size"]) for r in tk}
    out = [dict({k: v for k, v in r.items() if k not in ("proxy_wallet", "name", "pseudonym", "bio", "profile_image", "profile_image_optimized")}, taker=(r["transaction_hash"], r["asset"] if "asset" in r else r.get("token_id"), r["price"], r["size"]) in T) for r in allr]
    pickle.dump(out, open(f"who2/tr_{tg}.pkl", "wb")); return tg, len(out), len(tk), ok and ok2, round(time.time() - t0)
with ThreadPoolExecutor(6) as ex:
    for z in ex.map(one, sys.argv[2:]): print(z, flush=True)
