"""The context of the fills of some wallets: the whole order that hit them, the first price of that order, the start of the game and the result of the market. python who2/ctx.py NAME DAYS TAG ..."""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, json, pickle, time
from concurrent.futures import ThreadPoolExecutor
from common import get, ts, DATA, GAMMA
import hashlib
tag = lambda w: hashlib.sha256(w.lower().encode()).hexdigest()[:6]
name, days, tags = sys.argv[1], float(sys.argv[2]), sys.argv[3:]; since = time.time() - days * 86400; T = {t: pickle.load(open(f"who2/tr_{t}.pkl", "rb")) for t in tags}
C = collections.defaultdict(set)
for t, rs in T.items():
    for r in rs:
        if int(r["timestamp"]) >= since: C[r["condition_id"]].add(r["transaction_hash"])
def meta(cs):
    out = {}
    for closed in ("true", "false"):
        d = get(GAMMA + "/markets", [("condition_ids", c) for c in cs] + [("closed", closed), ("limit", 50)]) or []
        for m in d:
            pr = json.loads(m.get("outcomePrices") or "[]"); ev = (m.get("events") or [{}])[0]
            out[m["conditionId"]] = {"q": m["question"], "slug": m["slug"], "ev": ev.get("slug"), "typ": m.get("sportsMarketType"), "start": ts(m.get("gameStartTime") or ev.get("startTime")), "end": ts(m.get("endDate")), "closed": ts(m.get("closedTime")), "pay": [float(x) for x in pr] if m.get("closed") and sorted(map(str, pr)) == ["0", "1"] else None, "px": [float(x) for x in pr], "vol": float(m.get("volumeNum") or 0), "hold": m.get("secondsDelay"), "rate": (m.get("feeSchedule") or {}).get("rate"), "tick": m.get("orderPriceMinTickSize"), "min": m.get("orderMinSize"), "rew": m.get("rewardsMinSize"), "neg": m.get("negRisk")}
    return out
def rows(c):
    want, out, cur = C[c], collections.defaultdict(list), None; lo = since - 5
    for _ in range(150):
        d = get(DATA + "/v2/trades", {"condition": c, "taker_only": "false", "limit": 1000, **({"cursor": cur} if cur else {})})
        if d is None: return c, out, False
        for x in d["data"]:
            if x["transaction_hash"] in want: out[x["transaction_hash"]].append((int(x["timestamp"]), int(x["outcome_index"]), x["side"], float(x["price"]), float(x["size"]), tag(x["proxy_wallet"])))
        cur = d["pagination"].get("next_cursor")
        if not cur or not d["pagination"].get("has_more") or not d["data"] or int(d["data"][-1]["timestamp"]) < lo: return c, out, True
    return c, out, False
t0 = time.time(); L = sorted(C); M = {}
with ThreadPoolExecutor(16) as ex:
    for m in ex.map(meta, [L[i:i + 20] for i in range(0, len(L), 20)]): M.update(m)
    print(len(L), "markets,", len(M), "described,", sum(v["pay"] is not None for v in M.values()), "decided,", round(time.time() - t0), "s", flush=True)
    R = list(ex.map(rows, L))
pickle.dump({"meta": M, "tx": {c: dict(o) for c, o, _ in R}, "tags": tags}, open(f"who2/ctx_{name}.pkl", "wb")); print(sum(len(o) for _, o, _ in R), "orders,", sum(not ok for *_, ok in R), "markets cut short,", round(time.time() - t0), "s")
