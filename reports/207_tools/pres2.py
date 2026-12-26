"""pres.py with the volume of the markets: income weight by volume (wvol.py), and orders of service a bot can know: rank by volume (live), few pulls so far first, weight x expected life."""
import sys, json, collections, random, heapq, calendar, time, math, numpy as np
from pres import load, spells, RUNGS, INC
CODE = "/tmp/claude-0/s/591621585521/scratchpad/main_code"; sys.path.insert(0, CODE)
def volumes(evs):
    from pmbot.http import get_json
    V = {}
    for i in range(0, len(evs), 20):
        for e in get_json("https://gamma-api.polymarket.com/events?" + "&".join("id=" + x for x in evs[i:i + 20]) + "&limit=50") or []:
            for m in e.get("markets") or []: V[m["slug"]] = float(m.get("volumeNum") or 0)
    return V
W = ((200, .002), (500, .004), (1000, .009), (2000, .022), (5000, .052), (10000, .085), (20000, .08), (50000, .09), (100000, .2), (1e9, .11))
def weight(v): return next(w for b, w in W if v < b)
def queue(J, pace, end, rule):
    """J = [(from, to, vol, weight, key of the place)], the next spell of a place comes only after the last one ended. rule: 'volume', 'pulls', 'value'"""
    J = sorted(J); n, i, t, got, sent = len(J), 0, 0., 0., 0; want = sum((j[1] - j[0]) * j[3] for j in J); wait, past = {}, collections.defaultdict(list)
    while (i < n or wait) and t < end:
        while i < n and J[i][0] <= t: wait[J[i][4]] = J[i]; i += 1
        for k in [k for k, j in wait.items() if j[1] <= t]: past[k].append(wait.pop(k)[1])
        if not wait:
            if i >= n: break
            t = max(t, J[i][0]); continue
        def key(k):
            j = wait[k]; r = sum(x > t - 900 for x in past[k])
            if rule == "volume": return (-j[2],)
            if rule == "pulls": return (r, -j[2])
            if rule == "value": return (-j[3] / (r + .5),)
            if rule == "weight": return (-j[3], -j[2])
            if rule == "oracle": return (-j[3] * (j[1] - t),)
        k = min(wait, key=key); j = wait.pop(k); got += (j[1] - t) * j[3]; past[k].append(j[1]); sent += 1; t += 1 / pace
        past[k] = [x for x in past[k]][-40:]
    return got / want, sent
if __name__ == "__main__":
    a, b = (calendar.timegm(time.strptime("2026-12-26 " + x, "%Y-%m-%d %H:%M")) * 1000 for x in sys.argv[1:3]); clones = int(sys.argv[3]); fam = sys.argv[4].split(","); per = int(sys.argv[5]) if len(sys.argv) > 5 else 50
    M, Q = load(a, b, fam); B, dur = b / 1000, (b - a) / 1000; V = volumes(sorted({M[s][2] for s in Q})); names = sorted(Q); vs = np.array([V.get(s, 0.) for s in names]); print(len(Q), "markets; volume quartiles", [round(x) for x in np.quantile(vs, (.25, .5, .75, .9))])
    S = {(s, side): spells(Q[s], side, .28, B) for s in names for side in (0, 1)}; n = sorted((len(v) for v in S.values() if v), reverse=True); print("sides ever wanted", len(n), "spells", sum(n), "top 10 % of the sides have", round(sum(n[:len(n) // 10]) / sum(n), 2), "of them")
    for lo, hi in ((0, 1000), (1000, 5000), (5000, 20000), (20000, 1e9)):
        z = [len(S[s, k]) for s in names for k in (0, 1) if lo <= V.get(s, 0) < hi and S[s, k]]; print(f"   volume {lo:g}-{hi:g}: {len(z)} sides, {np.mean(z) if z else 0:.1f} spells an hour each")
    for nm, L in (("28/28/28 live", (.28, .28, .28)), ("28/20/20", (.28, .20, .20)), ("20/20/20", (.20,) * 3)):
        S = {(s, side, p): spells(Q[s], side, l, B) for s in names for side in (0, 1) for p, l in zip(RUNGS, L)}; R = random.Random(1); J = []
        for c in range(clones):
            off = R.uniform(0, dur) if c else 0.
            for s in (R.sample(names, min(per, len(names))) if clones > 1 else names):
                v = V.get(s, 0.) * (R.uniform(.9, 1.1) if clones > 1 else 1.)
                for side in (0, 1):
                    for p in RUNGS:
                        for x, y in S[s, side, p]:
                            u, w = x - a / 1000 + off, y - a / 1000 + off
                            if u >= dur: u, w = u - dur, w - dur
                            J.append((u, min(w, dur), v, weight(v) * INC[p] / 100, (c, s, side, p)))
        print(f"{nm:14s} wanted {len(J) / dur:5.1f} placements a second |", " | ".join(f"{r}: " + " ".join(f"{queue(J, pc, dur, r)[0]:.0%}" for pc in (7, 14)) for r in ("volume", "weight", "pulls", "value", "oracle")), " (pace 7, 14)")
