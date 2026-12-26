"""Soccer only since 14 Dec with the limits of the live bots: what a test would have made if it caught a part of the falls. python path.py (needs slack.pkl of slack.py and rungs_all.pkl of rungs_all.py)
Money at risk is held for two hours; the test ends when the closed result falls under the stop. A caught later sale (W) costs like the caught falls (S) do."""
import calendar, collections, math, pickle, random, sys
NOT = {"cs2","lol","dota2","val","atp","wta","itf","utr","nhl","nfl","cfb","cbb","ncaab","cwbb","wnba","khl","shl"}
USD = {.02: 6., .03: 8., .06: 10., .12: 5., .20: 5., .30: 1.5, .40: 2., .50: 2.5, .60: 3.}
SKIP = {"totals", "both_teams_to_score", "soccer_first_to_score", "soccer_exact_score", "soccer_team_totals"}
BOTS = {"cheap": ((.02, .03, .06), 60., 30.), "middle": ((.12, .20), 40., 15.), "upper": ((.30, .40, .50, .60), 25., 15.)}
T14 = calendar.timegm((2026, 12, 14, 0, 0, 0)); Z = [z for z in pickle.load(open("slack.pkl", "rb")) if z[8] >= .28 - 1e-9] + pickle.load(open("rungs_all.pkl", "rb"))
Z = sorted((z for z in Z if z[1] >= (T14 if "all" not in sys.argv else 0) and z[5] not in NOT and not z[5].startswith("bk")), key=lambda z: z[1])
random.seed(1); DAYS = (Z[-1][1] - Z[0][1]) / 86400
def run(rungs, room, stop, cs, cw, half, kinds):
    ev = {}; open_, tot, low, end = [], 0., 0., False                      # one draw a fall: all its rungs are caught or none
    for p, t, got, pay, eid, sp, c, s, bef, mn, k, closed, ty in Z:
        if p not in rungs or kinds and str(ty) in SKIP: continue
        key = (c, s, int(t), k)
        if key not in ev: ev[key] = random.random() < (cs if k == "S" else cw)
        if not ev[key]: continue
        while open_ and open_[0][0] <= t:
            x = open_.pop(0); tot += x[2]; low = min(low, tot)
            if tot <= -stop: return tot, low, True
        n = min(max(5, math.floor(USD[p] / p + 1e-9)), got)
        if n * p > room - sum(x[1] for x in open_): continue
        w = n * (pay - p); open_.append((t + 7200, n * p, w * half if w > 0 else w)); open_.sort()
    for x in open_: tot += x[2]; low = min(low, tot)
    return tot, low, tot <= -stop
for name, (rungs, room, stop) in BOTS.items():
    for cs, cw, half in ((1, .2, 1), (.3, .06, 1), (.3, .06, .5), (.3, .15, .5)):
        R = sorted(run(rungs, room, stop, cs, cw, half, name == "middle") for _ in range(400 if cs < 1 else 1)); m = len(R)
        print(f"{name:6s} catches {cs:.0%} of the falls and {cw:.0%} of the later sales, {half:.0%} of a gain arrives: {DAYS:.0f} days median {R[m // 2][0]:+7.0f} $ (10 % worst {R[m // 10][0]:+6.0f}, 10 % best {R[m * 9 // 10][0]:+6.0f}); ends at the stop {sum(r[2] for r in R) / m:4.0%}")
