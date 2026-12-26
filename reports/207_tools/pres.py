"""What share of the bids it wants does the cheap ladder really have in the book on a Saturday afternoon? The live policy on recorded best prices: a side is wanted from the moment its best bid has stood at >= .40 for SETTLE seconds
until it is under the pull line of the rung; orders go out at PACE a second, the busiest markets first. To see a hundred games at once before they happen, the recorded games are cloned with shifted clocks.
python pres.py FROM TO CLONES [fam]"""
import glob, sys, zlib, collections, time, calendar, heapq, random, math, numpy as np
RUNGS = (.06, .03, .02); INC = {.06: 180., .03: 98., .02: 70.}            # $ a day of each rung (16 weeks, bids that stay to 28 c): the weight of a second of presence
def load(a, b, fam):
    M, Q = {}, collections.defaultdict(list)
    for f in sorted(glob.glob("data/*.csv.gz")):
        t0 = int(f.split(".")[1])
        if t0 * 1000 > b or t0 * 1000 < a - 7200000: continue
        IX = {}
        for l in zlib.decompressobj(31).decompress(open(f, "rb").read()).split(b"\n")[:-1]:
            if l[:2] == b"m,": x = l.decode().split(","); IX[x[1]] = x[2]; M[x[2]] = (float(x[3]), x[5], x[6]); continue
            if l[:2] != b"q,": continue
            x = l.split(b","); s = IX.get(x[3].decode()); t = int(x[1])
            if s is None or M[s][1] not in fam or t < max(a, M[s][0] * 1000) or t > b: continue
            Q[s].append((t / 1000, float(x[4]), float(x[5])))
    return M, {k: np.array(v) for k, v in Q.items()}
def spells(q, side, L, end, settle=3., lo=.40, hi=.985):
    """[from, to) in which a bid of this side is wanted (the settling time already taken off)"""
    p = q[:, 1] if side == 0 else np.round(1 - q[:, 2], 4); t = q[:, 0]; out, on, since = [], False, None
    for i in range(len(t)):
        if on:
            if p[i] < L - 1e-9: out.append((st, t[i])); on, since = False, None
        else:
            if since is not None and t[i] - since >= settle: on, st = True, since + settle; since = None
            if on:
                if p[i] < L - 1e-9: out.append((st, t[i])); on = False
            elif lo - 1e-9 <= p[i] <= hi: since = t[i] if since is None else since
            else: since = None
    if not on and since is not None and end - since > settle: on, st = True, since + settle
    if on and end > st: out.append((st, end))
    return out
def queue(J, pace, end, key):
    """J = [(from, to, rank, weight, id)]: one order each. Who waits is served by `key` (rank, or something better). -> weighted presence, orders sent"""
    J = sorted(J); n, i, t, H, got, want, sent = len(J), 0, J[0][0], [], 0., sum((j[1] - j[0]) * j[3] for j in J), 0
    while (i < n or H) and t < end:
        while i < n and J[i][0] <= t: heapq.heappush(H, (key(J[i]), i)); i += 1
        while H and J[H[0][1]][1] <= t: heapq.heappop(H)
        if not H:
            if i >= n: break
            t = J[i][0]; continue
        j = J[heapq.heappop(H)[1]]
        if j[1] > t: got += (j[1] - t) * j[3]; sent += 1; t += 1 / pace
    return got / want, sent
if __name__ == "__main__":
    a, b = (calendar.timegm(time.strptime("2026-12-26 " + x, "%Y-%m-%d %H:%M")) * 1000 for x in sys.argv[1:3]); clones = int(sys.argv[3]); fam = sys.argv[4].split(",") if len(sys.argv) > 4 else ["soccer"]
    M, Q = load(a, b, fam); B, dur = b / 1000, (b - a) / 1000; print(len(Q), "markets with prices")
    R = random.Random(1); names = sorted(Q)
    for nm, L in (("28/28/28 live", (.28, .28, .28)), ("28/20/20", (.28, .20, .20)), ("20/20/20", (.20,) * 3), ("28/10/10", (.28, .10, .10))):
        S = {(s, side, p): spells(Q[s], side, l, B) for s in names for side in (0, 1) for p, l in zip(RUNGS, L)}
        J = []; R.seed(1)
        for c in range(clones):
            off = R.uniform(0, dur) if c else 0.
            for s in (R.sample(names, min(50, len(names))) if clones > 1 else names):
                r = R.random()
                for side in (0, 1):
                    for p in RUNGS:
                        for x, y in S[s, side, p]:
                            u, v = x - a / 1000 + off, y - a / 1000 + off
                            if u >= dur: u, v = u - dur, v - dur
                            J.append((u, min(v, dur), r, INC[p] / 100, (s, side, p)))
        print(f"{nm:14s} wanted placements {len(J) / dur:6.1f} a second; mean life {np.mean([j[1] - j[0] for j in J]):6.0f} s;", " ".join(f"pace {k}: {queue(J, k, dur, lambda j: j[2])[0]:.0%}" for k in (7, 14, 28)), "| by life first", f"{queue(J, 14, dur, lambda j: -(j[1] - j[0]))[0]:.0%} (an oracle)")
