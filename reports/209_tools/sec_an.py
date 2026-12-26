"""Second by second around 16:20: our bids removed / placed in all markets, and every event of one market.  python sec_an.py HH:MM:SS HH:MM:SS slugpart"""
import collections, glob, gzip, sys, time, calendar
day = "2026-12-26 "; a, b = (calendar.timegm(time.strptime(day + x, "%Y-%m-%d %H:%M:%S")) * 1000 for x in sys.argv[1:3]); W = sys.argv[3]
SZ = {.06: 166, .03: 266, .02: 300, .20: 25, .12: 41}; M, lev, rem, add, ev, mk = {}, {}, collections.Counter(), collections.Counter(), [], collections.defaultdict(set)
t = lambda ms: time.strftime("%H:%M:%S", time.gmtime(ms / 1000)) + f".{int(ms % 1000):03d}"
for f in sorted(glob.glob("data/*.gz")):
    try:
        for l in gzip.open(f, "rt"):
            x = l.rstrip("\n").split(",")
            if x[0] == "m": M[f, int(x[1])] = x[2]; continue
            ms, i = float(x[2]), (f, int(x[3]))
            if ms > b: break
            if x[0] == "l":
                s, p, q = int(x[4]), float(x[5]), float(x[6]); k = (i, s, p); o = lev.get(k, 0.); lev[k] = q; n = SZ[p]
                if ms >= a and p in (.06, .03, .02):
                    if abs(q - o - n) < .6: add[int(ms // 1000)] += 1
                    elif abs(o - q - n) < .6: rem[int(ms // 1000)] += 1; mk[int(ms // 1000)].add(M[i][:22])
                if ms >= a - 5000 and W in M[i]: ev.append(f"   {t(ms)} side {s} level {p}: {o:g} -> {q:g}")
            elif x[0] == "b" and ms >= a - 5000 and W in M[i]: ev.append(f"   {t(ms)} best Yes {x[4]} / {x[5]}")
    except EOFError: pass
for s in range(int(a // 1000), int(b // 1000)): print(time.strftime("%H:%M:%S", time.gmtime(s)), "removed", rem[s], "placed", add[s], "games", len(mk[s]))
print("\n".join(ev[:70]))
