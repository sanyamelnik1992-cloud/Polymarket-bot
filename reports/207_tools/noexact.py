"""The upper ladder in soccer before the end game without markets on the exact score, and other cheap ways to shorten the list. python noexact.py"""
import collections, glob, math, pickle, numpy as np
S = {"autumn": (sorted(glob.glob("places/w*.pkl")), 109), "August": (["places/aug_soccer.pkl"], 28), "June-July": (["places/jun_soccer.pkl"], 63)}
CUT = {"all kinds": lambda x: True, "no exact score": lambda x: "exact" not in x[4], "no exact, corners, players": lambda x: "exact" not in x[4] and "corner" not in x[4] and "player" not in x[4] and "anytime" not in x[4],
       "no exact, only from 300 shares or first half": lambda x: "exact" not in x[4] and (x[6] >= 300 or x[5]), "winner, totals, first half": lambda x: x[4] in ("moneyline", "totals", "first_half_totals", "soccer_halftime_result", "both_teams_to_score_first_half"),
       "only exact score": lambda x: "exact" in x[4]}
for nm, (fs, days) in S.items():
    PL, B = [], []
    for f in fs: a, b = pickle.load(open(f, "rb")); PL += [x for x in a if x[2] == "soccer+rest"]; B += [x for x in b if x[2] == "soccer+rest" and x[7] == "top"]
    tp = sum(x[7] for x in PL); print(f"\n{nm}: {len(B)} purchases")
    for n2, f in CUT.items():
        b = [x for x in B if f(x)]; p = sum(x[7] for x in PL if f(x)) / tp; E, W = collections.defaultdict(float), collections.defaultdict(float)
        for x in b: E[x[11]] += x[10]; W[int(x[0] // 604800)] += x[10]
        e = np.array(list(E.values())); c, g = sum(x[9] for x in b), sum(x[10] for x in b); fi = [x for x in b if x[12]]
        print(f"   {n2:46s} places {p:4.0%} | every ${c / days:6.2f} -> {g / days:+6.2f} ({g / c:+4.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f} weeks {sum(v > 0 for v in W.values())}/{len(W)} | first {sum(x[10] for x in fi) / days:+6.2f} ({sum(x[10] for x in fi) / sum(x[9] for x in fi):+4.0%})")
