"""The sale of "Верхние" (an offer a cent under the other sellers from the third second on, never under 30 % of the old price) against holding to the result, soccer before the end game.
python soc_exit.py autumn | aug | jun"""
import sys; sys.path[:0] = [".", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, numpy as np
from concurrent.futures import ProcessPoolExecutor
import rule as R
from common import ts
from top2 import grp
RU = (.60, .50, .40, .30); H1 = {"first_half_totals", "soccer_halftime_result", "both_teams_to_score_first_half", "soccer_first_half_team_totals"}; FLOORS = (.30, .50, .70)
def job(a_):
    ev, files, lo, hi = a_; I = {}
    for e in json.load(open(ev)):
        sp = e[0].split("-")[0]
        if grp(sp) != "soccer+rest" or sp in ("ufc", "boxing", "zuffa", "mlb", "mma"): continue
        for m in e[5]:
            s = R.start(e, m)
            if s and lo <= s < hi and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[8])
    out = []
    for f in files:
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, pay, eid, closed, vol, ty = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k_)]): v for k_, v in lv.items()}
            cum = np.concatenate([[0], np.cumsum(a[:, 4])[:-1]]); tot = float(a[:, 4].sum()); f_ = max(1., vol / tot) if tot else 1.
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); u = np.flatnonzero((a[:, 1] < .5) != (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < st + 14 * 3600)]
                if not len(h): continue
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]; ref = first.copy(); j = 0
                ut = a[u, 0]; up = a[u, 2] if s == 0 else np.round(1 - a[u, 2], 5); uq = a[u, 4]
                for i in range(len(h)):
                    while t[j] < t[i]: j += 1
                    if j < i: ref[i] = first[j:i + 1].max()
                busy = {}
                for i in np.flatnonzero((ref >= .50 - 1e-9) & (ref <= .985) & (low <= ref - .21 + 1e-9)):
                    if cum[h[i]] * f_ >= 1e5: continue
                    P = L.get(int(h[i])); x = None if P is None else (P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float)); used = 0.
                    for p in RU:
                        if ref[i] < p + .20 - 1e-9 or low[i] > p - .01 + 1e-9 or busy.get(p, 0) > t[i]: continue
                        got = float(q[i]) if first[i] <= p - .01 + 1e-9 else float(P[x <= p - .01 + 1e-6, 1].sum()) if x is not None else float(q[i]) * .5
                        k = min(5., got - used)
                        if k < 1: continue
                        used += k; busy[p] = closed; r = [k * (pay[s] - p)]
                        for fl in FLOORS:                                   # the offer: the next buyers from the third second on, at a cent under what they paid the others
                            left, g = k, 0.
                            if k >= 5:
                                for w in range(int(np.searchsorted(ut, t[i] + 3)), len(ut)):
                                    if up[w] - .01 >= fl * ref[i] - 1e-9: y = min(left, uq[w]); g += y * (min(up[w] - .01, .99) - p); left -= y
                                    if left < 1e-9: break
                            r.append(g + left * (pay[s] - p))
                        out.append((float(t[i]), p, k * p, eid, float((t[i] - st) / 60), ty in H1, float(first[i]) >= p + .20 - 1e-9, tuple(r)))
    return out
def st(P, i, days, A0):
    if len(P) < 8: return f"{len(P)}"
    E, W, D = (collections.defaultdict(float) for _ in range(3))
    for x in P: g = x[7][i]; E[x[3]] += g; W[int((x[0] - A0) // 604800)] += g; D[int(x[0] // 86400)] += g
    e = np.array(list(E.values())); c, g = sum(x[2] for x in P), sum(x[7][i] for x in P)
    return f"${c / days:6.2f} -> {g / days:+6.2f} ({g / c:+4.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f} w {sum(v > 0 for v in W.values())}/{len(W)} worst day {min(D.values()):+5.1f}, in plus {np.mean([x[7][i] > 0 for x in P]):.0%}"
if __name__ == "__main__":
    w = sys.argv[1]
    if w == "autumn": J = [(f"games/w{k}.json", sorted(glob.glob(f"games/w{k}/orders/*.pkl")), 0, 9e18) for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]; days = 109
    elif w == "aug": A = (ts("2026-08-03T00:00:00Z"), ts("2026-08-31T00:00:00Z")); J = [("soc/ev.json", sorted(glob.glob("soc/orders/*.pkl") + glob.glob("soc/big/orders/*.pkl"))[i::6], *A) for i in range(6)]; days = 28
    else: A = (ts("2026-06-01T00:00:00Z"), ts("2026-08-03T00:00:00Z")); J = [("jun/evs_soccer.json", sorted(glob.glob("jun/soccer/orders/*.pkl"))[i::6], *A) for i in range(6)]; days = 63
    with ProcessPoolExecutor(3) as ex: Z = sorted((x for z in ex.map(job, J) for x in z), key=lambda x: x[0])
    A0 = Z[0][0]; before = lambda x: x[4] < (35 if x[5] else 90)
    for nm, f in (("before the end game, every order", before), ("   first orders only", lambda x: before(x) and x[6]), ("   later orders only", lambda x: before(x) and not x[6]), ("after the cut, every order", lambda x: not before(x)), ("   first orders only", lambda x: not before(x) and x[6])):
        P = [x for x in Z if f(x)]; print(f"\n{nm}: {len(P)} bids")
        for i, n2 in enumerate(["held to the result", *[f"offer, floor {fl:.0%}" for fl in FLOORS]]): print(f"   {n2:22s} {st(P, i, days, A0)}")
