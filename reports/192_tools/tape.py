"""Public orders of the markets of evs_TAG.pkl, by the day a market ended: t_TAG_DAY.pkl = (W, R) as in ../updn. python tape.py TAG THREADS"""
import collections, os, pickle, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path[:0] = ["/home/user/Polymarket-bot/reports/191_tools"]
from common import trades
from orders import compact
tag, th = sys.argv[1], int(sys.argv[2]); L = [m for m in pickle.load(open(f"evs_{tag}.pkl", "rb")) if not any("up-or-down" in s for s in m["series"]) and "updown" not in m["slug"] and "up-or-down" not in m["slug"] and m["start"] and m["end"]]
D = collections.defaultdict(list)
for m in L: D[time.strftime("%Y-%m-%d", time.gmtime(m["end"]))].append(m)
t0 = time.time(); print(tag, len(L), "markets,", len(D), "days,", round(sum(m["vol"] for m in L) / 1e6, 1), "M shares", flush=True); cut = []
def one(p):
    rows, ok = trades([m["cid"] for m in p], min(m["start"] for m in p) - 3600, max(m["end"] for m in p) + 7200, pages=300)
    if not ok and len(p) > 1: return {k: v for m in p for k, v in one([m]).items()}
    if not ok: cut.append(p[0]["slug"])
    return compact(rows)
with ThreadPoolExecutor(th) as ex:
    for day in sorted(D, reverse=True):
        f = f"t_{tag}_{day}.pkl"
        if os.path.exists(f): continue
        parts, cur, s = [], [], 0.
        for m in sorted(D[day], key=lambda m: m["vol"]):
            if cur and (s + m["vol"] > 60000 or len(cur) >= 20): parts.append(cur); cur, s = [], 0.
            cur.append(m); s += m["vol"]
        parts += [cur] if cur else []; R = {}
        for r in ex.map(one, parts): R.update(r)
        pickle.dump((D[day], R), open(f + "~", "wb")); os.rename(f + "~", f); print(day, len(D[day]), "markets", sum(len(x[0]) for x in R.values()), "orders", len(cut), "cut", round(time.time() - t0), "s", flush=True)
print("done", cut[:20])
