"""Real purchases of the strangers' bots by what the SAME order met before it reached them: the dearest bid it took (the best bid of that moment). python toplv.py"""
import sys
import collections, glob, pickle
import numpy as np
from common import t_by
from realpay import issoc
from realside import dies
def top(r):
    """(dearest price the order that hit him took on his side, dollars it sold in all, cheapest) from the public rows of the seconds around; None when his fill is not found."""
    s, G = r["s"], collections.defaultdict(list)
    for t, o, side, p, n, tx in r["near"]: G[tx].append((t, o, side, p, n))
    best = None
    for tx, q in G.items():
        L = [(p if o == s else round(1 - p, 4), n) for t, o, side, p, n in q if (side == "BUY") == (o == s)]        # maker rows: bids of his side = BUY of his token or SELL of the other one
        me = [x for x in L if abs(x[0] - r["p"]) < .0006]
        if me: 
            c = (max(p for p, n in L), sum(n for p, n in L), min(p for p, n in L), min(t for t, *_ in q))
            if best is None or abs(c[3] - r["t"]) < abs(best[3] - r["t"]): best = c
    return best
if __name__ == "__main__":
    R = []
    for f in sorted(glob.glob("ar_*.pkl")):
        for r in pickle.load(open(f, "rb")):
            if not r["ok"]: continue
            b = sorted((t, p if o == r["s"] else 1 - p) for t, o, side, p, n, tx in r["path"] if t < r["t"] - 2); k = top(r)
            R.append(dict(w=r["w"], t=r["t"], p=r["p"], q=r["q"], pnl=r["pnl"], ev=r["ev"], title=r["title"], s=r["s"], sp=r["sp"] or ("soccer" if issoc(r) else "game" if " vs" in r["title"] else "other"), dies=dies(r["title"]), old=b[-1][1] if b else np.nan, age=r["t"] - b[-1][0] if b else np.nan, top=k[0] if k else np.nan, sold=k[1] if k else np.nan, low=k[2] if k else np.nan, hold=r["hold"]))
    pickle.dump(R, open("toplv.pkl", "wb")); print(len(R), "purchases, the order found for", sum(r["top"] == r["top"] for r in R), collections.Counter(r["w"] for r in R))
