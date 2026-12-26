"""The whole pool: everything big orders sold during games into bids at least 20 c under a side from 40 c, by the price of the bid; and what a bid of $S at each cent there would have got. python pool.py"""
import pickle, collections, math, numpy as np
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]; DAYS = 109
X = [(i, r) for i, w in enumerate(WS) for r in pickle.load(open(f"rel_{w}.pkl", "rb")) if r["sp"] != "nba" and r["first"] >= .4 and r["pay"] is not None and r["first"] <= .985]
Z = ((.005, .035), (.035, .065), (.065, .105), (.105, .155), (.155, .205), (.205, .305), (.305, .405), (.405, .60))
def t(v): 
    E = collections.defaultdict(float)
    for g, e in v: E[e] += g
    e = np.array(list(E.values())); return e.sum() / math.sqrt((e ** 2).sum()) if len(e) else 0
print("price of the bid | falls a day | dollars sold there a day -> result | t | weeks in plus | share of falls with > $100")
for a, b in Z:
    v, c, wk, big = [], 0., collections.defaultdict(float), 0
    for i, r in X:
        z = [(p, q) for p, q in r["lv"] if a <= p < b and p <= r["first"] - .2 + 1e-9]
        if not z: continue
        d = sum(p * q for p, q in z); g = sum(q * (r["pay"] - p) for p, q in z); c += d; v.append((g, r["eid"])); wk[i] += g; big += d > 100
    print(f"{100 * a + .5:3.0f} - {100 * b - .5:3.0f} c | {len(v) / DAYS:5.1f} | ${c / DAYS:6.0f} -> {sum(x[0] for x in v) / DAYS:+6.0f} ({sum(x[0] for x in v) / c:+5.0%}) | t {t(v):4.1f} | {sum(x > 0 for x in wk.values())}/{len(WS)} | {big / DAYS:.2f} a day")
