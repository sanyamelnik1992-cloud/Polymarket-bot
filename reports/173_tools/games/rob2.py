"""Robustness of the college basketball rules A and C.  python -I rob2.py R1.pkl [R2.pkl]"""
import pickle, sys, datetime as dt
import numpy as np
FEE = .05
R = {"A": (.98, .01, .90, .985), "C": (.99, .005, .95, .995)}
rows = []
for f in sys.argv[1:]:
    rows += pickle.load(open(f, "rb"))

def cond(r, lag, names, t=None):
    j = np.searchsorted(r["w"], r["t"] - lag, side="right") - 1; ok = (j >= 0) & (r["t"] < r["w"][-1]); j = np.maximum(j, 0)
    fair = np.where(r["side"] == 0, r["ph"][j], 1 - r["ph"][j]); px = r["px"]; net = fair - px - FEE * px * (1 - px); k = np.zeros(len(px), bool)
    for n in names:
        F, M, lo, hi = R[n]; k |= ok & (fair >= F) & (px >= lo) & (px <= hi) & (net >= M)
    return k, fair, j

def bets(rows, lag, names):
    B = []
    for r in rows:
        k, fair, j = cond(r, lag, names)
        if k.any():
            i = int(np.argmax(k)); p = r["px"][i]; x = r["side"][i] == r["win"]
            B.append(dict(r=r, i=i, p=p, fair=fair[i], win=x, pnl=float(x) - p - FEE * p * (1 - p), left=r["left"][j[i]], per=r["per"][j[i]], sz=r["sz"][i], buy=r["buy"][i], zone=r["sz"][k].sum(),
                          mar=abs(r["mar"][j[i]]), dayn=r["day"], t=r["t"][i]))
    return B

def line(name, B):
    if not B:
        return f"{name:34s} none"
    p = np.array([b["pnl"] for b in B]); l = sum(not b["win"] for b in B); q = sum(1 - b["fair"] for b in B); pr = sum(1 - b["p"] for b in B)
    t = p.mean() / (p.std(ddof=1) / len(p) ** .5) if len(p) > 2 and p.std() > 0 else 0
    return f"{name:34s} {len(B):5d} bets {l:3d} lost (chance {q:5.1f}, price {pr:5.1f}) price {np.mean([b['p'] for b in B]):.3f} {100*p.mean():+6.2f} c t {t:+5.1f}"

print("games", len(rows), "new", sum(r["new"] for r in rows))
for lag in (60, 120):
    for names in (("A",), ("C",), ("A", "C")):
        B = bets(rows, lag, names); print(line(f"LAG {lag} {'+'.join(names)} all", B)); print(line("      games evalwp.py saw", [b for b in B if not b["r"]["new"]])); print(line("      newly matched games", [b for b in B if b["r"]["new"]]))
B = bets(rows, 60, ("A", "C"))
def split(title, key, order=None):
    print("--", title); d = {}
    for b in B:
        d.setdefault(key(b), []).append(b)
    for k in sorted(d, key=order or (lambda x: str(x))):
        print(line("   " + str(k), d[k]))
split("month", lambda b: b["dayn"][:7])
split("price", lambda b: "%.2f-%.2f" % ((lambda x: (x, x + .02))(np.floor(b["p"] * 50) / 50)))
split("ESPN chance", lambda b: "<.985" if b["fair"] < .985 else "<.99" if b["fair"] < .99 else "<.995" if b["fair"] < .995 else "<.999" if b["fair"] < .999 else ">=.999")
split("minutes of play left", lambda b: "OT" if b["per"] > 2 else "%02d+" % (min(int(b["left"] // 300) * 5, 30)))
split("score margin", lambda b: "%02d+" % (min(int(b["mar"] // 5) * 5, 30)))
split("first print's size", lambda b: "1 <5" if b["sz"] < 5 else "2 <20" if b["sz"] < 20 else "3 <100" if b["sz"] < 100 else "4 >=100")
split("print was a taker", lambda b: "buy" if b["buy"] else "sell")
split("game volume $", lambda b: "1 <1k" if b["r"]["vol"] < 1e3 else "2 <10k" if b["r"]["vol"] < 1e4 else "3 <100k" if b["r"]["vol"] < 1e5 else "4 >=100k")
split("our side", lambda b: "neutral" if b["r"]["neutral"] else ("home" if (b["r"]["side"][b["i"]] == 0) == b["r"]["home0"] else "away"))
split("weekday UTC", lambda b: dt.datetime.fromtimestamp(b["t"], dt.timezone.utc).strftime("%u %a"))
