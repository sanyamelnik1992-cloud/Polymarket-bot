"""How many orders does a pull line cost? Placements a minute and game (three rungs) on the recorded best prices: a side gets its bids at >= .40, loses them under L; waits `calm` seconds at >= .40 before the bids go in again.
python flick.py FROM(HH:MM) TO(HH:MM) [fam]"""
import glob, gzip, sys, zlib, collections, time, calendar
a, b = (calendar.timegm(time.strptime("2026-12-26 " + x, "%Y-%m-%d %H:%M")) * 1000 for x in sys.argv[1:3]); fam = sys.argv[3] if len(sys.argv) > 3 else "soccer"
M, S, N, G = {}, {}, collections.Counter(), collections.defaultdict(set); LINES = (.38, .28, .20, .14, .10)
for f in sorted(glob.glob("data/*.csv.gz")):
    t0 = int(f.split(".")[1])
    if t0 * 1000 > b or t0 * 1000 < a - 5400000: continue
    IX = {}
    for l in zlib.decompressobj(31).decompress(open(f, "rb").read()).split(b"\n")[:-1]:
        if l[:2] == b"m,": x = l.decode().split(","); IX[x[1]] = (x[2], float(x[3]), x[5], x[6]); continue
        if l[:2] != b"q,": continue
        x = l.split(b","); t = int(x[1]); m = IX.get(x[3].decode())
        if not m or m[2] != fam or t < m[1] * 1000 or t > b: continue
        bid, ask = float(x[4]), float(x[5])
        for s, p in ((0, bid), (1, round(1 - ask, 4))):
            for L in LINES:
                k = (m[0], s, L); on = S.get(k, False)
                if not on and .40 <= p <= .985:
                    S[k] = True
                    if t >= a: N[L] += 1; G[L].add(m[3])
                elif on and p < L: S[k] = False
        if t >= a: G["all"].add(m[3])
mins = (b - a) / 60000; g = len(G["all"]) or 1
print(f"{fam} {sys.argv[1]}-{sys.argv[2]}: {g} events"); [print(f"  pulled under {L:.2f}: {N[L]} placements of a side = {N[L] / mins / g:.2f} a minute and event, x3 rungs {3 * N[L] / mins / g:.1f}") for L in LINES]
