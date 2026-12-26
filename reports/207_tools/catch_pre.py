"""Falls BEFORE the games against the purchases of the live bot "Ловушки: до матчей" (15 and 5 c, $10 each, 25 c under the best bid, from 48 h to 10 min before the start). python catch_pre.py DIR SINCE(epoch)"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import collections, glob, json, math, pickle, time
import numpy as np
import rule as R
from common import ts
PLAYER = {"points", "rebounds", "assists", "threes", "steals", "blocks", "tennis_completed_match"}
d, SINCE = sys.argv[1], float(sys.argv[2]); I, skip = {}, collections.Counter()
for e in json.load(open(d + "/ev.json")):
    sp = e[0].split("-")[0]
    for m in e[5]:
        s = R.start(e, m); why = "no start" if not s else "player" if m[8] in PLAYER else "fight" if sp in ("ufc", "boxing", "zuffa") else None
        skip[why] += 1
        if s: I[m[0]] = (s, sp, [float(x) for x in m[4]] if m[4] else None, e[1], m[5] or 0, m[8], m[1], why)
ACT = json.load(open("/tmp/claude-0/s/591621585521/scratchpad/own/act_pre.json")); B = collections.defaultdict(list); seen = set()
for y in ACT:
    if y.get("side") != "BUY" or y.get("type", "TRADE") != "TRADE": continue
    k = (y["slug"], y["timestamp"], y["outcome_index"], round(float(y["price"]), 3), round(float(y["size"]), 3))
    if k in seen: continue
    seen.add(k); B[y["slug"], int(y["outcome_index"])].append((float(y["timestamp"]), float(y["price"]), float(y["size"])))
n = 0; out = []
for f in glob.glob(d + "/orders/*.pkl"):
    for c, (z, lv) in pickle.load(open(f, "rb")).items():
        if c not in I: continue
        st, sp, pay, eid, vol, ty, slug, why = I[c]; N = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(N, int); back[o] = np.arange(N); L = {int(back[N - 1 - int(k)]): v for k, v in lv.items()}
        for s in (0, 1):
            sell = (a[:, 1] < .5) == (s == 0); h = np.flatnonzero(sell); h = h[(a[h, 0] >= max(SINCE, st - 48 * 3600)) & (a[h, 0] < st - 600)]; n += len(h)
            if not len(h): continue
            b = np.flatnonzero(~sell); bt = a[b, 0]; bp = a[b, 2] if s == 0 else np.round(1 - a[b, 2], 5)
            t = a[h, 0]; first = a[h, 2] if s == 0 else np.round(1 - a[h, 2], 5); low = a[h, 3] if s == 0 else np.round(1 - a[h, 3], 5); q = a[h, 4]
            for i in range(len(h)):
                j = np.flatnonzero(t[:i + 1] >= t[i]); ref = first[j].max()
                for p in (.15, .05):
                    if ref < p + .25 - .02 - 1e-9 or ref > .985 or low[i] > p - .01 + 1e-9: continue
                    P = L.get(int(h[i])); got = q[i] if first[i] <= p - .01 + 1e-9 else float(P[(P[:, 0] if s == 0 else 1 - P[:, 0]) <= p - .01 + 1e-6, 1].sum()) if P is not None else q[i] * .5
                    if got < 1: continue
                    nxt = [round(float(bp[k]), 2) for k in np.flatnonzero(bt > t[i] + 3)[:4]]
                    m = [x for x in B.get((slug, s), []) if abs(x[0] - t[i]) <= 8 and abs(x[1] - p) < .004]
                    out.append((t[i], p, "S" if first[i] >= p + .18 else "W", sp, slug, s, ref, low[i], got, m, nxt, pay[s] if pay else None, st, why, vol))
print(n, "public sales before the games since", time.strftime("%d %H:%M", time.gmtime(SINCE)), "in", len(I), "markets", dict(skip))
for x in sorted(out): print(time.strftime("%d %H:%M:%S", time.gmtime(x[0])), "BOUGHT" if x[9] else "missed", x[2], f"{x[1]:.2f} was {x[6]:.2f} -> {x[7]:.3f} x {x[8]:.0f}", f"{(x[12] - x[0]) / 3600:.1f} h before", x[4][:60], "side", x[5], x[13] or "", f"vol {x[14]:.0f} next buyers {x[10]}", "" if x[11] is None else f"paid {x[11]:g}")
