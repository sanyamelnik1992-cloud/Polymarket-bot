"""The registered test of RULE_DENSE.md. python jun/test_dense.py"""
import sys; sys.path[:0] = [".", "jun", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, numpy as np
from concurrent.futures import ProcessPoolExecutor
import rule as R
from common import ts
A0, A1 = ts("2026-06-01T00:00:00Z"), ts("2026-08-03T00:00:00Z"); DAYS = 63
PR = [round(.05 * k, 2) for k in range(2, 17)]; H1 = {"first_half_totals", "soccer_halftime_result", "both_teams_to_score_first_half", "soccer_first_half_team_totals"}
def job(a_):
    k, ev, files = a_; I = {}
    for e in json.load(open(ev)):
        for m in e[5]:
            s = R.start(e, m)
            if s and A0 <= s < A1 and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[8])
    out = []
    for f in files:
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, pay, eid, closed, vol, ty = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k_)]): v for k_, v in lv.items()}
            cum = np.concatenate([[0], np.cumsum(a[:, 4])[:-1]]); tot = float(a[:, 4].sum()); end = st + (60 * (35 if ty in H1 else 90) if k == "soccer" else 14 * 3600)
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < end)]
                if not len(h): continue
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]; bef = cum[h]; ref = first.copy(); j = 0
                for i in range(len(h)):
                    while t[j] < t[i]: j += 1
                    if j < i: ref[i] = first[j:i + 1].max()
                for i in np.flatnonzero((ref >= .30 - 1e-9) & (ref <= .985) & (low <= ref - .21 + 1e-9)):
                    P = L.get(int(h[i])); x = None if P is None else (P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float))
                    for p in PR:
                        if p > ref[i] - .20 + 1e-9: break
                        if low[i] > p - .01 + 1e-9: continue
                        if first[i] <= p - .01 + 1e-9: got = q[i]
                        elif x is not None: got = float(P[x <= p - .01 + 1e-6, 1].sum())
                        else: got = q[i] * .5
                        if got >= 1: out.append((p, float(t[i]), float(got), pay[s], eid, c, s, float(ref[i]), float(first[i]), closed, float(bef[i]) * (max(1., vol / tot) if tot else 1.), k))
    return out
def play(Z, ps, mode="every", g=.20, cap=1e5, sh=5):
    G = collections.defaultdict(dict); I = {}
    for p, t, got, pay, eid, c, s, ref, first, closed, bef, k in Z:
        if p not in ps or bef >= cap or (first if mode == "first" else ref) < p + g - 1e-9: continue
        G[t, c, s][p] = max(got, G[t, c, s].get(p, 0.)); I[t, c, s] = (pay, eid, closed)
    busy, P = {}, {}
    for (t, c, s), d in sorted(G.items()):
        pay, eid, closed = I[t, c, s]; used = 0.
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(sh, d[p] - used)
            if q < 1: continue
            busy[c, s, p] = closed; used += q; P[t, c, s, p] = (t, q * p, q * (pay - p), eid)
    return P
def line(P):
    P = [x for x in P if abs(x[1]) > 1e-9]
    if len(P) < 5: return f"{len(P)}"
    E, W, D = (collections.defaultdict(float) for _ in range(3))
    for x in P: E[x[3]] += x[2]; W[int((x[0] - A0) // 604800)] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values())); c, g = sum(x[1] for x in P), sum(x[2] for x in P)
    return f"{len(P):5d} bids ${c / DAYS:6.2f} -> {g / DAYS:+6.2f} a day ({g / c:+4.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f} weeks {sum(v > 0 for v in W.values())}/{len(W)} worst day {min(D.values()):+.1f}"
if __name__ == "__main__":
    ks = sys.argv[1:] or ["esports", "soccer"]
    J = [(k, f"jun/evs_{k}.json", sorted(glob.glob(f"jun/{k}/orders/*.pkl"))[i::6]) for k in ks for i in range(6)]
    with ProcessPoolExecutor(4) as ex: Z = [x for z in ex.map(job, J) for x in z]
    pickle.dump(Z, open("jun/dense_" + "_".join(ks) + ".pkl", "wb")); FOUR = {.60, .50, .40, .30}; NEW = {.55, .45, .35, .25}
    for k in ks:
        Y = [x for x in Z if x[11] == k]
        for mode in ("every", "first"):
            a, b = play(Y, FOUR, mode), play(Y, FOUR | NEW, mode); add = [(v[0], v[1] - a.get(key, (0, 0, 0))[1], v[2] - a.get(key, (0, 0, 0))[2], v[3]) for key, v in b.items()] + [(v[0], -v[1], -v[2], v[3]) for key, v in a.items() if key not in b]
            print(f"\n{k}, {mode}: four rungs {line(list(a.values()))}\n   ADDED by 55 45 35 25: {line(add)}{'   <- THE TEST' if mode == 'every' else ''}")
        for p in (.60, .55, .50, .45, .40, .35, .30, .25, .20, .15, .10): print(f"     {p:.2f} alone: every {line(list(play(Y, {p}).values()))}")
