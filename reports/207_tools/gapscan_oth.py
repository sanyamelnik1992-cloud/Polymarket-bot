"""Soccer before the end game: every price 10 - 85 c and every distance 6 - 40 c under the best bid; first orders and every order. python gapscan.py -> gapscan_oth.pkl"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, os, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
from top2 import grp
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
PR = [round(.05 * k, 2) for k in range(2, 18)]; H1 = {"first_half_totals", "soccer_halftime_result", "both_teams_to_score_first_half", "soccer_first_half_team_totals"}
def want(sp): return sp not in ("ufc", "boxing", "zuffa", "mlb", "mma", "nba", "nhl", "nfl") and grp(sp) != "soccer+rest"
def job(w):
    I = {}
    for e in json.load(open(f"games/{w}.json")):
        sp = e[0].split("-")[0]
        if not want(sp): continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[8], sp)
    out = []
    for f in glob.glob(f"games/{w}/orders/*.pkl"):
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, pay, eid, closed, vol, ty, sp = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}
            cum = np.concatenate([[0], np.cumsum(a[:, 4])[:-1]]); tot = float(a[:, 4].sum()); end = st + 14 * 3600
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < end)]
                if not len(h): continue
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]; bef = cum[h]; ref = first.copy(); j = 0
                for i in range(len(h)):
                    while t[j] < t[i]: j += 1
                    if j < i: ref[i] = first[j:i + 1].max()
                for i in np.flatnonzero((ref >= .16 - 1e-9) & (ref <= .985) & (low <= ref - .07 + 1e-9)):
                    P = L.get(int(h[i])); x = None if P is None else (P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float))
                    for p in PR:
                        if p > ref[i] - .06 + 1e-9: break
                        if low[i] > p - .01 + 1e-9: continue
                        if first[i] <= p - .01 + 1e-9: got = q[i]
                        elif x is not None: got = float(P[x <= p - .01 + 1e-6, 1].sum())
                        else: got = q[i] * .5
                        if got >= 1: out.append((p, float(t[i]), float(got), pay[s], eid, c, s, float(ref[i]), float(first[i]), closed, float(bef[i]) * (max(1., vol / tot) if tot else 1.), w, sp))
    return out
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex: Z = [x for z in ex.map(job, WS) for x in z]
    pickle.dump(Z, open("gapscan_oth.pkl", "wb")); print(len(Z))
