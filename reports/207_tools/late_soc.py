"""Soccer at 30 - 60 c: before and after the 90th minute since the listed start, by price; first orders and every order. python late_soc.py"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import json, pickle, collections, math, numpy as np
import rule as R
from top2 import grp
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]; DAYS = 109
ST, TY = {}, {}
for w in WS:
    for e in json.load(open(f"games/{w}.json")):
        for m in e[5]:
            s = R.start(e, m)
            if s: ST[m[0]] = s; TY[m[0]] = m[8]
X = [x for x in pickle.load(open("capv.pkl", "rb")) if x[7] in ST and x[0] in ("same", "once") and grp(x[6]) == "soccer+rest" and x[6] not in ("ufc", "mma", "boxing", "mlb")]
def play(X, mode, rungs, cap=1e5, sh=5):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol, bef, tot in X:
        if name != mode or p not in rungs or bef >= cap: continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, ref, sp)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, ref, sp = I[t, c, s]; used = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(sh if sh else max(5, math.floor(5 / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; P.append((t, q * p, q * (pay - p), eid, p, (t - ST[c]) / 60, TY[c], s))
    return P
def line(P):
    if len(P) < 5: return f"{len(P)}"
    E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; W[int(x[0] // 604800)] += x[2]
    e = np.array(list(E.values())); c, g = sum(x[1] for x in P), sum(x[2] for x in P)
    return f"{len(P):4d} ${c / DAYS:6.2f} -> {g / DAYS:+6.2f} ({g / c:+4.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f} weeks {sum(v > 0 for v in W.values())}/{len(W)}"
if __name__ == "__main__":
    B = [(0, 30), (30, 50), (50, 70), (70, 90), (90, 100), (100, 110), (110, 125), (125, 1e9)]
    for mode in ("once", "same"):
        print("== first orders" if mode == "once" else "== every order")
        for p in (.60, .50, .40, .30, .20, .12):
            P = play(X, mode, {p}); print(f" {p:.2f}: before 90 {line([x for x in P if x[5] < 90])} | after {line([x for x in P if x[5] >= 90])}")
        P = play(X, mode, {.60, .50, .40, .30})
        for a, b in B: print(f"   60-30 c, minute {a:g}-{b if b < 1e8 else 0:g}: {line([x for x in P if a <= x[5] < b])}")
