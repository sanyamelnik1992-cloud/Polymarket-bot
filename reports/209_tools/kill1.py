"""The cheap ladder (6 / 3 / 2 c, $10 / 8 / 6, side at >= 40 c, pulled under 28 c, no NBA) by what ONE goal can do to the side: every order of the second counted. S = the first order of a second, W = the later ones.
python kill1.py [sport=soccer]"""
import pickle, collections, sys, time, math, numpy as np
sys.path.insert(0, "/home/user/Polymarket-bot/reports/209_tools")
from sport_grp import grp
Z = pickle.load(open("slack.pkl", "rb")); USD = {.06: 10., .03: 8., .02: 6.}; SP = next((a.split("=")[1] for a in sys.argv if a.startswith("sport=")), "soccer+rest")
def kind(ty, s):
    t = ty or ""
    if "total" in t: return "under" if s == 1 else "over"
    if "both_teams" in t: return "btts no" if s == 1 else "btts yes"
    if "first_to_score" in t: return "first to score"
    if "exact" in t: return "exact yes" if s == 0 else "exact no"
    return "winner " + ("yes" if s == 0 else "no") if t in ("moneyline", "child_moneyline") else "spread" if "spread" in t or "handicap" in t else "other"
def buy(R_, both=True):
    done, out = {}, []
    for r in sorted(R_, key=lambda r: r[1]):
        p, t, got, pay, eid, sp, c, s, before, low, m, closed, ty = r
        if low < .28 - 1e-9 or done.get((c, s, p), -1e18) > t - 600 or (not both and m != "S"): continue
        done[c, s, p] = t; q = min(math.floor(USD[p] / p + 1e-9), got); out.append((t, eid, p, q * p, q * (pay - p), m, ty, s, c))
    return out
if __name__ == "__main__":
    X = [r for r in Z if grp(r[5]) == SP]; print(len(Z), len(X), time.strftime("%d %b", time.gmtime(min(r[1] for r in X))), "-", time.strftime("%d %b", time.gmtime(max(r[1] for r in X))))
    A = buy(X); days = len({int(r[1] // 86400) for r in X}); G = collections.defaultdict(list)
    for a in A: G[kind(a[6], a[7])].append(a)
    print(f"{days} days; a day: dollars -> profit, profit without the 5 best purchases, share in plus")
    for k, v in sorted(G.items(), key=lambda x: -sum(a[3] for a in x[1])):
        s = f"{k:15s}"
        for nm, f in (("S", lambda a: a[5] == "S"), ("W", lambda a: a[5] != "S")):
            u = [a for a in v if f(a)]
            if not u: s += f" | {nm} -"; continue
            e = collections.defaultdict(float)
            for a in u: e[a[1]] += a[4]
            z = np.array(list(e.values())); b = sorted((a[4] for a in u), reverse=True)
            s += f" | {nm} {len(u):4d} ${sum(a[3] for a in u) / days:5.1f} -> {sum(b) / days:+6.1f} w/o5 {sum(b[5:]) / days:+6.1f} {sum(x > 0 for x in b) / len(b):3.0%} t {z.sum() / math.sqrt((z ** 2).sum()):+.1f}"
        print(s)
