"""The upper ladder with soccer before the end game inside its own limits ($25 at once, stop -$15): how often it ends by bad luck and what it brings in a fortnight. python top_stop.py"""
import random, collections, math, pickle, numpy as np
import late_soc as L
from late_soc import ST, TY
from top2 import grp
H1 = {"first_half_totals", "soccer_halftime_result", "both_teams_to_score_first_half", "soccer_first_half_team_totals"}
A_ = [x for x in pickle.load(open("capv.pkl", "rb")) if x[7] in ST and x[0] in ("same", "once") and x[6] not in ("ufc", "mma", "boxing", "mlb", "nba", "nhl", "nfl")]
RU = {.60, .50, .40, .30}
def play(mode, soccer, sh=5):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, sp, c, s, ref, closed, vol, bef, tot in A_:
        if name != mode or p not in RU or bef >= 1e5: continue
        if grp(sp) == "soccer+rest":
            m = (t - ST[c]) / 60
            if soccer == "off" or (soccer == "cut" and m >= (35 if TY[c] in H1 else 90)): continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, ref, sp)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, ref, sp = I[t, c, s]; used = 0.; cost = got = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(sh, d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; cost += q * p; got += q * (pay - p)
        if used: P.append((t, cost, got, eid, sp, closed))
    return P
def life(A, t0, share, keep, stop, cap, rnd, days):
    real, open_, n = 0., [], 0
    for t, c, g, eid, sp, closed in A:
        if t < t0: continue
        if t > t0 + days * 86400: break
        if rnd.random() > share: continue
        for z in [z for z in open_ if z[0] <= t]: open_.remove(z); real += z[2]
        if real <= -stop: return real + sum(z[2] for z in open_), n, True
        if sum(z[1] for z in open_) + c > cap: continue
        open_.append((min(closed, t + 6 * 3600), c, g * keep if g > 0 else g)); n += 1
    real += sum(z[2] for z in open_); return real, n, real <= -stop
if __name__ == "__main__":
    for soccer in ("off", "cut", "all"):
        for mode in ("same", "once"):
            A = play(mode, soccer); T = [A[0][0] + d * 86400 for d in range(0, 92, 2)]; r = []
            for share, keep in ((1., 1.), (.6, .7), (.3, .5)):
                rnd = random.Random(5); V = [life(A, t, share, keep, 15., 25., rnd, 14) for t in T for _ in range(8)]; F = [life(A, t, share, keep, 1e9, 1e9, rnd, 14) for t in T for _ in range(4)]
                r.append(f"caught {share:.0%} x{keep:g}: {np.mean([v[2] for v in V]):3.0%} end at -15, {np.mean([v[0] for v in V]):+6.0f} (no limits {np.mean([v[0] for v in F]):+5.0f}), {np.mean([v[1] for v in V]):4.0f} bids")
            print(f"soccer {soccer:4s} {'every' if mode == 'same' else 'first'}: " + " | ".join(r))
