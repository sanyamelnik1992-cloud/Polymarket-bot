"""The live pair before the games (15 c $10 + 5 c $10, gap 25 c, no player markets) by the number of places. python fx/prepair.py"""
import sys; sys.path.insert(0, "fx")
import fixpre as F
from fixpre import *
_r = F.rungs
F.rungs = lambda b, rel, fix, gap=.25: _r(b, rel, fix, gap)
PAIR = ((.15, 10.), (.05, 10.)); V = {f"${20 * M:.0f} a side": ((), tuple((p, S * M) for p, S in PAIR), 5500, dict(usd_cap=40. * M)) for M in (1, 2, 4, 8)}
def job2(a):
    w, V = a; X = pickle.load(open(f"fx/pre_{w}.pkl", "rb")); _, Q, _ = pickle.load(open(f"/tmp/claude-0/s/591621585521/scratchpad/night/traps/lad/pre_{w}.pkl", "rb")); import json
    typ = {m[0]: str(m[8] or "") for e in json.load(open(f"{B}/{w}.json")) if e[4] == "game" for m in e[5]}; Q = [q for q in Q if typ.get(q[1]) not in PL]; out = {}
    for nm, (rel, fix, bids, kw) in V.items():
        C, n_ = choose(Q, rel, fix, bids, sides=100000) if bids else (None, [(0, 0)]); out[nm] = F.play(X, C, rel, fix, **kw), np.mean(n_, axis=0), np.max(n_, axis=0), sum(len(_r(b, rel, fix, .25)) for g, c, s, ev, sc, b in Q) / max(len({q[0] for q in Q}), 1)
    return w, out
if __name__ == "__main__":
    with Pool(4) as p: R = dict(p.map(job2, [(w, V) for w in WK]))
    for nm in V: P = [x for w in WK for x in R[w][nm][0]]; line(nm, P, DAYS, f" | mean {np.mean([R[w][nm][1][1] for w in WK]):.0f} places used, all {np.mean([R[w][nm][3] for w in WK]):.0f}")
