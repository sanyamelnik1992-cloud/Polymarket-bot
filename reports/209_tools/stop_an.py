"""How many of our bids stand (by our sizes), every 20 s, and what happened in one market.  python stop_an.py HH:MM HH:MM slugpart"""
import collections, glob, gzip, sys, time, calendar
day = "2026-12-26 "; a, b = (calendar.timegm(time.strptime(day + x, "%Y-%m-%d %H:%M")) * 1000 for x in sys.argv[1:3]); W = sys.argv[3]
SZ = {.06: 166, .03: 266, .02: 300, .20: 25, .12: 41}; M, lev, have = {}, {}, collections.Counter(); nxt = a; ev = []
for f in sorted(glob.glob("data/*.gz")):
    try:
        for l in gzip.open(f, "rt"):
            x = l.rstrip("\n").split(",")
            if x[0] == "m": M[f, int(x[1])] = x[2]; continue
            ms, i = float(x[2]), (f, int(x[3]))
            if ms > b: break
            while nxt <= ms:
                print(time.strftime("%H:%M:%S", time.gmtime(nxt / 1000)), " ".join(f"{p}:{have[p]}" for p in SZ)) if nxt >= a else None; nxt += 20000
            if x[0] == "l":
                s, p, q = int(x[4]), float(x[5]), float(x[6]); k = (i, s, p); o = lev.get(k, 0.); lev[k] = q; n = SZ[p]
                if abs(q - o - n) < .6: have[p] += 1
                elif abs(o - q - n) < .6: have[p] -= 1
                if a <= ms and W in M[i]: ev.append(f"{time.strftime('%H:%M:%S', time.gmtime(ms / 1000))}.{int(ms % 1000):03d} {M[i][-32:]} side {s} level {p}: {o:g} -> {q:g}")
            elif x[0] == "b" and a <= ms and W in M[i]: ev.append(f"{time.strftime('%H:%M:%S', time.gmtime(ms / 1000))}.{int(ms % 1000):03d} {M[i][-32:]} best Yes {x[4]} / {x[5]}")
    except EOFError: pass
print("\n".join(ev[:int(sys.argv[4]) if len(sys.argv) > 4 else 60]))
