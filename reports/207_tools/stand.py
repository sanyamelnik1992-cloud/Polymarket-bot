"""Does our bid really stand when a single order runs through the book (what the public trades call S)? For each such order of the recordings: was the line kept for the last 3.15 s, broken before (pulled), or not reached long enough (not placed)?
python stand.py [list]"""
import sys, time, collections, math, numpy as np
import ms_load
from sport_grp import grp
M, Q, T = ms_load.load()
RUNG = {.02: (6., .40, .12), .03: (8., .40, .12), .06: (10., .40, .12), .12: (5., .42, .02), .20: (5., .50, .02), .30: (1.5, .50, .02), .40: (2., .60, .02), .50: (2.5, .70, .02), .60: (3., .80, .02)}
def orders(k, s):
    g = collections.OrderedDict()
    for ms, side, act, p, n, _ in T.get(k, ()):
        if (side == s and act == "S") or (side != s and act == "B"): g.setdefault((ms, side, act), []).append((p if side == s else round(1 - p, 4), n))
    return [(k_[0], max(p for p, _ in v), min(p for p, _ in v), sum(n for _, n in v), v) for k_, v in g.items()]
rows = []
for k, q in Q.items():
    if k not in M: continue
    sp = "nba" if M[k][3] == "nba" else grp(M[k][0].split("-")[0]).replace("soccer+rest", "soccer"); q = np.array(q, float); t = q[:, 0]
    for s in (0, 1):
        O = orders(k, s)
        if not O: continue
        b = np.where(q[:, 1] > 0, q[:, 1], 0.) if s == 0 else np.where((q[:, 2] > 0) & (q[:, 2] < 1), 1 - q[:, 2], 0.); res = b[-1]
        for p, (usd, line, slack) in RUNG.items():
            pull = line - slack - 1e-9; last = -1e18
            for o in O:
                if not (o[1] >= line - 1e-9 and o[2] <= p - .01 + 1e-9): continue
                if o[0] - last < 6e5: continue
                i = np.searchsorted(t, o[0], "left") - 1
                if i < 0 or t[0] > o[0] - 5000: continue
                last = o[0]
                if b[i] < pull:
                    j = i
                    while j >= 0 and b[j] < pull: j -= 1
                    why = f"pulled"; d = o[0] - t[j + 1] if j >= 0 else 1e9
                else:
                    a = i
                    while a >= 0 and b[a] >= pull: a -= 1
                    x = np.flatnonzero(b[a + 1:i + 1] >= line - 1e-9); up = t[a + 1 + x[0]] if len(x) else None; why = "stands" if up is not None and o[0] - up >= 3150 else "not placed"; d = o[0] - up if up is not None else -1
                rows.append((sp, p, why, d, o, M[k][0], s, b[i], res))
for ps, name in (((.02, .03, .06), "2-6 c"), ((.12, .20), "12-20 c"), ((.30, .40, .50, .60), "30-60 c")):
    R = [r for r in rows if r[1] in ps]; print(name, len(R), "orders that the public trades call one sweep:", collections.Counter(r[2] for r in R).most_common())
    for sp, n in collections.Counter(r[0] for r in R).most_common(6): print("     ", sp, n, collections.Counter(r[2] for r in R if r[0] == sp).most_common())
if "list" in sys.argv:
    for r in sorted(rows, key=lambda r: r[4][0]):
        if r[2] != "stands": print(time.strftime("%d %H:%M:%S", time.gmtime(r[4][0] / 1000)), f"{r[0]:8s} {r[5][:50]:50s} side {r[6]} bid at {r[1]:.2f} {r[2]:10s} {r[3]:8.0f} ms, best bid before {r[7]:.2f}, order {r[4][1]:.2f}..{r[4][2]:.2f} x {r[4][3]:.0f}, last {r[8]:.2f}")
