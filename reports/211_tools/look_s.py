"""The sweeps (class S) of soccer since 14 Dec in public trades, one line an order: what happened to the price afterwards. python look_s.py WEEKS from to [n]"""
import sys, json, glob, pickle, collections, time, calendar
import numpy as np
import os; sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", d) for d in ("193_tools", "191_tools")]
import slack as K, rule as R
from common import ts
NOT = {"cs2","lol","dota2","val","atp","wta","itf","nhl","nfl","cfb","cbb","ncaab","cwbb","wnba","khl","ufc","mma","boxing","mlb","nba"}
LINE = {.02: .28, .03: .28, .06: .28, .12: .40, .20: .48, .30: .48, .40: .58, .50: .68, .60: .78}
def sweeps(weeks, a0, z0, other=False):
    out = []
    for w in weeks:
        I = {}
        for e in json.load(open(f"games/{w}.json")):
            sp = e[0].split("-")[0]
            if (sp in NOT or sp.startswith("bk")) != other: continue
            for m in e[5]:
                s = R.start(e, m)
                if s and m[8] != "tennis_completed_match" and (m[5] or 0) < 1e6 and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, m[1], [float(x) for x in m[4]], e[1], m[8], m[5])
        for f in sorted(glob.glob(f"games/{w}/orders/*.pkl")):
            for c, (z, lv) in pickle.load(open(f, "rb")).items():
                if c not in I: continue
                st, slug, pay, eid, ty, vol = I[c]; a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]
                for i in range(len(a)):
                    t, up, first, worst, q = a[i]
                    if not (a0 <= t < z0 and st <= t < st + 14 * 3600): continue
                    s = 0 if not up else 1; hi, lo = (first, worst) if s == 0 else (1 - first, 1 - worst)
                    r = [p for p in LINE if hi >= LINE[p] - 1e-9 and lo <= p - .01 + 1e-9]
                    if not r: continue
                    side = lambda k: a[k, 2] if s == 0 else 1 - a[k, 2]
                    j = [side(k) for k in range(i + 1, len(a)) if t < a[k, 0] <= t + 45]; j5 = [side(k) for k in range(i + 1, len(a)) if t + 240 < a[k, 0] <= t + 420]; b = [side(k) for k in range(max(0, i - 6), i) if a[k, 0] >= t - 120]
                    same = [round(float(side(k)), 2) for k in range(len(a)) if a[k, 0] == t and k != i][:4]
                    out.append((t, slug, s, round(float(hi), 2), round(float(lo), 2), float(q), pay[s], r, round(float(np.median(j)), 2) if j else None, round(float(np.median(j5)), 2) if j5 else None, (t - st) / 60, ty, vol, eid, [round(float(x), 2) for x in b][-3:], same))
    return sorted(out)
if __name__ == "__main__":
    d = lambda x: calendar.timegm(time.strptime("2026-" + x, "%Y-%m-%d")); Y = sweeps(sys.argv[1].split(","), d(sys.argv[2]), d(sys.argv[3]))
    print(len(Y), "orders in", len({y[13] for y in Y}), "games, won", sum(y[6] > .5 for y in Y)); n = int(sys.argv[4]) if len(sys.argv) > 4 else 30
    for y in Y[:: max(1, len(Y) // n)]: print(time.strftime("%d %H:%M:%S", time.gmtime(y[0])), f"{y[1][-44:]:44s} s{y[2]} before {y[14]} {y[3]:.2f}->{y[4]:.2f} {y[5]:6.0f} sh | same second {y[15]} | 45 s later {y[8]} 5 min {y[9]} | {'WON ' if y[6] > .5 else 'lost'} | min {y[10]:.0f}")
