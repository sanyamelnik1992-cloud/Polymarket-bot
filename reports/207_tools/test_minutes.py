"""The registered test of RULE_MINUTES.md. python jun/test_minutes.py aug | jun"""
import sys; sys.path[:0] = [".", "soc", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import json, pickle, collections, math, numpy as np
import rule as R
from top2 import grp
from common import ts
H1 = {"first_half_totals", "soccer_halftime_result", "both_teams_to_score_first_half", "soccer_first_half_team_totals"}
def play(X, mode, ps, cap=1e5, sh=5, usd=0.):
    G = collections.defaultdict(dict); I = {}
    for name, p, t, got, pay, eid, c, s, closed, bef, ty in X:
        if name != mode or p not in ps or bef >= cap or pay not in (0., 1., .5): continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed, ty)
    busy, P = {}, []
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed, ty = I[t, c, s]; used = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(usd / p + 1e-9)) if usd else sh, d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; P.append((t, q * p, q * (pay - p), eid, p, (t - ST[c]) / 60, ty, s))
    return P
def line(P, days, A0):
    if len(P) < 3: return f"{len(P)}"
    E, W, D = (collections.defaultdict(float) for _ in range(3))
    for x in P: E[x[3]] += x[2]; W[int((x[0] - A0) // 604800)] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values())); c, g = sum(x[1] for x in P), sum(x[2] for x in P); top = sum(sorted((x[2] for x in P), reverse=True)[:5])
    return f"{len(P):4d} bids ${c / days:6.2f} -> {g / days:+6.2f} a day ({g / c:+4.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.2f} weeks {sum(v > 0 for v in W.values())}/{len(W)} no best five {(g - top) / days:+6.2f} worst day {min(D.values()):+.1f}"
if __name__ == "__main__":
    w = sys.argv[1]; ST = {}
    if w == "aug": A0, A1, EV = ts("2026-08-03T00:00:00Z"), ts("2026-08-31T00:00:00Z"), "soc/ev.json"; X = pickle.load(open("soc/x3040.pkl", "rb"))
    else: A0, A1, EV = ts("2026-06-01T00:00:00Z"), ts("2026-08-03T00:00:00Z"), "jun/evs_soccer.json"; X, SP = pickle.load(open("jun/x.pkl", "rb"))
    days = (A1 - A0) / 86400
    for e in json.load(open(EV)):
        sp = e[0].split("-")[0]
        if grp(sp) != "soccer+rest" or sp in ("ufc", "mma", "boxing", "mlb"): continue
        for m in e[5]:
            s = R.start(e, m)
            if s: ST[m[0]] = s
    X = [x for x in X if x[6] in ST and A0 <= x[2] < A1]; print(w, len(X), "rows,", len(ST), "markets,", days, "days"); PS = {.60, .50, .40, .30}
    before = lambda x: x[5] < (35 if x[6] in H1 else 90)
    P, F = play(X, "same", PS), play(X, "once", PS); L = lambda Z: line(Z, days, A0)
    print("THE TEST: before the end game, every order", L([x for x in P if before(x)])); print("          the same, first orders only     ", L([x for x in F if before(x)]))
    print("after the cut: every order                ", L([x for x in P if not before(x)])); print("               first orders only          ", L([x for x in F if not before(x)]))
    for p in sorted(PS, reverse=True): print(f"   {p:.2f}: every {L([x for x in play(X, 'same', {p}) if before(x)])}")
    for nm, r in (("first half markets", lambda x: x[6] in H1), ("whole game markets", lambda x: x[6] not in H1)): print("  ", nm, L([x for x in P if before(x) and r(x)]))
    for n, u in (("$5 a rung", 5.), ("$10 a rung", 10.)): print("  ", n, "every", L([x for x in play(X, "same", PS, usd=u) if before(x)]))
