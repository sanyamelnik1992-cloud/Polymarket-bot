"""How many orders does the pull line of each ladder cost? Placements per game and minute on the recorded best prices for the rungs of the middle and the upper ladder: a bid goes in at best >= p + gap (3 s of calm), leaves under p + gap - slack.
python flick_top.py FROM(HH:MM) TO(HH:MM) fam"""
import glob, sys, zlib, collections, time, calendar
a, b = (calendar.timegm(time.strptime("2026-12-26 " + x, "%Y-%m-%d %H:%M")) * 1000 for x in sys.argv[1:3]); fam = sys.argv[3]
DS = {"mid": ((.12, .42), (.20, .50)), "top": ((.30, .50), (.40, .60), (.50, .70), (.60, .80))}; SL = (.02, .04, .06, .08, .10, .12, .15)
N, G, S = collections.Counter(), set(), {}
for f in sorted(glob.glob("data/*.csv.gz")):
    t0 = int(f.split(".")[1])
    if t0 * 1000 > b or t0 * 1000 < a - 5400000: continue
    IX = {}
    for l in zlib.decompressobj(31).decompress(open(f, "rb").read()).split(b"\n")[:-1]:
        if l[:2] == b"m,": x = l.decode().split(","); IX[x[1]] = (x[2], float(x[3]), x[5], x[6]); continue
        if l[:2] != b"q,": continue
        x = l.split(b","); t = int(x[1]); m = IX.get(x[3].decode())
        if not m or m[2] != fam or t < m[1] * 1000 or t > b: continue
        if fam == "soccer" and (t / 1000 - m[1]) / 60 > 90: continue
        bid, ask = float(x[4]), float(x[5])
        if t >= a: G.add(m[3])
        for s, p in ((0, bid), (1, round(1 - ask, 4))):
            for lad, D in DS.items():
                for r, lo in D:
                    for w in SL:
                        k = (m[0], s, r, w); z = S.get(k)            # None = no bid, number = the moment the side came over the line, True = resting
                        if z is True:
                            if p < lo - w - 1e-9: S[k] = None
                        elif lo - 1e-9 <= p <= .985:
                            if z is None: S[k] = t
                            elif t - z >= 3000:
                                S[k] = True
                                if t >= a: N[lad, w] += 1
                        else: S[k] = None
mins = (b - a) / 60000; g = len(G) or 1
print(f"{fam} {sys.argv[1]}-{sys.argv[2]}: {g} events")
for lad in DS: print("  ", lad, " | ".join(f"slack {w:.2f}: {N[lad, w] / mins / g:5.2f} a minute and event ({N[lad, w] / max(1, N[lad, .02]):.0%})" for w in SL))
