"""The cheap bids (12 / 6 / 3 c, $10 each) in the markets of one tag: strict = pulled at once. python an.py TAG [day from]"""
import collections, glob, os, pickle, re, sys, time
import numpy as np
from multiprocessing import Pool
sys.path[:0] = ["/tmp/claude-0/s/591621585521/scratchpad/night/updn", "/home/user/Polymarket-bot/reports/191_tools"]
os.chdir("/tmp/claude-0/s/591621585521/scratchpad/night/lad")
from sim import run, line, U
tag = sys.argv[1] if len(sys.argv) > 1 else "weather"
def fam(m):
    s = (m["series"] or ["-"])[0]
    for a, b in (("multi-strikes-hourly", "above, hourly"), ("multi-strikes", "above, daily"), ("neg-risk", "range, daily"), ("hit-price-daily", "touch, daily"), ("hit-price-weekly", "touch, weekly"), ("hit-price-monthly", "touch, monthly"), ("lowest-temp", "lowest temp."), ("daily-weather", "highest temp.")):
        if a in s: return b
    return "other"
def coin(m):
    s = m["slug"]
    for a in ("bitcoin", "btc", "ethereum", "eth", "solana", "sol", "xrp", "dogecoin", "bnb", "hype"):
        if s.startswith(a) or f"-{a}-" in s: return {"bitcoin": "btc", "ethereum": "eth", "solana": "sol", "dogecoin": "doge"}.get(a, a)
    return (m["series"] or ["-"])[0].split("-daily")[0]
def prep(f):
    L, R = pickle.load(open(f, "rb")); out = []
    for m in L:
        if m["cid"] not in R: continue
        o, lv = R[m["cid"]]
        if not np.any(np.abs(o[:, 2] - o[:, 3]) >= .1): continue
        q = np.argsort(o[:, 0], kind="stable"); back = np.empty(len(q), int); back[q] = np.arange(len(q)); o = o[q]; lv = {int(back[k]): v for k, v in lv.items()}
        out.append((m["slug"], coin(m), fam(m), m["start"], (m["closed"] or m["end"]), m["op"], m["fee"], m["vol"], o, lv))
    return len(L), out
def job(a): W, kw = a; return run(W, A, **kw)
A = U(10., .12, .06, .03)
if __name__ == "__main__":
    F = sorted(glob.glob(f"t_{tag}_*.pkl")); F = [f for f in F if len(sys.argv) < 3 or f[-14:-4] >= sys.argv[2]]
    with Pool(3) as p:
        X = p.map(prep, F); W = [w for _, x in X for w in x]; days = len(F); print(tag, days, "days,", sum(n for n, _ in X), "markets,", len(W), "with an order over 10 c")
        for nm, kw in (("strict (gone at once)", dict(strict=True)), ("pulled after 1 s", dict()), ("strict, gap 30 c", dict(strict=True, gap=.3)), ("strict, stood 60 s", dict(strict=True, sett=60.))):
            P = [y for x in p.map(job, [(W[i::9], kw) for i in range(9)]) for y in x]; line(nm, P, days)
            for k, _ in collections.Counter(y[5] for y in P).most_common(): line("   " + k, [y for y in P if y[5] == k], days)
            if nm.startswith("strict (") : 
                for k, n in collections.Counter(y[4] for y in P).most_common(8): line("      " + k, [y for y in P if y[4] == k], days)
                pickle.dump(P, open(f"P_{tag}.pkl", "wb"))
