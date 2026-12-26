"""From the fall of the best price to the empty place of our bid, on the exchange's own clock. Our bids are known by their sizes: 166 at 6 c, 266 at 3, 300 at 2 (cheap ladder, pulled under 28 c), 25 at 20 (under 48 c), 41 at 12 (under 40 c).
python lvl_an.py [FROM HH:MM] [TO HH:MM] [list]"""
import collections, glob, gzip, sys, time, calendar, numpy as np
A = [x for x in sys.argv[1:] if ":" in x]; day = time.strftime("%Y-%m-%d ", time.gmtime()); a, b = ((calendar.timegm(time.strptime(day + x, "%Y-%m-%d %H:%M")) * 1000 for x in A) if len(A) == 2 else (0, 9e18))
SZ = {.06: (166, .28, "cheap"), .03: (266, .28, "cheap"), .02: (300, .28, "cheap"), .20: (25, .48, "middle"), .12: (41, .40, "middle")}
M, best, lev, stand, wait, out, place = {}, {}, {}, {}, {}, [], collections.Counter(); lost = collections.Counter(); t0 = t1 = 0; born = {}
for f in sorted(glob.glob("data/*.gz")):
    try:
        for l in gzip.open(f, "rt"):
            x = l.rstrip("\n").split(",")
            if x[0] == "m": M[f, int(x[1])] = (x[2], float(x[3]), x[5]); continue
            ms, i = float(x[2]), (f, int(x[3]))
            if not a <= ms < b: 
                if x[0] == "l": lev[i, int(x[4]), float(x[5])] = float(x[6])
                continue
            t0 = t0 or ms; t1 = ms
            if x[0] == "b":
                bd, ak = float(x[4] or 0), float(x[5] or 1); ak = ak or 1.
                for s, v in ((0, bd), (1, 1 - ak)):
                    old = best.get((i, s)); best[i, s] = v
                    for p, (n, line, who) in SZ.items():
                        k = (i, s, p)
                        if v < line - 1e-9:
                            if stand.get(k) and k not in wait: wait[k] = ms
                        elif k in wait:
                            if ms - wait[k] < 60: lost["back within 60 ms"] += 1
                            else: lost["back later, bid still there"] += 1
                            wait.pop(k)
            else:
                s, p, q = int(x[4]), float(x[5]), float(x[6]); k = (i, s, p); n, line, who = SZ[p]; o = lev.get(k, 0.); lev[k] = q
                if abs(q - o - n) < .6: stand[k] = ms; born[k] = ms; place[who, p] += 1
                elif abs(o - q - n) < .6 and stand.get(k):
                    stand[k] = 0
                    if k in wait: out.append((ms - wait[k], who, p, wait[k], M[i][0], M[i][2], wait[k] - born.get(k, 0))); wait.pop(k)
                    else: place["gone without a fall", who] += 1
    except EOFError: pass
print(f"{(t1 - t0) / 6e4:.0f} minutes, {len(M)} markets; bids seen placed", dict(place), "|", dict(lost), "| still waiting", len(wait))
import pickle; pickle.dump(out, open("pulls.pkl", "wb"))
for who in ("cheap", "middle"):
    v = np.array([x[0] for x in out if x[1] == who])
    if len(v): print(f"{who:7s} {len(v):5d} pulls after a fall, ms: median {np.median(v):.0f}, 75 % {np.quantile(v, .75):.0f}, 90 % {np.quantile(v, .9):.0f}, 95 % {np.quantile(v, .95):.0f}, 99 % {np.quantile(v, .99):.0f}, worst {v.max():.0f}; within 100 ms {np.mean(v <= 100):.0%}, 200 {np.mean(v <= 200):.0%}, 500 {np.mean(v <= 500):.0%}, 1000 {np.mean(v <= 1000):.0%}")
for p in (.06, .03, .02, .20, .12):
    v = np.array([x[0] for x in out if x[2] == p])
    if len(v): print(f"   {p:.2f}: {len(v):5d} pulls, median {np.median(v):.0f}, 90 % {np.quantile(v, .9):.0f}, 95 % {np.quantile(v, .95):.0f}, 99 % {np.quantile(v, .99):.0f}, over 300 ms {np.mean(v > 300):.1%}, over 1 s {np.mean(v > 1000):.1%}")
T = collections.defaultdict(list)
for x in out: T[int(x[3] // 300000)].append(x[0])
for k, v in sorted(T.items()): print(time.strftime("%H:%M", time.gmtime(k * 300)), len(v), "pulls, median", int(np.median(v)), "95 %", int(np.quantile(v, .95)), "worst", int(max(v)))
if "list" in sys.argv:
    for x in sorted(out, reverse=True)[:25]: print(time.strftime("%H:%M:%S", time.gmtime(x[3] / 1000)), int(x[0]), "ms", x[1], x[2], x[4])

# why late? the size of the burst (our pulls whose fall came within the second before) and the age of the bid when the price fell; only the sizes nobody else uses
Z = sorted((x for x in out if x[2] in (.06, .03, .12)), key=lambda x: x[3]); F = np.array([x[3] for x in Z]); d = np.array([x[0] for x in Z]); old = np.array([x[6] for x in Z]); fam = np.array([x[5] for x in Z])
if len(Z) > 50:
    burst = np.arange(len(F)) - np.searchsorted(F, F - 1000) + 1
    for nm, g in (("burst 1 - 5", burst <= 5), ("6 - 15", (burst > 5) & (burst <= 15)), ("16 - 40", (burst > 15) & (burst <= 40)), ("over 40", burst > 40), ("bid younger than 0.5 s", old < 500), ("0.5 - 3 s", (old >= 500) & (old < 3000)), ("older", old >= 3000), ("soccer", fam == "soccer"), ("esports", fam == "esports")):
        if g.sum() > 5: print(f"   {nm:24s} {g.sum():5d} pulls, median {np.median(d[g]):.0f}, 90 % {np.quantile(d[g], .9):.0f}, 99 % {np.quantile(d[g], .99):.0f}, over 300 ms {np.mean(d[g] > 300):.1%}, over 700 ms {np.mean(d[g] > 700):.1%}")
