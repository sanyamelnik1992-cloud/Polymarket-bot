"""The live upper ladder (60 - 30 c, 5 shares) in the sports where it runs, by minutes since the start: every order and first orders. python late_oth.py"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import json, pickle, collections, math, numpy as np
import rule as R
from top2 import grp
import late_soc as L
WS = L.WS; ST, TY = L.ST, L.TY
A = [x for x in pickle.load(open("capv.pkl", "rb")) if x[7] in ST and x[0] in ("same", "once") and x[6] not in ("ufc", "mma", "boxing", "mlb", "nba")]
print(collections.Counter(grp(x[6]) for x in A).most_common(12))
RU = {.60, .50, .40, .30}
for g in ("esports", "tennis", "basketball", "cbb", "cricket", "nhl", "nfl", "cfb", "hockey"):
    Y = [x for x in A if grp(x[6]) == g]
    if len(Y) < 60: continue
    P, F = L.play(Y, "same", RU), L.play(Y, "once", RU); print(f"== {g}: every {L.line(P)} | first {L.line(F)}")
    for a, b in [(0, 30), (30, 60), (60, 90), (90, 105), (105, 120), (120, 150), (150, 180), (180, 1e9)]:
        Z = [x for x in P if a <= x[5] < b]
        if len(Z) >= 15: print(f"   minute {a}-{b if b < 1e8 else 0:g}: every {L.line(Z)} | first {L.line([x for x in F if a <= x[5] < b])}")
