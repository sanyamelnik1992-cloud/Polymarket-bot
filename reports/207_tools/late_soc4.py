"""Which leagues are behind it, and the last checks before the code: by league, by volume so far, a gap of 30 c, the late orders by the price before. python late_soc4.py"""
import collections, pickle, json, numpy as np, math
import late_soc as L
from late_soc import X, line, DAYS, ST, TY
SP = {x[7]: x[6] for x in X}; SL = {}
H1 = {"first_half_totals", "soccer_halftime_result", "both_teams_to_score_first_half", "soccer_first_half_team_totals"}
PS = {.60, .50, .40, .30}
def play(X, mode, rungs, cap=1e5, sh=5, gap=0.):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol, bef, tot in X:
        if name != mode or p not in rungs or bef >= cap or ref < p + gap - 1e-9 or (t - ST[c]) / 60 >= (35 if TY[c] in H1 else 90): continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, ref, sp, bef)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, ref, sp, bef = I[t, c, s]; used = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(sh, d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; P.append((t, q * p, q * (pay - p), eid, p, (t - ST[c]) / 60, sp, bef, ref))
    return P
P = play(X, "same", PS); print("all", line(P)); C = collections.Counter(x[6] for x in P); print(C.most_common(60))
for a, b in ((0, 1e3), (1e3, 5e3), (5e3, 2e4), (2e4, 1e5)): print(f"volume so far {a:g}-{b:g}: {line([x for x in P if a <= x[7] < b])}")
print("up to a million:", line(play(X, "same", PS, cap=1e6)))
for g in (.20, .25, .30, .35): print(f"gap {g:.2f}: every {line(play(X, 'same', PS, gap=g))} | first {line(play(X, 'once', PS, gap=g))}")
for sh in (5, 10, 20, 40): print(f"{sh} shares: every {line(play(X, 'same', PS, sh=sh))} | first {line(play(X, 'once', PS, sh=sh))}")
