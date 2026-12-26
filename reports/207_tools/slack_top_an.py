"""slack_top.pkl by how far the price of the side had sunk under the line p + gap before the order (m_): what would bids earn that stay there? One purchase a rung and side at a time, held to the result; 5 shares for 30 - 60 c, $5 for 12 and 20 c;
soccer only until 90 minutes (first-half markets 35) for the upper ladder. python slack_top_an.py [FILE] [DAYS]"""
import sys, pickle, collections, math, numpy as np
f = sys.argv[1] if len(sys.argv) > 1 else "slack_top.pkl"; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 109
sys.path[:0] = ["/tmp/claude-0/s/591621585521/scratchpad/play_rec"]
from sport_grp import grp
DS = {.12: .42, .20: .50, .30: .50, .40: .60, .50: .70, .60: .80}; HALF = ("first-half", "halftime", "1h-")
NOMID = set("totals first_half_totals second_half_totals both_teams_to_score both_teams_to_score_first_half both_teams_to_score_second_half soccer_first_to_score soccer_exact_score soccer_first_half_exact_score soccer_team_totals soccer_first_half_team_totals soccer_second_half_team_totals".split())
X = pickle.load(open(f, "rb")); BANDS = [(-1, .021), (.021, .06), (.06, .10), (.10, .15), (.15, .20)]
def play(Z, slack0, slack1, mode):
    """the purchases of a ladder with slack1 that a ladder with slack0 does not have (the lowest price before between line - slack1 and line - slack0)"""
    busy, P = {}, []
    for p, t, got, pay, eid, sp, c, s, before, m, k, closed, ty, minute, vol in Z:
        d = DS[p] - m
        if not (slack0 - 1e-9 < d <= slack1 + 1e-9) or (mode == "S" and k != "S") or busy.get((c, s, p), 0) > t: continue
        q = min(5 if p >= .3 else math.floor(5 / p + 1e-9), got)
        if q < 1: continue
        busy[c, s, p] = closed; P.append((t, q * p, q * (pay - p), eid))
    return P
def line(P):
    if len(P) < 5: return f"{len(P):4d}                                    "
    E = collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]
    e = np.array(list(E.values())); c, g = sum(x[1] for x in P), sum(x[2] for x in P); return f"{len(P):5d} ${c / DAYS:6.2f} -> {g / DAYS:+6.2f} ({g / c:+5.0%}, t {e.sum() / math.sqrt((e ** 2).sum()):+4.1f})"
if __name__ == "__main__":
    X.sort(key=lambda x: x[1]); print(len(X), "rows")
    for lad, ps in (("top", (.30, .40, .50, .60)), ("mid", (.12, .20))):
        for fam in ("soccer", "esports", "rest"):
            Z = []
            for x in X:
                if x[0] not in ps or x[14] >= 1e5: continue
                g = grp(x[5]).replace("soccer+rest", "soccer"); g = g if g in ("soccer", "esports") else "rest"
                if g != fam: continue
                if lad == "top" and fam == "soccer" and x[13] >= (35 if any(h in x[6] for h in HALF) or "half" in str(x[12]) and "second" not in str(x[12]) else 90): continue
                if lad == "mid" and x[12] in NOMID: continue
                Z.append(x)
            print(f"== {lad} {fam}: {len(Z)} rows")
            for a, b in BANDS: print(f"   price had sunk {max(a, 0):.2f}-{b:.2f} under the line | S {line(play(Z, a, b, 'S'))} | every order {line(play(Z, a, b, 'SW'))}")
