"""Places and purchases of all three ladders, every sport: samples of every market in play each ten minutes and every purchase with the volume traded before it. python places3.py EVENTS.json ORDERS_GLOB OUT.pkl"""
import sys; sys.path[:0] = [".", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, numpy as np
from concurrent.futures import ProcessPoolExecutor
import rule as R
from common import ts
from top2 import grp
LAD = {"top": (((.60, 5), (.50, 5), (.40, 5), (.30, 5)), lambda p: p + .20, 1e5), "mid": (((.20, 25), (.12, 41)), lambda p: max(p + .30, .40), 1e5), "cheap": (((.06, 166), (.03, 266), (.02, 300)), lambda p: .40, 1e6)}
H1 = ("first_half", "halftime")
def job(a_):
    ev, files = a_; I = {}
    for e in json.load(open(ev)):
        sp = e[0].split("-")[0]
        if sp in ("ufc", "boxing", "zuffa", "mlb", "mma", "nba"): continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] != "tennis_completed_match" and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[8] or "?", grp(sp), sp)
    pl, buys = [], []
    for f in files:
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, pay, eid, closed, vol, ty, g, sp = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k_)]): v for k_, v in lv.items()}
            cum = np.concatenate([[0], np.cumsum(a[:, 4])]); tot = float(a[:, 4].sum()); f_ = max(1., vol / tot) if tot else 1.; half = any(x in ty for x in H1); cut = st + 60 * (35 if half else 90) if g == "soccer+rest" else 9e18; last = min(closed, st + 14 * 3600, a[-1, 0] + 600)
            for t in np.arange(st, last, 600):
                i = int(np.searchsorted(a[:, 0], t, "right"))
                if not i: continue
                p0 = float(a[i - 1, 3]); v = float(cum[i]) * f_; k = [0, 0, 0]
                for p in (p0, 1 - p0):
                    if p > .985: continue
                    for y, (rungs, line, cap) in enumerate(LAD.values()):
                        if v < cap and not (y == 0 and (t >= cut or sp in ("nhl", "nfl"))): k[y] += sum(p >= line(q) - 1e-9 for q, _ in rungs)
                if any(k): pl.append((float(t), c, g, sp, ty, half, v, *k, float(t - st) / 60))
            for s in (0, 1):
                h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < last)]
                if not len(h): continue
                t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]; ref = first.copy(); j = 0
                for i in range(len(h)):
                    while t[j] < t[i]: j += 1
                    if j < i: ref[i] = first[j:i + 1].max()
                busy = {}
                for i in np.flatnonzero((ref >= .40 - 1e-9) & (ref <= .985) & (low <= ref - .21 + 1e-9)):
                    v = float(cum[h[i]]) * f_; P = L.get(int(h[i])); x = None if P is None else (P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float)); used = 0.
                    for nm, (rungs, line, cap) in LAD.items():
                        if v >= cap or (nm == "top" and (t[i] >= cut or sp in ("nhl", "nfl"))): continue
                        for p, sh in rungs:
                            if ref[i] < line(p) - 1e-9 or low[i] > p - .01 + 1e-9 or busy.get(p, 0) > t[i]: continue
                            got = float(q[i]) if first[i] <= p - .01 + 1e-9 else float(P[x <= p - .01 + 1e-6, 1].sum()) if x is not None else float(q[i]) * .5
                            k = min(sh, got - used)
                            if k < 1: continue
                            used += k; busy[p] = closed; buys.append((float(t[i]), c, g, sp, ty, half, v, nm, p, k * p, k * (pay[s] - p), eid, bool(first[i] >= line(p) - 1e-9), float(t[i] - st) / 60))
    return pl, buys
if __name__ == "__main__":
    ev, fs, dst = sys.argv[1:4]; F = sorted(x for g in fs.split(",") for x in glob.glob(g))
    with ProcessPoolExecutor(3) as ex: RR = list(ex.map(job, [(ev, F[i::6]) for i in range(6)]))
    PL, B = sorted((x for r in RR for x in r[0]), key=lambda x: x[0]), sorted((x for r in RR for x in r[1]), key=lambda x: x[0]); pickle.dump((PL, B), open(dst, "wb")); print(dst, len(PL), "samples", len(B), "purchases")
