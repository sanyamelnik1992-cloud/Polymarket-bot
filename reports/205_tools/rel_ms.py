"""Bids D cents under the best bid on the recorded stream, moved / pulled L ms after the best price moves. A fill = a taker's trade at a price under ours (a tick or more) while ours stands. python rel_ms.py"""
import collections, glob, gzip, math, os, pickle, sys
import numpy as np
M, Q, T = {}, collections.defaultdict(list), collections.defaultdict(list)
if os.path.exists("ev.pkl") and len(sys.argv) < 2: M, Q, T = pickle.load(open("ev.pkl", "rb"))
else:
    for f in sorted(glob.glob("data/*.gz")):
        try:
            for l in gzip.open(f, "rt"):
                x = l.rstrip("\n").split(",")
                if x[0] == "m": M[int(x[1]), f[:16] == "data/20261226-00"] = x[2:]
                elif x[0] == "q": Q[int(x[3]), f[:16] == "data/20261226-00"].append((int(x[2]) or int(x[1]), float(x[4]), float(x[5])))
                elif x[0] == "t": T[int(x[3]), f[:16] == "data/20261226-00"].append((int(x[2]), int(x[4]), x[5], float(x[6]), float(x[7])))
        except EOFError: pass
    pickle.dump((M, dict(Q), dict(T)), open("ev.pkl", "wb"))
def run(D, L, S=10.):
    out = []
    for k, tr in T.items():
        if k not in Q or k not in M: continue
        q = np.array(sorted(Q[k])); t = q[:, 0]
        for s in (0, 1):
            best = np.where(q[:, 1] > 0, q[:, 1], np.nan) if s == 0 else np.where(q[:, 2] < 1, 1 - q[:, 2], np.nan); until = 0
            for (ms, side, act, p, n) in sorted(tr):
                sells = (side == s and act == "S") or (side != s and act == "B")           # the taker sells our side (or buys the other one): our side's bid is hit
                pr = p if side == s else round(1 - p, 4)
                if not sells or ms < until: continue
                # our bid now: what it was L ms ago at the latest: the lowest of the prices wanted since then (moved down at once L after a fall, up L after a rise)
                i = np.searchsorted(t, ms - L, "right") - 1
                if i < 0 or not np.isfinite(best[i]): continue
                b = math.floor((best[i] - D) * 100 + 1e-6) / 100
                if b < .02 or pr > b - .01 + 1e-9: continue
                j = np.searchsorted(t, ms + 300000); after = best[min(j, len(best) - 1)]; kq = min(max(5, S // b), n); after = after if np.isfinite(after) else 0.
                jb = np.searchsorted(t, ms, "left") - 1; just = best[max(jb, 0)]
                out.append((M[k][3], kq * b, kq * (after - b), M[k][-1], ms, b, best[i], just, pr)); until = ms + 60000
    return out
if __name__ == "__main__":
    print(len(M), "markets", sum(map(len, Q.values())), "quotes", sum(map(len, T.values())), "trades")
    for nba in (False, True):
        print("NBA" if nba else "the others")
        for D in (.05, .08, .10, .15, .20):
            r = []
            for L in (0, 60, 120, 250, 500, 1000):
                F = [x for x in run(D, L) if (x[0] == "nba") == nba]; c, g = sum(x[1] for x in F), sum(x[2] for x in F); r.append(f"{len(F):4d} ${c:5.0f} {g / c if c else 0:+5.0%}")
            print(f"  {100 * D:3.0f} c:  " + " | ".join(r), "   (0, 60, 120, 250, 500, 1000 ms)")
