"""Finer: every order, soccer 60 - 30 c, by minute, by kind of market and by open / ending side. python late_soc2.py"""
import collections, numpy as np
from late_soc import X, play, line, DAYS
P = play(X, "same", {.60, .50, .40, .30}); F = play(X, "once", {.60, .50, .40, .30})
for a, b in [(0, 10), (10, 20), (20, 30), (30, 40), (40, 50), (50, 60), (60, 70), (70, 80), (80, 90), (90, 95), (95, 100), (100, 105), (105, 110)]:
    print(f"minute {a}-{b}: every {line([x for x in P if a <= x[5] < b])} | first {line([x for x in F if a <= x[5] < b])}")
ENDS = ("total", "to_score", "both_teams", "correct", "clean", "first")
print("kinds:", collections.Counter(x[6] for x in P).most_common(14))
for lim, nm in ((lambda m: m < 90, "before 90"), (lambda m: m >= 90, "after")):
    print("==", nm)
    for ty, _ in collections.Counter(x[6] for x in P).most_common(9):
        for s in (0, 1):
            Z = [x for x in P if x[6] == ty and x[7] == s and lim(x[5])]
            if len(Z) >= 15: print(f"   {str(ty):34s} side {s}: {line(Z)}")
