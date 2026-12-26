"""How far does soccer before the end game scale: income a day by dollars a rung, each rung for itself, first orders and every order. python scale_soc.py"""
import collections, math, numpy as np
from late_soc import X, ST, TY, line, DAYS
H1 = {"first_half_totals", "soccer_halftime_result", "both_teams_to_score_first_half", "soccer_first_half_team_totals"}
B = [x for x in X if (x[2] - ST[x[7]]) / 60 < (35 if TY[x[7]] in H1 else 90)]; Z = [x for x in X if not (x[2] - ST[x[7]]) / 60 < (35 if TY[x[7]] in H1 else 90)]
def play(X, mode, rungs, cap=1e5):
    """rungs: price -> dollars"""
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol, bef, tot in X:
        if name != mode or p not in rungs or bef >= cap: continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, ref, sp)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, ref, sp = I[t, c, s]; used = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; P.append((t, q * p, q * (pay - p), eid, p, 0, 0, s))
    return P
def tot(P): return f"${sum(x[1] for x in P) / DAYS:6.1f} -> {sum(x[2] for x in P) / DAYS:+6.1f}"
if __name__ == "__main__":
    U = (2.5, 5, 10, 20, 40, 80)
    for nm, Y in (("BEFORE the end game", B), ("the end game", Z)):
        print("==", nm, "| dollars a rung:", U)
        for p in (.60, .50, .40, .30, .20, .12, .06, .03, .02):
            print(f"  {p:.2f} first " + " | ".join(tot(play(Y, 'once', {p: u})) for u in U) + f"\n       every " + " | ".join(tot(play(Y, 'same', {p: u})) for u in U))
    for u in U:
        R = {p: u for p in (.60, .50, .40, .30, .20, .12, .06, .03)}; print(f"all eight rungs ${u}: first {line(play(B, 'once', R))} | every {line(play(B, 'same', R))}")
