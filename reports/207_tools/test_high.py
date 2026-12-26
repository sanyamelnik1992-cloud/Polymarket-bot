"""The registered test of RULE_HIGH.md. python soc/test_high.py"""
import sys; sys.path[:0] = [".", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import glob, collections, math, numpy as np
from concurrent.futures import ProcessPoolExecutor
import slack
from slack_an import USD
from top2 import grp
from common import ts
A0, A1 = ts("2026-08-03T00:00:00Z"), ts("2026-08-31T00:00:00Z")
def play(X, k_of, modes="SW"):
    G = collections.defaultdict(dict); I = {}
    for x in X:
        if x[9] >= .28 - 1e-9 and x[10] in modes: k = (x[1], x[6], x[7]); G[k][x[0]] = max(x[2], G[k].get(x[0], 0.)); I[k] = x
    busy, P = set(), {}
    for (t, c, s), d in sorted(G.items()):
        x = I[t, c, s]; used = 0.
        for p in sorted(d, reverse=True):
            if (c, s, p) in busy: continue
            q = min(max(5, math.floor(k_of(x[8]) * USD[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy.add((c, s, p)); used += q; P[t, c, s, p] = (t, q * p, q * (x[3] - p), x[4], x[5], x[8])
    return P
def line(P):
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; W[int((x[0] - A0) // 604800)] += x[2]
    e = np.array(list(E.values())); return f"{len(P):4d} bids ${c:6.0f} -> {g:+7.0f} ({g / max(c, 1e-9):+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()) if len(e) else 0:+5.2f}, without the best {g - max([x[2] for x in P] or [0]):+7.0f}, weeks {[round(v) for _, v in sorted(W.items())]}"
if __name__ == "__main__":
    J = [(ev, sorted(glob.glob(d + "/*.pkl"))[k::4]) for ev, d in (("soc/ev_small.json", "soc/orders"), ("soc/ev_big.json", "soc/big/orders"), ("esp/ev_small.json", "esp/orders")) for k in range(4)]
    with ProcessPoolExecutor(4) as ex: Z = [x for z in ex.map(slack.job, J) for x in z]
    Z = [x for x in Z if A0 <= x[1] < A1 and x[8] <= .985]
    for modes in ("SW", "S"):
        for g in ("both", "soccer+rest", "esports"):
            X = [x for x in Z if g == "both" or grp(x[5]) == g]; one = play(X, lambda r: 1, modes)
            for nm, f in (("x2 from 60 c", lambda r: 2 if r >= .6 else 1), ("x2 below 60 c", lambda r: 2 if r < .6 else 1)):
                two = play(X, f, modes); D = [(v[0], v[1] - one.get(k, (0, 0, 0))[1], v[2] - one.get(k, (0, 0, 0))[2], *v[3:]) for k, v in two.items()]; D = [d for d in D if abs(d[1]) > 1e-9]
                print(f"{'every' if modes == 'SW' else 'first'} {g:12s} {nm:14s} ADDED {line(D)}")
            print(f"{'':18s} {'live dollars':14s}       {line(list(one.values()))}")
