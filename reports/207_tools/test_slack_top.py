"""The registered test of RULE_SLACK_TOP.md. python test_slack_top.py"""
import sys; sys.path[:0] = [".", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools", "/tmp/claude-0/s/591621585521/scratchpad/play_rec"]
import glob, collections, math, pickle, numpy as np
from concurrent.futures import ProcessPoolExecutor
import slack_top
from sport_grp import grp
from common import ts
DS = dict(slack_top.DS); HALF = ("first-half", "halftime", "1h-")
NOMID = set("totals first_half_totals second_half_totals both_teams_to_score both_teams_to_score_first_half both_teams_to_score_second_half soccer_first_to_score soccer_exact_score soccer_first_half_exact_score soccer_team_totals soccer_first_half_team_totals soccer_second_half_team_totals".split())
SETS = {"June - July": (ts("2026-06-01T00:00:00Z"), ts("2026-08-03T00:00:00Z"), (("jun/evs_soccer.json", "jun/soccer/orders"), ("jun/evs_esports.json", "jun/esports/orders"))),
        "August": (ts("2026-08-03T00:00:00Z"), ts("2026-08-31T00:00:00Z"), (("soc/ev_small.json", "soc/orders"), ("soc/ev_big.json", "soc/big/orders"), ("esp/ev_small.json", "esp/orders")))}
def rows(X, lad, fam):
    for x in X:
        g = grp(x[5]).replace("soccer+rest", "soccer"); g = g if g in ("soccer", "esports") else "rest"
        if x[0] not in ((.30, .40, .50, .60) if lad == "top" else (.12, .20)) or x[14] >= 1e5 or fam not in (g, "both"): continue
        half = any(h in x[6] for h in HALF) or "half" in str(x[12]) and "second" not in str(x[12])
        if lad == "top" and g == "soccer" and x[13] >= (35 if half else 90) or lad == "mid" and x[12] in NOMID: continue
        yield x
def play(Z, a, b, mode):
    busy, P = {}, []
    for p, t, got, pay, eid, sp, c, s, before, m, k, closed, ty, minute, vol in Z:
        d = DS[p] - m
        if not (a - 1e-9 < d <= b + 1e-9) or (mode == "S" and k != "S") or busy.get((c, s, p), 0) > t: continue
        q = min(5 if p >= .3 else math.floor(5 / p + 1e-9), got)
        if q >= 1: busy[c, s, p] = closed; P.append((t, q * p, q * (pay - p), eid))
    return P
def line(P, A0, D):
    if len(P) < 5: return f"{len(P)}"
    E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; W[int((x[0] - A0) // 604800)] += x[2]
    e = np.array(list(E.values())); c, g = sum(x[1] for x in P), sum(x[2] for x in P); return f"{len(P):4d} ${c / D:6.2f} -> {g / D:+6.2f} ({g / c:+5.0%}, t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f}, weeks {sum(v > 0 for v in W.values())}/{len(W)}, without the best {(g - max(x[2] for x in P)) / D:+.2f})"
if __name__ == "__main__":
    for nm, (A0, A1, S) in SETS.items():
        J = [(ev, sorted(glob.glob(d + "/*.pkl"))[k::4]) for ev, d in S for k in range(4)]
        with ProcessPoolExecutor(3) as ex: X = [x for z in ex.map(slack_top.job, J) for x in z]
        X = sorted((x for x in X if A0 <= x[1] < A1 and x[3] in (0., 1., .5)), key=lambda x: x[1]); D = (A1 - A0) / 86400; print(f"=== {nm}: {len(X)} rows, {D:.0f} days", flush=True)
        for lad in ("top", "mid"):
            for fam in ("both", "soccer", "esports"):
                Z = list(rows(X, lad, fam)); print(f" {lad} {fam:8s}"); 
                for w, a, b in (("now (2 cents)", -1, .021), ("ADDED 2 - 6 cents", .021, .06), ("6 - 10 cents", .06, .10)): print(f"     {w:18s} S {line(play(Z, a, b, 'S'), A0, D)}\n     {'':18s} every order {line(play(Z, a, b, 'SW'), A0, D)}")
