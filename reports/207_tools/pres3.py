"""Presence of the cheap ladder in the book when the orders a second are short: who is served first? python pres3.py FROM TO CLONES FAM [markets a clone]
Income weight of a market by its volume (night/cheap/wvol.py). Keys are fixed when a place begins to wait: volume (live), pulls = the pulls of this place in the last 15 minutes, value = weight / (pulls + 0.5), oracle = weight x life."""
import sys, json, collections, random, heapq, calendar, time, os, pickle, numpy as np
from pres import load, spells, RUNGS, INC
CODE = "/tmp/claude-0/s/591621585521/scratchpad/main_code"; sys.path.insert(0, CODE)
VF = "vol.json"
def volumes():
    from pmbot import traps as T
    from pmbot.http import get_json
    import tomllib
    V = json.load(open(VF)) if os.path.exists(VF) else {}
    C = tomllib.load(open(f"{CODE}/config/traps_ingame_live.toml", "rb"))["traps"]
    for m in T.fetch_ingame(get_json, time.time(), 14., 1e9, C["tags"]): V[m["slug"]] = m["vol"]
    json.dump(V, open(VF, "w")); return V
W = ((200, .002), (500, .004), (1000, .009), (2000, .022), (5000, .052), (10000, .085), (20000, .08), (50000, .09), (100000, .2), (1e12, .11))
def weight(v): return next(w for b, w in W if v < b)
RULES = ("volume", "pulls", "value", "oracle")
def queue(J, pace, end, rule, places=10000, delay=0.):
    n, i, t, got, sent = len(J), 0, 0., 0., 0; want = sum((j[1] - j[0]) * j[3] for j in J); H, past, rest = [], {}, []
    while (i < n or H) and t < end:
        while i < n and J[i][0] <= t:
            j = J[i]; r = 0
            if rule in ("pulls", "value"): q = past.get(j[4], ()); r = sum(x > j[0] - 900 for x in q)
            key = (-j[2], 0) if rule == "volume" else (r, -j[2]) if rule == "pulls" else (-j[3] / (r + .5), 0) if rule == "value" else (-j[3] * (j[1] - j[0]), 0)
            heapq.heappush(H, (key, i)); past.setdefault(j[4], collections.deque(maxlen=60)).append(j[1]); i += 1
        while H and J[H[0][1]][1] <= t: heapq.heappop(H)
        while rest and rest[0] <= t: heapq.heappop(rest)
        if not H:
            if i >= n: break
            t = max(t, J[i][0]); continue
        if len(rest) >= places: t = rest[0]; continue
        j = J[heapq.heappop(H)[1]]; got += max(0., j[1] - t - delay) * j[3]; heapq.heappush(rest, j[1]); sent += 1; t += 1 / pace
    return got / want, sent
def jobs(S, names, V, clones, per, a, dur, seed=1):
    R = random.Random(seed); J = []
    for c in range(clones):
        off = R.uniform(0, dur) if c else 0.
        for s in (R.sample(names, min(per, len(names))) if clones > 1 else names):
            v = V.get(s, 0.) * (R.uniform(.9, 1.1) if clones > 1 else 1.); w_ = weight(v)
            for side in (0, 1):
                for p in RUNGS:
                    for x, y in S[s, side, p]:
                        u, w = x - a / 1000 + off, y - a / 1000 + off
                        if u >= dur: u, w = u - dur, w - dur
                        J.append((u, min(w, dur), v, w_ * INC[p] / 100, (c, s, side, p)))
    return sorted(J)
if __name__ == "__main__":
    a, b = (calendar.timegm(time.strptime("2026-12-26 " + x, "%Y-%m-%d %H:%M")) * 1000 for x in sys.argv[1:3]); clones = [int(x) for x in sys.argv[3].split(",")]; fam = sys.argv[4].split(","); per = int(sys.argv[5]) if len(sys.argv) > 5 else 50
    M, Q = load(a, b, fam); B, dur = b / 1000, (b - a) / 1000; V = volumes(); names = sorted(Q); vs = np.array([V.get(s, 0.) for s in names]); print(len(Q), "markets with prices; volume quartiles and 90 %", [round(x) for x in np.quantile(vs, (.25, .5, .75, .9))])
    SL = {L: {(s, side): spells(Q[s], side, L, B) for s in names for side in (0, 1)} for L in (.28, .20)}
    n = sorted((len(v) for v in SL[.28].values() if v), reverse=True); print("sides ever wanted", len(n), "spells", sum(n), "| the busiest 10 % of the sides have", f"{sum(n[:max(1, len(n) // 10)]) / sum(n):.0%} of them")
    for lo, hi in ((0, 1000), (1000, 5000), (5000, 20000), (20000, 1e12)):
        z = [len(SL[.28][s, k]) for s in names for k in (0, 1) if lo <= V.get(s, 0) < hi and SL[.28][s, k]]; print(f"   volume {lo:g} - {hi:g}: {len(z)} sides, {np.mean(z) * 3600 / dur if z else 0:.1f} spells an hour each")
    for c in clones:
        for nm, L in (("28/28/28 live", (.28, .28, .28)), ("28/20/20", (.28, .20, .20)), ("20/20/20", (.20,) * 3)):
            S = {(s, side, p): SL[l][s, side] for s in names for side in (0, 1) for p, l in zip(RUNGS, L)}; J = jobs(S, names, V, c, per, a, dur)
            print(f"{c:4d} games {nm:14s} wanted {len(J) / dur:5.1f} orders a second |", " | ".join(f"{r}: " + " ".join(f"{queue(J, pc, dur, r)[0]:4.0%}" for pc in (7, 14)) for r in RULES), " (7, 14 a second)")
