"""How often do the bids of a weather ladder on "No" have to be placed and pulled? By number of markets (the busiest), poll every POLL s or stream; from the recording. python flick_wx.py"""
import collections, glob, gzip, json, sys, time, numpy as np, httpx
Q, M = collections.defaultdict(list), {}; run = -1; T = []
for f in sorted(glob.glob("data/*.gz")):
    try:
        for l in gzip.open(f, "rt"):
            x = l.rstrip("\n").split(",")
            if x[0] == "m": M[f, int(x[1])] = x[2]
            elif x[0] == "q" and (f, int(x[2])) in M: Q[M[f, int(x[2])]].append((int(x[1]), float(x[3]), float(x[4])))
            elif x[0] == "t" and (f, int(x[2])) in M: T.append((int(x[1]), M[f, int(x[2])], int(x[3]), x[4], float(x[5]), float(x[6]), int(x[7])))
    except EOFError: pass
al = sorted(t for v in Q.values() for t, _, _ in v); seg = []; a = al[0]
for u, v in zip(al, al[1:]):
    if v - u > 60000: seg.append((a, u)); a = v
seg.append((a, al[-1])); H = sum(b - a for a, b in seg) / 3.6e6; print(len(Q), "markets with quotes,", len(al), "changes of the best price,", len(T), "trades,", round(H, 2), "hours", [(time.strftime("%H:%M", time.gmtime(a / 1000)), time.strftime("%H:%M", time.gmtime(b / 1000))) for a, b in seg])
print("changes of the best price a second", round(len(al) / H / 3600, 1), "| the busiest 750 markets by changes:", round(sum(sorted((len(v) for v in Q.values()), reverse=True)[:750]) / H / 3600, 1))
V = {}
c = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=20); sl = list(Q)
for i in range(0, len(sl), 40):
    r = c.get("https://gamma-api.polymarket.com/markets", params=[("slug", s) for s in sl[i:i + 40]] + [("limit", 50)])
    for m in r.json() if r.status_code == 200 else []: V[m["slug"]] = float(m.get("volumeNum") or 0)
json.dump(V, open("vol.json", "w")); R = sorted(Q, key=lambda s: -V.get(s, 0)); RUNGS = (.20, .12, .06, .03)
for N in (250, 500, 750, 1000, 1500):
    for poll in (0, 1000):
        pl = pu = 0; rest = collections.Counter()
        for s in R[:N]:
            q = Q[s]
            for a, b in seg:
                z = [(t, 1 - ask if ask > 0 else 0.) for t, _, ask in q if a <= t <= b]
                if not z: continue
                if poll:
                    ts = np.arange(a, b, poll); tt = np.array([t for t, _ in z]); vv = np.array([v for _, v in z]); i = np.searchsorted(tt, ts, "right") - 1; z = [(int(t), vv[k]) for t, k in zip(ts, i) if k >= 0]
                for p in RUNGS:
                    line = max(p + .2, .23); on, since, tot = False, None, 0
                    for t, v in z:
                        if on and v < line - .02 - 1e-9: on, since = False, None; pu += 1
                        elif not on:
                            if v >= line - 1e-9:
                                since = since or t
                                if t - since >= 3000: on = True; pl += 1
                            else: since = None
                    rest[p] += on
        print(f"{N:5d} markets, {'stream' if not poll else 'asked each second'}: bids resting now {sum(rest.values())} {dict(rest)}; placed {pl / H / 3600:.2f} a second, pulled {pu / H / 3600:.2f}")
