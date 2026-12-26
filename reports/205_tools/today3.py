"""Today's orders that the three live ladders during games could have met. python today3.py NAME [HH:MM cheap] [HH:MM mid] [HH:MM top]   (sat/NAME from sat.sh)"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, time, numpy as np
import rule as R
from common import ts
from top2 import grp
NAME = sys.argv[1]; H = [x if ":" in x else "00:00" for x in (sys.argv[2:5] + ["06:46", "07:05", "09:05"][len(sys.argv) - 2:])]
day = time.strftime("%Y-%m-%d", time.gmtime(json.load(open(f"sat/{NAME}/ev.json")) and max(ts(e[7]) for e in json.load(open(f"sat/{NAME}/ev.json")) if e[7]) or 0)); SINCE = [ts(f"2026-12-26T{h}:00Z") for h in H]
LAD = {"cheap": ({.06: 10., .03: 8., .02: 6.}, {.06: .40, .03: .40, .02: .40}, .28, 1e6), "mid": ({.20: 5., .12: 5.}, {.20: .50, .12: .42}, .02, 1e5), "top": ({.60: 3., .50: 2.5, .40: 2., .30: 1.5}, {.60: .80, .50: .70, .40: .60, .30: .50}, .02, 1e5)}
I = {}
for e in json.load(open(f"sat/{NAME}/ev.json")):
    sp = e[0].split("-")[0]
    if sp in R.OUT or sp == "nba": continue
    for m in e[5]:
        s = R.start(e, m)
        if s and m[8] != "tennis_completed_match": I[m[0]] = (s, sp, [float(x) for x in m[4]] or None, e[1], m[1], m[5] or 0)
out, seen = [], 0
import gzip, bisect
CP = (.02, .03, .06, .12, .20, .30, .40, .50, .60); MINE = {.06: 166, .03: 266, .02: 300, .20: 25, .12: 41, .30: 5, .40: 5, .50: 5, .60: 5}; SN = {}
for f in sorted(glob.glob("/tmp/claude-0/s/591621585521/scratchpad/cov/data/*.csv.gz")):
    try:
        with gzip.open(f, "rt") as g:
            for l in g:
                x = l.rstrip("\n").split(",")
                if len(x) == 29: SN.setdefault(x[1].lower(), []).append((int(x[0]), x))
    except EOFError: pass
def stood(c, s, t, got):
    """the last snapshot before the order: did somebody's shares of our size rest at the prices of the ladder?"""
    v = SN.get(c.lower())
    if not v: return "no snapshot"
    i = bisect.bisect([a for a, _ in v], t) - 1
    if i < 0 or t - v[i][0] > 400: return "no snapshot"
    x = v[i][1]; S = dict(zip(CP, map(float, x[11 + 9 * s:20 + 9 * s]))); return f"{t - v[i][0]:.0f} s before " + " ".join(f"{p:g}:{S[p]:.0f}{'*' if abs(S[p] - MINE[p]) < .6 else ''}" for p, _ in got)
for f in glob.glob(f"sat/{NAME}/orders/*.pkl"):
    for c, (z, lv) in pickle.load(open(f, "rb")).items():
        if c not in I: continue
        st, sp, pay, eid, slug, vol = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}; seen += n
        for s in (0, 1):
            h = np.flatnonzero((a[:, 1] < .5) == (s == 0)); h = h[(a[h, 0] >= st) & (a[h, 0] < st + 14 * 3600)]
            if not len(h): continue
            t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]
            for lad, (rungs, line, slack, maxvol) in LAD.items():
                if vol >= maxvol or (lad == "top" and grp(sp) in ("soccer+rest", "nhl", "nfl")): continue
                since = SINCE[list(LAD).index(lad)]
                for i in np.flatnonzero(low <= max(rungs) - .01 + 1e-9):
                    if t[i] < since: continue
                    for how, W in (("at once", None), ("same second", 0), ("+1 s", 1), ("+2 s", 2)):
                        r = first[i] if W is None else first[(t >= t[i] - W) & (np.arange(len(t)) <= i)].max()
                        hit = [p for p in rungs if line[p] - 1e-9 <= r <= .985 and low[i] <= p - .01 + 1e-9]
                        if hit: break
                    if not hit: continue
                    P = L.get(int(h[i])); used, got = 0., []
                    for p in sorted(hit, reverse=True):
                        x = None if P is None else (P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float))
                        av = q[i] if first[i] <= p - .01 + 1e-9 else float(P[x <= p - .01 + 1e-6, 1].sum()) if P is not None else q[i] * .5
                        k = min(max(5, math.floor(rungs[p] / p + 1e-9)), av - used)
                        if k >= 1: got.append((p, int(k))); used += k
                    if not got: continue
                    after = first[(t > t[i] + 60)]; last = pay[s] if pay else (after[-1] if len(after) else first[-1])
                    cost = sum(p * k for p, k in got); out.append((t[i], lad, how, sp, slug, s, r, first[i], low[i], q[i], got, cost, used * last - cost, "won" if pay and pay[s] else "lost" if pay else f"now {last:.2f}", stood(c, s, t[i], got)))
print(f"{len(I)} markets, {seen} orders")
for lad in LAD:
    A = sorted(x for x in out if x[1] == lad); print(f"\n{lad}: {len(A)} orders,", {h: sum(x[2] == h for x in A) for h in ("at once", "same second", "+1 s", "+2 s")}, f"${sum(x[11] for x in A):.0f} {sum(x[12] for x in A):+.0f}")
    for x in A: print("  ", time.strftime("%H:%M:%S", time.gmtime(x[0])), f"{x[2]:11s} {x[4][:52]:52s} side {x[5]} was {x[6]:.2f} order {x[7]:.2f} -> {x[8]:.3f} x {x[9]:5.0f} |", " ".join(f"{p:g}x{k}" for p, k in x[10]), f"${x[11]:.1f} {x[13]} {x[12]:+.1f} | {x[14]}")
