"""First orders of a fall (S) against the later ones of the same second (W): by price, group of sports and kind of market. python wave.py"""
import pickle, collections, math, json, glob, numpy as np
from top2 import grp
X = pickle.load(open("cap.pkl", "rb")); DAYS = 109
TYPE = {}
for f in glob.glob("games/w*.json"):
    for e in json.load(open(f)):
        for m in e[5]: TYPE[m[0]] = (m[8] or "?", m[1])
once = {(p, t, c, s) for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol in X if name == "once"}
def usd(p): return {.06: 10., .03: 8., .02: 6.}.get(p, 5.)
rows = []
busy = {}
for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol in sorted((x for x in X if x[0] == "same"), key=lambda x: x[2]):
    if vol >= (1e6 if p <= .06 else 1e5) or busy.get((c, s, p), 0) > t: continue
    q = min(max(5, math.floor(usd(p) / p + 1e-9)), got)
    if q < 1: continue
    busy[c, s, p] = closed; ty, slug = TYPE.get(c, ("?", "")); rows.append((p, "S" if (p, t, c, s) in once else "W", grp(sp), ty, q * p, q * (pay - p), eid, ref, slug, s, sp, t))
def show(v):
    if len(v) < 12: return f"{len(v):4d}"
    c, g = sum(x[4] for x in v), sum(x[5] for x in v); E = collections.defaultdict(float)
    for x in v: E[x[6]] += x[5]
    e = np.array(list(E.values())); return f"{len(v) / DAYS:5.1f} a day ${c / DAYS:5.1f} {g / DAYS:+6.1f} {g / c:+5.0%} t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f}"
if __name__ == "__main__":
    pickle.dump(rows, open("wave.pkl", "wb"))
    for p in (.02, .03, .06, .12, .20, .30, .40, .50, .60):
        A = [x for x in rows if x[0] == p]; print(f"\n{100 * p:.0f} c   S {show([x for x in A if x[1] == 'S'])}   | W {show([x for x in A if x[1] == 'W'])}")
        for g in ("soccer+rest", "esports", "nhl", "nfl"):
            B = [x for x in A if x[2] == g]; print(f"    {g:12s} S {show([x for x in B if x[1] == 'S']):52s} | W {show([x for x in B if x[1] == 'W'])}")
    print("\nsoccer, W only, 12 + 20 c by kind of market")
    A = [x for x in rows if x[0] in (.12, .20) and x[2] == "soccer+rest"]; G = collections.Counter(x[3] for x in A)
    for ty, _ in G.most_common(16): print(f"  {ty:32s} S {show([x for x in A if x[3] == ty and x[1] == 'S']):52s} | W {show([x for x in A if x[3] == ty and x[1] == 'W'])}")
