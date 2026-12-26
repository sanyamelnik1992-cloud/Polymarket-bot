"""Loads the recordings of rec_play.py: M[(i, run)] = [slug, start, type, sport, event], Q[(i, run)] = array (exchange ms, bid 0, ask 0), T[(i, run)] = list of (exchange ms, outcome, B/S, price, shares, received ms)"""
import bisect, collections, glob, gzip, os, pickle, sys
import numpy as np
RUNS = [1798245210, 1798258983, 1798276900]
HERE = os.path.dirname(os.path.abspath(__file__))
def load(since=0, runs=(0, 1, 2)):
    M, Q, T = {}, collections.defaultdict(list), collections.defaultdict(list)
    for f in sorted(glob.glob(f"{HERE}/data/*.gz")):
        ep = int(f.rsplit(".", 3)[1]); r = bisect.bisect_right(RUNS, ep + 60) - 1
        if r not in runs or ep + 3700 < since: continue
        try:
            for l in gzip.open(f, "rt"):
                x = l.rstrip("\n").split(",")
                try:
                    if x[0] == "m": M[int(x[1]), r] = x[2:]
                    elif x[0] == "q": Q[int(x[3]), r].append((int(x[2]) or int(x[1]), float(x[4]), float(x[5])))
                    elif x[0] == "t": T[int(x[3]), r].append((int(x[2]) or int(x[1]), int(x[4]), x[5], float(x[6]), float(x[7]), int(x[1])))
                except (ValueError, IndexError): pass
        except EOFError: pass
    return M, {k: np.array(sorted(v)) for k, v in Q.items()}, {k: sorted(v) for k, v in T.items()}
if __name__ == "__main__":
    M, Q, T = load(); print(len(M), "markets", sum(map(len, Q.values())), "quotes", sum(map(len, T.values())), "trades"); pickle.dump((M, Q, T), open(f"{HERE}/ms.pkl", "wb"))
