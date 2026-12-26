"""Does a purchase that comes soon after a jump in ANOTHER market of the same game earn less? For each order that would fill our bids: the seconds since the last jump (>= 8 c against the last trade more than 2 s ago,
trades of the last ten minutes) in the other markets of the game. python jump.py -> jump.pkl"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, re
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
DS = [(.02, .40), (.03, .40), (.06, .40), (.12, .42), (.20, .50), (.30, .50), (.40, .60), (.50, .70), (.60, .80)]
def game(slug):
    m = re.match(r"^(.*?-\d{4}-\d\d-\d\d)", slug); return m.group(1) if m else slug
def load(events, files):
    I = {}
    for e in json.load(open(events)):
        sp = e[0].split("-")[0]
        if sp not in ("ufc", "boxing", "zuffa", "mlb", "nba") and sp in R.OUT: continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, sp, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, game(e[0]), m[8])
    return I
def work(events, files):
    I = load(events, files); J = collections.defaultdict(list); out = []; N = collections.defaultdict(list)
    for f in files:
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, sp, pay, eid, closed, vol, g, ty = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}; cum = np.cumsum(a[:, 4]) - a[:, 4]; tot = a[:, 4].sum()
            t, last = a[:, 0], a[:, 3]; i = np.searchsorted(t, t - 2, side="right") - 1; ok = (i >= 0) & (t >= st) & (t < st + 14 * 3600); ok[ok] &= t[ok] - t[i[ok]] < 600
            d = np.zeros(n); d[ok] = last[ok] - last[i[ok]]; k = np.flatnonzero(np.abs(d) >= .08)
            if len(k): J[g].append((c, t[k], np.abs(d[k])))
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < st + 14 * 3600)]
                if not len(h): continue
                tt = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]; bef = cum[h]
                for W, name in ((0, "same"), (None, "once")):
                    if W is None: ref = first
                    else:
                        ref = first.copy(); j = 0
                        for i_ in range(len(h)):
                            while tt[j] < tt[i_] - W: j += 1
                            if j < i_: ref[i_] = first[j:i_ + 1].max()
                    for p, lo in DS:
                        for i_ in np.flatnonzero((ref >= lo - 1e-9) & (ref <= .985) & (low <= p - .01 + 1e-9)):
                            P = L.get(int(h[i_]))
                            if first[i_] <= p - .01 + 1e-9: got = q[i_]
                            elif P is not None: x = P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float); got = float(P[x <= p - .01 + 1e-6, 1].sum())
                            else: got = q[i_] * .5
                            if got >= 1: N[g].append((name, p, float(tt[i_]), float(got), pay[s], eid, sp, c, s, float(ref[i_]), closed, float(bef[i_]) * (max(1., vol / tot) if tot else 1.), ty))
    for g, X in N.items():
        A = [(tj, c, dj) for c, T_, D_ in J.get(g, []) for tj, dj in zip(T_, D_)]; A.sort(); T_ = np.array([x[0] for x in A]); C_ = np.array([x[1] for x in A]); 
        for x in X:
            since = same = 1e9; k = np.searchsorted(T_, x[2], side="right") if len(T_) else 0
            for j in range(k - 1, -1, -1):          # the last jump in ANOTHER market in an earlier second; and whether one came in the same second
                if x[2] - T_[j] > 900: break
                if C_[j] == x[7]: continue
                if T_[j] == x[2]: same = 0; continue
                since = x[2] - T_[j]; break
            own = 1e9
            for j in range(k - 1, -1, -1):
                if x[2] - T_[j] > 900: break
                if C_[j] == x[7] and T_[j] < x[2]: own = x[2] - T_[j]; break
            out.append(x + (since, same, own, g))
    return out
def job(w): return work(f"games/{w}.json", sorted(glob.glob(f"games/{w}/orders/*.pkl")))
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: Z = [x for z in ex.map(job, WS) for x in z]
    pickle.dump(Z, open("jump.pkl", "wb")); print(len(Z))
