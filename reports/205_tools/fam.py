"""What a family of wallets does: every purchase against the orders of that market around it. python who2/fam.py TAG ..."""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, pickle, time
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from common import get, ts, GAMMA
TG = sys.argv[1:]; R = []
for t in TG:
    for r in pickle.load(open(f"who2/tr_{t}.pkl", "rb")): R.append((int(r["timestamp"]), t, r["condition_id"], r.get("slug") or "", int(r["outcome_index"]), r["side"], float(r["price"]), float(r["size"])))
R.sort(); need = {x[2] for x in R}; A = {}
for g in glob.glob("games/w4[6789]/orders/*.pkl") + glob.glob("games/w5*/orders/*.pkl"):
    for c, (z, lv) in pickle.load(open(g, "rb")).items():
        if c in need and (c not in A or len(z) > len(A[c])): A[c] = z
M = {}
def meta(cs):
    o = {}
    for cl in ("true", "false"):
        for m in get(GAMMA + "/markets", [("condition_ids", c) for c in cs] + [("closed", cl), ("limit", 50)]) or []:
            pr = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]; ev = (m.get("events") or [{}])[0]; o[m["conditionId"]] = (pr if sorted(pr) == [0., 1.] else None, ts(m.get("gameStartTime") or ev.get("startTime")), float(m.get("volumeNum") or 0), m.get("sportsMarketType"))
    return o
L = sorted(need)
with ThreadPoolExecutor(8) as ex:
    for o in ex.map(meta, [L[i:i + 20] for i in range(0, len(L), 20)]): M.update(o)
E = collections.defaultdict(list)
for x in R: E[x[2], x[4]].append(x)
rows = []
for (c, s), v in E.items():
    buy = [x for x in v if x[5] == "BUY"]; sell = [x for x in v if x[5] == "SELL"]
    if not buy: continue
    cost = sum(x[6] * x[7] for x in buy); n = sum(x[7] for x in buy); got = sum(x[6] * x[7] for x in sell); left = n - sum(x[7] for x in sell); pay = M.get(c, (None,))[0]; val = left * pay[s] if pay and left > 1 else 0.
    rows.append((buy[0][0], buy[0][3], c, s, cost, n, got, left, val, got + val - cost, len({x[1] for x in v}), pay))
rows.sort(); days = 35
print(len(rows), "market sides,", "paid", round(sum(r[4] for r in rows)), "result", round(sum(r[9] for r in rows)), "| sold", round(sum(r[6] for r in rows)), "| held to the end", round(sum(r[8] for r in rows)), "| undecided", sum(r[11] is None for r in rows))
g = np.array([r[9] for r in rows]); print("in plus", f"{(g > 0).mean():.0%}", "best", np.sort(g)[::-1][:8].round(), "worst", np.sort(g)[:8].round())
pickle.dump((R, rows, M, {c: A[c] for c in A}), open("who2/fam.pkl", "wb"))
# before the purchase: the best first price (of sales into our side's bids) in the minute before, and how long since the last one far above our price
B = collections.defaultdict(list)
for x in R:
    if x[5] != "BUY" or x[2] not in A: continue
    z = A[x[2]]; own = (z[:, 1] < .5) == (x[4] == 0); t = z[:, 0]; first = z[:, 2] if x[4] == 0 else 1 - z[:, 2]; m = own & (t >= x[0] - 60) & (t <= x[0])
    if not m.any(): B["no trade in the minute before"].append(x); continue
    hi = first[m].max(); far = t[m][first[m] >= x[6] + .15]; dt = x[0] - far.max() if len(far) else None
    k = "own price within 15 c for a minute" if dt is None else "fall in the same second" if dt == 0 else "1 s before" if dt <= 1 else "2 - 5 s before" if dt <= 5 else "6 - 20 s before" if dt <= 20 else "21 - 60 s before"; B[k].append(x)
for k, v in B.items(): print(f"{k:40s} {len(v):4d} fills ${sum(x[6] * x[7] for x in v):7.0f} at {np.median([x[6] for x in v]):.2f}")
