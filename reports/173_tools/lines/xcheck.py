"""The paper bot's code (pmbot/hoops.py: lines_of + line_chances + line_lead) against the study's chances on real states of the season 2026-27."""
import sys, json, importlib.util, random
import numpy as np
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/hoops_wt")
from pmbot import hoops as H
sys.argv = ["evl.py", "27"]; sp = importlib.util.spec_from_file_location("evl", "evl.py"); ev = importlib.util.module_from_spec(sp); sp.loader.exec_module(ev)
C = ev.chances(60.); M = H.LineModel("/tmp/claude-0/s/591621585521/scratchpad/hoops_wt/config/hoops_lines.npz"); lg = H.League("cbb", 10470, "x"); r = random.Random(3); d = []; res = 0; n = 0
for i in r.sample(sorted(C), 700):
    s, kind, day, evn, win, hs, line, st, P, t, side, px, sz, vol, who = ev.Q[i]; m = ev.mk[s]; g = {"outs": m[11]}; home0 = ev.G[m[0]][1]; home = 0 if home0 else 1
    leg = H.lines_of({"markets": [{"sportsMarketType": m[4], "question": m[12], "outcomes": json.dumps(m[6]), "clobTokenIds": '["1","2"]', "conditionId": m[8], "line": m[5]}]}, g)
    assert len(leg) == 1, (m[12], m[6], m[11]); leg = leg[0]; n += 1
    e = ev.ES[ev.G[m[0]][0]]; res += (0 if H.line_lead(leg, home, e["hs"], e["as_"]) > 0 else 1) == win
    for z in r.sample(range(len(t)), min(3, len(t))):
        j = np.searchsorted(P[:, 0], t[z] - 60, side="right") - 1
        if j < 0: continue
        per, clock = int(P[j, 4]), float(P[j, 5]); left = H.seconds_left(lg, per, clock); lo, hi = H.line_chances(M, [leg], home, P[j, 2], P[j, 3], left, int(per > 2), (st,), H.elapsed(lg, per, left))[leg["cid"]]
        p = lo if side[z] == 0 else 1 - hi; d.append((abs(p - C[i][z]), kind, per, s, p, C[i][z]))
d.sort(reverse=True); print(n, "markets,", len(d), "states; largest differences", [(round(x[0], 6), *x[1:4]) for x in d[:4]]); print("final result agrees with the exchange's in", res, "of", n)
