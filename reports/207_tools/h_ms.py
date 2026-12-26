"""How soon after the best bid fell under our line do the later sales come? For every price of the three ladders: S = the order that runs through the book while the line still holds, W = the first order that would have met our bid
within 2 s after the line broke, had it stayed; h(L) = the share of the W dollars that come within L ms (our pull takes 50 - 120 ms). python h_ms.py [since "HH:MM"] [list]"""
import sys, time, collections, math, calendar, numpy as np
import ms_load
from nba_jump_fn import ends
from sport_grp import grp
SINCE = calendar.timegm(time.strptime("2026-12-26 " + sys.argv[1], "%Y-%m-%d %H:%M")) * 1000 if len(sys.argv) > 1 and ":" in sys.argv[1] else 0
M, Q, T = ms_load.load(SINCE / 1000 if SINCE else 0)
RUNG = {.02: (6., .40, .12), .03: (8., .40, .12), .06: (10., .40, .12), .12: (5., .42, .02), .20: (5., .50, .02), .30: (1.5, .50, .02), .40: (2., .60, .02), .50: (2.5, .70, .02), .60: (3., .80, .02)}
def orders(k, s):
    g = collections.OrderedDict()
    for ms, side, act, p, n, _ in T.get(k, ()):
        if (side == s and act == "S") or (side != s and act == "B"): g.setdefault((ms, side, act), []).append((p if side == s else round(1 - p, 4), n))
    return [(k_[0], max(p for p, _ in v), min(p for p, _ in v), sum(n for _, n in v), v) for k_, v in g.items()]
rows = []; mk = collections.Counter()
for k, q in Q.items():
    if k not in M: continue
    sp = "nba" if M[k][3] == "nba" else grp(M[k][0].split("-")[0]).replace("soccer+rest", "soccer"); q = np.array(q, float); t = q[:, 0]; mk[sp] += 1
    for s in (0, 1):
        O = [o for o in orders(k, s) if o[0] >= SINCE]
        if not O: continue
        b = np.where(q[:, 1] > 0, q[:, 1], 0.) if s == 0 else np.where((q[:, 2] > 0) & (q[:, 2] < 1), 1 - q[:, 2], 0.); res = b[-1]
        for p, (usd, line, slack) in RUNG.items():
            pull = line - slack - 1e-9; got = -1e18; lastbreak = None
            for o in O:
                if o[2] > p + 1e-9: continue
                i = np.searchsorted(t, o[0], "left") - 1
                if i < 0: continue
                j = i
                while j >= 0 and b[j] < pull and t[i] - t[j] < 3000: j -= 1
                if j < 0 or b[j] < pull: continue
                fell = t[j + 1] if j < i else None; a = j
                while a >= 0 and b[a] >= pull and t[j] - t[a] < 60000: a -= 1
                x = np.flatnonzero(b[a + 1:j + 1] >= line - 1e-9); up = t[a + 1 + x[0]] if len(x) else None
                if up is None or (fell or o[0]) - up < 3150: continue
                d = None if fell is None else o[0] - fell
                if d is not None and (d > 2000 or lastbreak == fell): continue                    # one sale a bid and a fall
                if got > o[0] - 6e5: continue
                lastbreak = fell; under = sum(n for pr, n in o[4] if pr <= p + 1e-9); z = min(max(5, math.floor(usd / p + 1e-9)), under)
                if z < 1: continue
                if d is None: got = o[0]
                rows.append((sp, p, d, z * p, z * (1. if res > .9 else 0. if res < .1 else res) - z * p, o[0], M[k][0], s, o[1], o[2], o[3], res))
print("markets with prices:", dict(mk.most_common(12)))
for sp in [x for x, _ in mk.most_common()]:
    R = [r for r in rows if r[0] == sp]
    if not R: continue
    print(f"\n{sp}")
    for ps, name in (((.02, .03, .06), "2-6 c"), ((.12, .20), "12-20 c"), ((.30, .40, .50, .60), "30-60 c")):
        S = [r for r in R if r[1] in ps and r[2] is None]; W = [r for r in R if r[1] in ps and r[2] is not None]; tot = sum(r[3] for r in W) or 1
        if S or W: print(f"  {name:8s} S {len(S):3d} ${sum(r[3] for r in S):6.1f} -> {sum(r[4] for r in S):+7.1f} | W within 2 s {len(W):3d} ${sum(r[3] for r in W):6.1f} -> {sum(r[4] for r in W):+7.1f}; h " + " ".join(f"{L}ms {sum(r[3] for r in W if r[2] <= L) / tot:.0%}" for L in (60, 120, 250, 500, 1000)))
if "list" in sys.argv:
    for r in sorted(rows, key=lambda r: r[5]): print(time.strftime("%d %H:%M:%S", time.gmtime(r[5] / 1000)), f"{int(r[5]) % 1000:03d} {r[0]:8s} {r[6][:54]:54s} side {r[7]} {r[1]:.2f}", "S      " if r[2] is None else f"W {r[2]:4.0f} ms", f"order {r[8]:.2f}..{r[9]:.2f} x {r[10]:.0f}; ${r[3]:.1f} -> {r[4]:+.1f} (last seen {r[11]:.2f})")
