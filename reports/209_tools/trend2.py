"""The rules that are live now, first orders only, by fortnight: python trend2.py"""
import sys; import os; _R = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path[:0] = [os.path.join(_R, "193_tools"), os.path.join(_R, "191_tools")]
import collections, json, math, time, numpy as np
from concurrent.futures import ProcessPoolExecutor
import rule as R
from again import WS, LAD
SKIP = set("tennis_completed_match totals first_half_totals second_half_totals both_teams_to_score both_teams_to_score_first_half both_teams_to_score_second_half soccer_first_to_score soccer_exact_score soccer_first_half_exact_score soccer_team_totals soccer_first_half_team_totals soccer_second_half_team_totals".split())
ES = {"cs2", "dota2", "val", "lol", "valorant", "mlbb", "r6", "cod", "ow", "sc2", "rl"}
def job(a):
    w, nm = a; I = {m[0]: (m[8], m[5] or 0, e[0].split("-")[0]) for e in json.load(open(f"games/w{w}.json")) for m in e[5]}; X = R.load("games", f"gb_w{w}", f"w{w}"); rungs, gap, lo, vmax = LAD[nm]; out = []; done = set()
    for x, sp, slug in sorted(X, key=lambda y: y[0][3]):
        eid, cid, s, t, top, ref, lv, D, late, lastbid, pay, closed, last, rate, fam, _, tick = x; r = round(ref[1], 4); ty, vol, _s = I.get(cid, ("", 0, ""))
        if r > .985 or r < lo - 1e-9 or sp == "nba" or vol >= (1e6 if nm == "cheap" else 1e5): continue
        if nm == "mid" and ty in SKIP: continue
        if nm == "top" and (sp in ("nhl", "nfl") or fam == "soccer" or not (sp in ES or sp in ("itf", "atp", "wta", "utr", "cbb", "cwbb", "cfb", "cricket"))): continue
        used = 0.
        for p, S in rungs:
            if r < p + gap - 1e-9 or (cid, s, p) in done: continue
            q = min(max(5, math.floor(S / p + 1e-9)), sum(n_ for y, n_ in lv if y <= p - tick + 1e-6) - used)
            if q < 1: continue
            used += q; done.add((cid, s, p)); left = q
            for zz, m in D.get(r, ()):
                if zz > t + 72 * 3600 or left <= 1e-9: break
                left -= min(left, m)
            v = pay if closed and closed <= t + 72 * 3600 and pay is not None else late if late is not None else lastbid
            out.append((t, q * p, (q - left) * r + left * v - q * p, eid, sp))
    return nm, out
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex: Z = list(ex.map(job, [(w, nm) for nm in LAD for w in WS]))
    for nm in LAD:
        W = collections.defaultdict(lambda: [set(), 0, 0., 0.])
        for n, o in Z:
            if n == nm:
                for x in o: k = int((x[0] - 1787443200) // (14 * 86400)); w = W[k]; w[0].add(int(x[0] // 86400)); w[1] += 1; w[2] += x[1]; w[3] += x[2]
        print(nm, " | ".join(f"{time.strftime('%d %b', time.gmtime(1787443200 + k * 14 * 86400))}: {w[1] / len(w[0]):.0f}/d ${w[2] / len(w[0]):.0f} {w[3] / len(w[0]):+.0f}" for k, w in sorted(W.items())))
        L = [x for n, o in Z if n == nm for x in o if x[0] >= 1787443200 + 8 * 14 * 86400]; big = sorted((x[2] for x in L), reverse=True)
        print("     since 13 Dec:", len(L), "rungs, in plus", f"{np.mean([x[2] > 0 for x in L]):.0%}", "sum", round(sum(big)), "without the 3 best", round(sum(big[3:])), "by sport", dict(collections.Counter(x[4] for x in L).most_common(6)))
