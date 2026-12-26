"""First-half markets by minute since the start (every order), and the sum of the rule for the choice of the cut. python late_soc3.py"""
import collections
from late_soc import X, play, line, DAYS
H1 = {"first_half_totals", "soccer_halftime_result", "both_teams_to_score_first_half", "soccer_first_half_team_totals"}
P = play(X, "same", {.60, .50, .40, .30}); F = play(X, "once", {.60, .50, .40, .30})
for a, b in [(0, 10), (10, 20), (20, 25), (25, 30), (30, 35), (35, 40), (40, 45), (45, 50), (50, 70), (70, 1e9)]:
    print(f"first half markets, minute {a}-{b if b < 1e8 else 0}: every {line([x for x in P if x[6] in H1 and a <= x[5] < b])} | first {line([x for x in F if x[6] in H1 and a <= x[5] < b])}")
for a, b in [(0, 30), (30, 50), (50, 70), (70, 80), (80, 85), (85, 90), (90, 95), (95, 100), (100, 105)]:
    print(f"whole game markets, minute {a}-{b}: every {line([x for x in P if x[6] not in H1 and a <= x[5] < b])} | first {line([x for x in F if x[6] not in H1 and a <= x[5] < b])}")
for u1 in (25, 30, 35, 40):
    for u2 in (80, 90, 100):
        r = lambda x: x[5] < (u1 if x[6] in H1 else u2)
        print(f"until {u1} / {u2}: every {line([x for x in P if r(x)])} | first {line([x for x in F if r(x)])}")
for p in (.60, .50, .40, .30):
    r = lambda x: x[5] < (35 if x[6] in H1 else 90)
    print(f"   35 / 90, {p:.2f}: every {line([x for x in play(X, 'same', {p}) if r(x)])}")
