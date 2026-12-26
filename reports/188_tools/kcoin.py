"""Price markets of coins: the bids by side. "Yes" of "will it dip to / reach X" cannot die at once, "No" can. python kcoin.py"""
import glob, collections, numpy as np
from an import *
if __name__ == "__main__":
    F = sorted(glob.glob("t_crypto-prices_*.pkl")); print(F[0], F[-1])
    with Pool(3) as p:
        X = p.map(prep, F); W = [w for _, x in X for w in x]; days = len(F)
        for nm, kw in (("strict", dict(strict=True)), ("pulled after 1 s", dict())):
            P = [y for x in p.map(job, [(W[i::9], kw) for i in range(9)]) for y in x]; line(nm, P, days)
            for k, _ in collections.Counter(y[5] for y in P).most_common():
                for s in "01": line(f"   {k}, side {'Yes' if s == '0' else 'No'}", [y for y in P if y[5] == k and y[7][-1] == s], days)
