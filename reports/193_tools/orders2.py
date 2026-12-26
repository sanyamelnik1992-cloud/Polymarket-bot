"""orders.py of reports/176 for any list of events: every market from MINV shares on, any stretch of time. python orders2.py EVENTS.json DIR FROM TO MINV KIND"""
import json, os, pickle, sys, time
from concurrent.futures import ThreadPoolExecutor
from common import trades, ts
from orders import compact
ev, d, a, z, minv, kind = sys.argv[1], sys.argv[2], ts(sys.argv[3] + "T00:00:00Z"), ts(sys.argv[4] + "T00:00:00Z"), float(sys.argv[5]), sys.argv[6]
L = sorted((m[5], m[0]) for e in json.load(open(ev)) if e[4] == kind for m in e[5] if m[5] >= minv); parts, cur, s = [], [], 0.0
for v, c in L:
    if cur and (s + v > 150000 or len(cur) >= 20): parts, cur, s = parts + [cur], [], 0.0
    cur.append(c); s += v
parts += [cur] if cur else []; os.makedirs(d + "/orders", exist_ok=True); t0, cut = time.time(), []; print(len(L), "markets,", len(parts), "parts", flush=True)
def one(p):
    rows, ok = trades(p, a, z)
    if not ok and len(p) > 1: return {k: v for c in p for k, v in one([c]).items()}
    if not ok: cut.append(p[0])
    return compact(rows)
with ThreadPoolExecutor(12) as ex:
    for k in range(0, len(parts), 100):
        f = f"{d}/orders/{k // 100:03d}.pkl"
        if os.path.exists(f): continue
        out = {c: v for x in ex.map(one, parts[k:k + 100]) for c, v in x.items()}
        with open(f, "wb") as h: pickle.dump(out, h)
        print(min(k + 100, len(parts)), "of", len(parts), "parts,", round(time.time() - t0), "s", flush=True)
print("done;", len(cut), "markets too long")
