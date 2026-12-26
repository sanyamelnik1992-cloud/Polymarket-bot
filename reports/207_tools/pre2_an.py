import pickle, collections, math, sys, numpy as np
from top2 import grp
def play(Z, rungs, gap, sale, floor=.3, cap=1e9, hours=48., purse=1e9, per_event=99):
    G = collections.defaultdict(dict); I = {}
    for x in Z:
        if x[0] in rungs and x[8] >= x[0] + (gap[x[0]] if isinstance(gap, dict) else gap) - 1e-9 and x[10] < cap and x[12] - x[1] <= hours * 3600: k = (x[1], x[6], x[7]); G[k][x[0]] = max(x[2], G[k].get(x[0], 0.)); I[k] = x
    busy, P, open_ = {}, [], []; N = collections.Counter()
    for (t, c, s), d in sorted(G.items()):
        open_ = [o for o in open_ if o[0] > t]
        if sum(o[1] for o in open_) >= purse or N[I[t, c, s][4]] >= per_event: continue
        x = I[t, c, s]; used = cost = 0.; R_ = []
        for p in sorted(d, reverse=True):
            if busy.get((c, s, p), 0) > t: continue
            q = min(max(5, math.floor(rungs[p] / p + 1e-9)), d[p] - used)
            if q < 1: continue
            used += q; cost += q * p; R_.append(p)
        if not used: continue
        left, back, end, ref = used, 0., x[9], x[8]
        for dt, bp, bq in x[13]:
            if sale == "held" or left < .01: break
            if sale == "old bid":                      # stands at the old best bid until ten minutes before the start
                if t + dt >= x[12] - 600: break
                if bp >= ref - 1e-9: k = min(left, bq); back += k * ref; left -= k; end = t + dt
            elif sale == "offer" and bp - .01 >= floor * ref: k = min(left, bq); back += k * (bp - .01); left -= k; end = t + dt
        if sale == "old bid" and left >= .01 and x[14] is not None and x[14] > .02: back += left * (x[14] - .01); left = 0; end = x[12] - 600
        if left >= .01: end = x[9]
        for p in R_: busy[c, s, p] = end
        N[x[4]] += 1; open_.append((end, cost)); P.append((t, cost, back + left * x[3] - cost, x[4], x[5], ref, x[11], end - t, x[12] - t))
    return P
def line(P, days=109):
    if len(P) < 4: return f"{len(P)} purchases"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W, D = (collections.defaultdict(float) for _ in range(3))
    for x in P: E[x[3]] += x[2]; W[int(x[0] // 604800)] += x[2]; D[int(x[0] // 86400)] += x[2]
    e = np.array(list(E.values())); top = sum(sorted((x[2] for x in P), reverse=True)[:5]); tie = sum(x[1] * min(x[7], 72 * 3600) for x in P) / (days * 86400)
    return f"{len(P) / days:5.1f} a day ${c / days:6.1f} -> {g / days:+6.2f} ({g / c:+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()):+5.1f}, won {np.mean([x[2] > 0 for x in P]):.0%}, no best five {(g - top) / days:+6.2f}, weeks {sum(v > 0 for v in W.values())}/{len(W)}, worst day {min(D.values()):+.0f}, held {np.median([x[7] for x in P]) / 60:.0f} min, tied up ${tie:.0f}"
if __name__ == "__main__":
    Z = pickle.load(open(sys.argv[1] if len(sys.argv) > 1 else "pre2.pkl", "rb")); days = float(sys.argv[2]) if len(sys.argv) > 2 else 109
    LIVE = {.15: 10., .05: 10.}
    for sale in ("held", "old bid", "offer"): print(f"LIVE 15 / 5 c $10, {sale:8s} {line(play(Z, LIVE, .25, sale), days)}")
    for sale in ("old bid", "offer"): print(f"  the same with $40 at once and two a game, {sale:8s} {line(play(Z, LIVE, .25, sale, purse=40., per_event=2), days)}")
    M = {.20: 5., .12: 5., .06: 10., .03: 10.}
    for name, r, gap in (("20/12 $5 + 6/3 $10", M, .20), ("the same + 60-30 c 5 sh", {**M, .60: 3., .50: 2.5, .40: 2., .30: 1.5}, .20), ("60-30 c 5 shares alone", {.60: 3., .50: 2.5, .40: 2., .30: 1.5}, .20), ("15 $10 + 5 $10 + 30 $5", {**LIVE, .30: 5.}, .20)):
        for sale in ("old bid", "offer"): print(f"{name:26s} {sale:8s} {line(play(Z, r, gap, sale), days)}\n{'':26s}  $40 at once  {line(play(Z, r, gap, sale, purse=40., per_event=2), days)}")
