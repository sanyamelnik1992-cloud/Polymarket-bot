"""The hours tape.py has cut off: public orders of the temperature markets from two hours after the listed end until the exchange closed the market -> t_wxlate_DAY.pkl, one file a day like the others. python tape_late.py FROM TO THREADS"""
import collections, os, pickle, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path[:0] = ["/home/user/Polymarket-bot/reports/191_tools"]
from common import trades
from orders import compact
A, Z, th = sys.argv[1], sys.argv[2], int(sys.argv[3]); L = {}
for tag in ("wxmid", "weather"):
    for m in pickle.load(open(f"evs_{tag}.pkl", "rb")):
        if m["slug"].startswith(("highest-temp", "lowest-temp")) and m["start"] and m["end"] and m["closed"] and m["closed"] > m["end"] + 7200 + 600: L[m["cid"]] = m
D = collections.defaultdict(list)
for m in L.values():
    d = time.strftime("%Y-%m-%d", time.gmtime(m["end"]))
    if A <= d <= Z: D[d].append(m)
t0 = time.time(); print(sum(map(len, D.values())), "markets,", len(D), "days", flush=True); cut = []
def one(p):
    rows, ok = trades([m["cid"] for m in p], min(m["end"] for m in p) + 7200, max(m["closed"] for m in p) + 600, pages=300)
    if not ok and len(p) > 1: return {k: v for m in p for k, v in one([m]).items()}
    if not ok: cut.append(p[0]["slug"])
    return compact(rows)
with ThreadPoolExecutor(th) as ex:
    for day in sorted(D, reverse=True):
        f = f"t_wxlate_{day}.pkl"
        if os.path.exists(f): continue
        parts, cur, s = [], [], 0.
        for m in sorted(D[day], key=lambda m: m["vol"]):
            if cur and (s + m["vol"] > 60000 or len(cur) >= 20): parts.append(cur); cur, s = [], 0.
            cur.append(m); s += m["vol"]
        parts += [cur] if cur else []; R = {}
        for r in ex.map(one, parts): R.update(r)
        pickle.dump((D[day], R), open(f + "~", "wb")); os.rename(f + "~", f); print(day, len(D[day]), "markets", sum(len(x[0]) for x in R.values()), "orders", len(cut), "cut", round(time.time() - t0), "s", flush=True)
print("done", cut[:20])
