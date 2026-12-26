"""What the weather bids (12 / 6 / 3 cents on "No", $4 / 8 / 8) would have bought in the recording, with milliseconds: also what is sold to a bid only because it still stands. A bid at p stands after the best "No" was at
p + 20 c or more for 3 s and leaves L ms after it fell under p + 18 c. python wx_ms.py L [list]"""
import collections, glob, gzip, json, math, os, sys, time, numpy as np
L = float(sys.argv[1]) if len(sys.argv) > 1 else 60.; LAD = ((.12, 4.), (.06, 8.), (.03, 8.)); M, Q, T, seg = {}, collections.defaultdict(list), collections.defaultdict(list), []
V = json.load(open("vol.json")) if os.path.exists("vol.json") else {}
for f in sorted(glob.glob("data/*.gz")):
    run = f.split(".")[-3]
    try:
        for l in gzip.open(f, "rt"):
            x = l.rstrip("\n").split(","); k = (run, int(x[1] if x[0] == "m" else x[2]))
            if x[0] == "m": M[k] = (x[2], float(x[4]))
            elif x[0] == "q": Q[k].append((float(x[1]), float(x[3]), float(x[4])))
            elif x[0] == "t": T[k].append((float(x[1]), int(x[3]), x[4], float(x[5]), float(x[6]), int(x[7])))
    except EOFError: pass
al = sorted(q[0] for v in Q.values() for q in v); H, a = 0., al[0]
for u, v in zip(al, al[1:] + [1e18]):
    if v - u > 60000: H += (u - a) / 3.6e6; seg.append((a, u)); a = v
R = []
for k, q in Q.items():
    if k not in M or not T.get(k): continue
    q = np.array(q, float); t, b = q[:, 0], np.where((q[:, 2] > 0) & (q[:, 2] < 1), 1 - q[:, 2], 0.); g = collections.OrderedDict()
    for ms, side, act, p, n, ex in T[k]:
        if (side == 1) == (act == "S"): g.setdefault((ex, side, act), [ms, []])[1].append((p if side == 1 else round(1 - p, 4), n))
    for p, usd in LAD:
        line, pull, bought = p + .2 - 1e-9, p + .18 - 1e-9, False
        for ms, v in g.values():
            if bought or min(x for x, _ in v) > p + 1e-9: continue
            i = np.searchsorted(t, ms, "left") - 1; j = i
            while j >= 0 and b[j] < pull: j -= 1
            if j < 0: continue
            fell = t[j + 1] if j < i else None; a = j
            while a >= 0 and b[a] >= pull: a -= 1
            x = np.flatnonzero(b[a + 1:j + 1] >= line)
            if not len(x) or (fell or ms) - t[a + 1 + x[0]] < 3000 + 700: continue
            d = None if fell is None else ms - fell
            if d is not None and d > 5000: continue
            n = min(max(5, math.floor(usd / p + 1e-9)), sum(y for x_, y in v if x_ <= p + 1e-9)); old = b[j]; back = np.flatnonzero((t > ms) & (b >= .9 * old - 1e-9)); now = b[-1] if t[-1] > ms else b[i]
            R.append((ms, M[k][0], p, d, n * p, n * ((b[back[0]] - .01) if len(back) else now) - n * p, len(back) > 0, old, now, V.get(M[k][0], 0.))); bought = d is None or d <= L
print(f"{H:.1f} hours, {len(Q)} markets, {sum(map(len, T.values()))} trades; pull after {L:.0f} ms")
for nm, z in (("line held (one order through the book)", [r for r in R if r[3] is None]), (f"sold within {L:.0f} ms after the fall", [r for r in R if r[3] is not None and r[3] <= L]), ("later, up to 1 s", [r for r in R if r[3] is not None and L < r[3] <= 1000]), ("1 - 5 s", [r for r in R if r[3] is not None and r[3] > 1000])):
    print(f"   {nm:42s} {len(z):3d} rungs ${sum(r[4] for r in z):7.2f} -> {sum(r[5] for r in z):+8.2f} (back {sum(r[6] for r in z)})")
if len(sys.argv) > 2:
    for r in sorted(R): print(time.strftime("%H:%M:%S", time.gmtime(r[0] / 1000)), f"{r[1][:70]:70s} {r[2]:.2f}", "held" if r[3] is None else f"{r[3]:5.0f} ms", f"${r[4]:.2f} -> {r[5]:+.2f}", "back" if r[6] else f"now {r[8]:.2f}", f"before {r[7]:.2f}", f"vol {r[9]:.0f}")
