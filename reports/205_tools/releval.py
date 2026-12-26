"""Relative bids in games of sixteen weeks (rel_*.pkl of relsim.py). python releval.py"""
import collections, math, pickle, sys, time
import numpy as np
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]; DAYS = 109
def run(X, D, S=10., back=.9, lo=.15, hi=.985, nba=0, hold=72., tick=.01, minp=.02):
    pos, P = {}, []
    for r in sorted(X, key=lambda r: r["t"]):
        if (r["sp"] == "nba" and not nba) or not lo - 1e-9 <= r["first"] <= hi: continue
        p = math.floor((r["first"] - D) * 100 + 1e-6) / 100
        if p < minp - 1e-9 or pos.get((r["cid"], r["s"]), 0) > r["t"]: continue
        q = min(max(5, math.floor(S / p + 1e-9)), sum(n for y, n in r["lv"] if y <= p - tick + 1e-6))
        if q < 1: continue
        left, stop, end, tgt = q, min(r["t"] + hold * 3600, r["closed"]), r["t"], r["first"] * back
        if back:
            for t, n in r["back"][back]:
                if t > stop or left <= 1e-9: break
                left -= min(left, n); end = t
        if left > 1e-9: end = stop
        v = r["pay"] if r["pay"] is not None else r["last"]
        pos[r["cid"], r["s"]] = end; m = ((q - left) * tgt + left * v) / q; P.append((r["t"], q * p, q * (m - p), r["eid"], r["sp"], r["first"], p, left <= 1e-9, r["vol"], r["typ"]))
    return P
def line(A, days=DAYS):
    if len(A) < 5: return "-"
    c, g = sum(a[1] for a in A), [a[2] for a in A]; E = collections.defaultdict(float)
    for a in A: E[a[3]] += a[2]
    e = np.array(list(E.values())); return f"{len(A) / days:6.1f} a day ${c / days:6.0f} -> {sum(g) / days:+7.0f} {sum(g) / c:+6.1%} t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}, in plus {np.mean([x > 0 for x in g]):3.0%}"
if __name__ == "__main__":
    X = {w: pickle.load(open(f"rel_{w}.pkl", "rb")) for w in WS}; A = [r for w in WS for r in X[w]]; print(len(A), "orders")
    for b in (.9, None):
        print("\nsold at", b, "of the old best bid" if b else "held to the end")
        for D in (.05, .08, .10, .12, .15, .20, .25, .30, .40, .50): print(f"  {100 * D:3.0f} c under: {line(run(A, D, back=b) if b else run(A, D, back=0))}")
