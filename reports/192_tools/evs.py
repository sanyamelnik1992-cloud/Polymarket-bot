"""Closed events of one tag that ended between two days -> evs_TAG.pkl: a row per market. python evs.py TAG 2026-11-20 2026-12-25 [min volume]"""
import json, pickle, sys, time
sys.path[:0] = ["/home/user/Polymarket-bot/reports/191_tools"]
from common import GAMMA, get, ts
from concurrent.futures import ThreadPoolExecutor
tag, a, z = sys.argv[1:4]; mv = float(sys.argv[4]) if len(sys.argv) > 4 else 500.
def day(k):
    lo = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(k)); hi = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(k + 86400 - 1)); out, cur = [], None
    while True:
        r = get(GAMMA + "/events/keyset", {"closed": "true", "limit": 100, "tag_slug": tag, "end_date_min": lo, "end_date_max": hi, **({"after_cursor": cur} if cur else {})})
        if r is None: print("cut", lo); return out
        for e in r["events"]:
            tags = sorted(t.get("slug") or "" for t in e.get("tags") or [])
            for m in e.get("markets") or []:
                try: op = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
                except ValueError: continue
                if sorted(op) != [0., 1.] or float(m.get("volumeNum") or 0) < mv: continue
                out.append(dict(ev=e["slug"], slug=m["slug"], cid=m["conditionId"].lower(), op=op, vol=float(m["volumeNum"]), fee=float((m.get("feeSchedule") or {}).get("rate") or 0), tick=m.get("orderPriceMinTickSize"), start=ts(m.get("startDate") or e.get("startDate")),
                                end=ts(m.get("endDate") or e.get("endDate")), closed=ts((m.get("closedTime") or "").replace("+00", "")), series=[s.get("slug") for s in e.get("series") or []], tags=tags, neg=bool(m.get("negRisk"))))
        cur = r.get("next_cursor")
        if not cur or not r["events"]: return out
if __name__ == "__main__":
    t = time.time(); days = range(int(ts(a + "T00:00:00Z")), int(ts(z + "T00:00:00Z")), 86400)
    with ThreadPoolExecutor(10) as ex: L = [m for d in ex.map(day, days) for m in d]
    pickle.dump(L, open(f"evs_{tag}.pkl", "wb")); import collections
    n = collections.Counter((m["series"] or ["-"])[0] for m in L); v = collections.Counter()
    for m in L: v[(m["series"] or ["-"])[0]] += m["vol"]
    print(tag, len(L), "markets,", round(sum(v.values()) / 1e6, 1), "M$,", round(time.time() - t), "s"); print([(k, n[k], round(x / 1e6, 2)) for k, x in v.most_common(45)])
