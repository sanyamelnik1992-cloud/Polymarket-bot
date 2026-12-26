import pickle, glob, collections, math, re, time, numpy as np
from wx_mon import tt, show
def edge(y):
    s = y[7][:-1]; hi = s.startswith("highest"); up = "orhigher" in s or "or-higher" in s or "orabove" in s; dn = "orbelow" in s or "or-below" in s or "orlower" in s
    return ("edge that ends No at once" if (up and hi) or (dn and not hi) else "edge, the safe one") if up or dn else "inside"
D = {"2026-04-01": 122, "2026-08-01": 111, "2026-11-20": 35}
for nm in ("goneatonce", "goneafter1s"):
    P = {k: pickle.load(open(f"up_{nm}_{k}.pkl", "rb")) for k in D}; print(nm)
    for k, d in D.items():
        print(k)
        for e in ("inside", "edge, the safe one", "edge that ends No at once"): show(e, [y for y in P[k] if edge(y) == e], d)
        for u in ("c", "f"): show("degrees " + u.upper(), [y for y in P[k] if re.search(r"\d" + u + r"(orhigher|orbelow|orabove)?$", y[7][:-1])], d)
