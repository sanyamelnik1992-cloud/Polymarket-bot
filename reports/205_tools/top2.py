"""Third ladder (five shares at 60/50/40/30 c, gap 20 c) and the middle one (20/12 c, $5, gap 30 c) on ALL public orders of 16 weeks, by group of sports; held to the result. python top2.py"""
import pickle, collections, math, numpy as np
Z = pickle.load(open("fixrungs.pkl", "rb")); modes = ("at once", "same second", "+1 s")
ESP = {"cs2", "dota2", "lol", "val", "hok", "mlbb", "r6siege", "rl", "ow", "sc2", "codmw", "wildrift", "pubg", "ea", "efoot", "cod", "sc", "overwatch"}
BASK = {"cbb", "cwbb", "wnba", "bnk", "bkcba", "euroleague", "bkaba", "bkjpn", "bkkbl", "bknbl", "bkcl", "bkfr1", "bkligend", "bkseriea", "bkarg", "bkgr1"}
OTH = {"nfl", "cfb", "nhl", "khl", "atp", "wta", "itf", "itsb", "ttt", "f1", "crint", "ipl", "ahl", "shl", "ruprem", "mlb"}
def grp(sp):
    if sp in ESP: return "esports"
    if sp in ("nfl", "nhl", "cfb", "atp", "wta", "itf", "khl", "f1", "cbb", "itsb"): return sp
    if sp in BASK or sp.startswith("bk") or sp.startswith("cw") or "nba" in sp: return "basketball"
    if sp.startswith("cr") or sp in ("ipl", "bbl", "sa20", "wbbl", "psl", "t20"): return "cricket"
    return "soccer+rest"
WK = (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)
def tab(m, prices, gap, shares=None, usd=None):
    A = []
    for w, z in zip(WK, Z):
        for p in prices:
            for t, c, g, eid, sp, ref, pp in z.get((m, (p, gap)), ()):
                n = c / pp; k = min(shares, n) / n if shares else min(max(5, math.floor(usd / pp)), n) / n; A.append((t, c * k, g * k, eid, sp, p, w))
    return A
def line(A, days=109):
    if not A: return "-"
    c, g = sum(a[1] for a in A), sum(a[2] for a in A); E, D, W = collections.defaultdict(float), collections.defaultdict(float), collections.defaultdict(float)
    for a in A: E[a[3]] += a[2]; D[int(a[0] // 86400)] += a[2]; W[a[6]] += a[2]
    e = np.array(list(E.values())); return f"{len(A) / days:5.1f} a day ${c / days:6.1f} {g / days:+6.1f} {g / c:+5.0%} t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}, days in plus {np.mean([v > 0 for v in D.values()]):.0%}, worst {min(D.values()):+.0f}, weeks in plus {sum(v > 0 for v in W.values())}/{len(W)}"
if __name__ == "__main__":
    for name, pr, gap, kw in (("TOP 60/50/40/30, 5 shares, 20 c", (.60, .50, .40, .30), .20, {"shares": 5}), ("MID 20/12, $5, 30 c", (.20, .12), .30, {"usd": 5.})):
        for m in modes:
            A = tab(m, pr, gap, **kw); G = collections.Counter(grp(a[4]) for a in A); print(f"\n== {name}, {m}")
            for g, _ in G.most_common(14): print(f"  {g:12s}", line([a for a in A if grp(a[4]) == g]))
            if "TOP" in name: print("  LIVE FILTER ", line([a for a in A if grp(a[4]) not in ("soccer+rest", "nhl", "nfl")]))
            else: print("  ALL         ", line(A))
