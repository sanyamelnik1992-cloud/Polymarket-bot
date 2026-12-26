"""All rungs of all three ladders in one table: every public order that fell at least 20 cents under a side from 40 c, with what it sold under each price of the grid. python joint.py EVENTS.json ORDERS_GLOB OUT.pkl [from to]"""
import sys; sys.path[:0] = [".", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
from top2 import grp
PR = (.60, .55, .50, .45, .40, .35, .30, .25, .20, .17, .15, .12, .10, .08, .06, .03, .02); H1 = {"first_half_totals", "soccer_halftime_result", "both_teams_to_score_first_half", "soccer_first_half_team_totals", "first_half_spreads"}
OUT = {"ufc", "boxing", "zuffa", "mlb", "mma", "nba"}
def job(a_):
    ev, files = a_; I = {}
    for e in json.load(open(ev)):
        sp = e[0].split("-")[0]
        if sp in OUT: continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[8], grp(sp))
    out = []
    for f in files:
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, pay, eid, closed, vol, ty, g = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k_)]): v for k_, v in lv.items()}
            cum = np.concatenate([[0], np.cumsum(a[:, 4])[:-1]]); tot = float(a[:, 4].sum())
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < st + 14 * 3600)]
                if not len(h): continue
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]; bef = cum[h]; ref = first.copy(); j = 0
                for i in range(len(h)):
                    while t[j] < t[i]: j += 1
                    if j < i: ref[i] = first[j:i + 1].max()
                for i in np.flatnonzero((ref >= .40 - 1e-9) & (ref <= .985) & (low <= ref - .21 + 1e-9)):
                    P = L.get(int(h[i])); x = None if P is None else (P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float)); G = []
                    for p in PR:
                        if low[i] > p - .01 + 1e-9: G.append(0.); continue
                        G.append(float(q[i]) if first[i] <= p - .01 + 1e-9 else float(P[x <= p - .01 + 1e-6, 1].sum()) if x is not None else float(q[i]) * .5)
                    if max(G) >= 1: out.append((float(t[i]), c, s, g, (float(t[i]) - st) / 60, ty in H1, float(ref[i]), float(first[i]), closed, float(bef[i]) * (max(1., vol / tot) if tot else 1.), pay[s], eid, tuple(G)))
    return out
if __name__ == "__main__":
    ev, fs, dst = sys.argv[1:4]; F = sorted(glob.glob(fs))
    with ProcessPoolExecutor(3) as ex: Z = [x for z in ex.map(job, [(ev, F[i::6]) for i in range(6)]) for x in z]
    pickle.dump(sorted(Z, key=lambda x: x[0]), open(dst, "wb")); print(dst, len(Z), "rows")
