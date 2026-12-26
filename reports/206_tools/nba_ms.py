"""What our ladders would really have bought in the recorded NBA games, with milliseconds: also what is sold to a bid only because it still stands after the makers have gone.
A bid at p stands after the best bid of its side was >= line for 3 s and leaves L ms after the best bid fell under the pull line. Every taker's order that sells the side at a price under p meanwhile (or at p) meets it.
python nba_ms.py nba L"""
import sys, time, collections, math, numpy as np
import ms_load
from nba_jump_fn import ends
SPORT, L = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 120.
M, Q, T = ms_load.load()
def orders(k, s):
    g = collections.OrderedDict()
    for ms, side, act, p, n, _ in T.get(k, ()):
        if (side == s and act == "S") or (side != s and act == "B"): g.setdefault((ms, side, act), []).append((p if side == s else round(1 - p, 4), n))
    return [(k_[0], max(p for p, _ in v), min(p for p, _ in v), sum(n for _, n in v), v) for k_, v in g.items()]
LAD = {"cheap": (((.06, 10.), (.03, 8.), (.02, 6.)), .40, .12), "mid": (((.20, 5.), (.12, 5.)), .42, .02), "top": (((.60, 3.), (.50, 2.5), (.40, 2.), (.30, 1.5)), .50, .02)}
LINE = {.06: .40, .03: .40, .02: .40, .12: .42, .20: .50, .30: .50, .40: .60, .50: .70, .60: .80}
tot = collections.defaultdict(list)
for k, q in Q.items():
    if k not in M or M[k][3] != SPORT: continue
    q = np.array(q, float); t = q[:, 0]
    for s in (0, 1):
        O = orders(k, s)
        if not O: continue
        b = np.where(q[:, 1] > 0, q[:, 1], 0.) if s == 0 else np.where((q[:, 2] > 0) & (q[:, 2] < 1), 1 - q[:, 2], 0.)
        res = b[-1]
        for lad, (rungs, _, slack) in LAD.items():
            for p, usd in rungs:
                line = LINE[p]; pull = line - slack - 1e-9; bought = -1e18
                for o in O:
                    if o[2] > p + 1e-9: continue                          # nothing sold at our price or lower
                    i = np.searchsorted(t, o[0], "left") - 1
                    if i < 0: continue
                    j = i
                    while j >= 0 and b[j] < pull: j -= 1
                    if j < 0: continue
                    fell = t[j + 1] if j < i else None; a = j
                    while a >= 0 and b[a] >= pull: a -= 1
                    x = np.flatnonzero(b[a + 1:j + 1] >= line - 1e-9); up = t[a + 1 + x[0]] if len(x) else None
                    if up is None or (fell or o[0]) - up < 3150: continue
                    d = None if fell is None else o[0] - fell
                    if (d is not None and d > L) or bought > o[0] - 6e5: continue
                    under = sum(n for pr, n in o[4] if pr <= p + 1e-9); q_ = min(max(5, math.floor(usd / p + 1e-9)), under); bought = o[0]
                    tot[lad].append((o[0], M[k][0], s, p, d, round(q_ * p, 2), round(q_ * (1. if res > .9 else 0. if res < .1 else res) - q_ * p, 2), res, o[1], o[2], ends(M[k][0], s)))
print(SPORT, "pull after", L, "ms;", sum(M[k][3] == SPORT for k in M), "markets")
for lad, P in tot.items():
    for e in (False, True):
        R = [x for x in P if x[10] == e]; print(f"{lad:6s} {'side one event ends' if e else 'open side':20s} {len(R):3d} rungs, ${sum(x[5] for x in R):6.1f} -> {sum(x[6] for x in R):+7.1f}; after the line broke: {sum(x[4] is not None for x in R)} of them, ${sum(x[5] for x in R if x[4] is not None):.1f} -> {sum(x[6] for x in R if x[4] is not None):+.1f}")
if len(sys.argv) > 3:
    for lad, P in tot.items():
        for x in sorted(P): print(lad, time.strftime("%d %H:%M:%S", time.gmtime(x[0] / 1000)), f"{x[1][:60]:60s} side {x[2]} bid {x[3]:.2f}", "line held" if x[4] is None else f"{x[4]:4.0f} ms late", f"${x[5]:5.2f} -> {x[6]:+6.2f}", f"order {x[8]:.2f} .. {x[9]:.2f}, last seen {x[7]:.2f}", "ENDS" if x[10] else "")
