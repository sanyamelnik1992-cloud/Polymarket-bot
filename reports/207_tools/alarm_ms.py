"""Alarm of the game: how long before an order reaches our dear bids did the best prices of ANOTHER market of the same game fall? Recording of rec_play.py, exchange milliseconds.
A fall = the best bid of a side is >= DROP under its level of 1.5 s before (that level stood for >= 1 s). python alarm_ms.py [day HH:MM] [list]"""
import sys, time, calendar, collections, math, re, numpy as np
import ms_load
from sport_grp import grp
DAY = next((a for a in sys.argv[1:] if len(a) == 10 and a[4] == "-"), "2026-12-26"); HM = next((a for a in sys.argv[1:] if ":" in a), None); SINCE = calendar.timegm(time.strptime(f"{DAY} {HM}", "%Y-%m-%d %H:%M")) * 1000 if HM else 0
DROP = next((float(a[5:]) for a in sys.argv[1:] if a.startswith("drop=")), .08); SPORT = next((a[6:] for a in sys.argv[1:] if a.startswith("sport=")), "soccer")
M, Q, T = ms_load.load(SINCE / 1000 if SINCE else 0)
def game(s):
    m = re.match(r"^(.*?-\d{4}-\d\d-\d\d)", s); return m.group(1) if m else s
def bids(q, s): return np.where(q[:, 1] > 0, q[:, 1], 0.) if s == 0 else np.where((q[:, 2] > 0) & (q[:, 2] < 1), 1 - q[:, 2], 0.)
def falls(t, b):
    """ms of every first moment at which the bid is DROP under what it was 1.5 s before (then nothing for 3 s)"""
    i = np.searchsorted(t, t - 1500, "right") - 1; ok = i >= 0; was = np.where(ok, b[np.maximum(i, 0)], 0.); k = np.flatnonzero(ok & (was >= .12) & (b <= was - DROP + 1e-9)); out, last = [], -1e18
    for j in k:
        if t[j] - last >= 3000: out.append(t[j])
        last = t[j]
    return out
def orders(k, s):
    g = collections.OrderedDict()
    for ms, side, act, p, n, _ in T.get(k, ()):
        if (side == s and act == "S") or (side != s and act == "B"): g.setdefault((ms, side, act), []).append((p if side == s else round(1 - p, 4), n))
    return [(k_[0], max(p for p, _ in v), min(p for p, _ in v), sum(n for _, n in v), v) for k_, v in g.items()]
RUNG = {.12: (5., .42), .20: (5., .50), .30: (5., .50), .40: (5., .60), .50: (2.5, .70), .60: (3., .80)}
G = collections.defaultdict(list)
for k, m in M.items():
    if k in Q and (("nba" if m[3] == "nba" else grp(m[0].split("-")[0]).replace("soccer+rest", "soccer")) == SPORT): G[game(m[0]), k[1]].append(k)
rows, hours, alarms = [], 0., 0; F = {}
for g, ks in G.items():
    A = []
    for k in ks:
        q = np.array(Q[k], float); t = q[:, 0]
        for s in (0, 1): A += [(x, k) for x in falls(t, bids(q, s)) if x >= SINCE]
    A.sort(); F[g] = A; at = np.array([x[0] for x in A]); 
    if len(A): 
        tq = [np.array(Q[k])[:, 0] for k in ks]; hours += (max(x[-1] for x in tq) - max(SINCE, min(x[0] for x in tq))) / 3.6e6; z = np.diff(at); alarms += 1 + int((z > 10000).sum())
    for k in ks:
        q = np.array(Q[k], float); t = q[:, 0]
        for s in (0, 1):
            O = [o for o in orders(k, s) if o[0] >= SINCE]
            if not O: continue
            b = bids(q, s); res = b[-1]
            for p, (usd, line) in RUNG.items():
                pull = line - .02 - 1e-9; got = -1e18; lastbreak = None
                for o in O:
                    if o[2] > p + 1e-9 or got > o[0] - 6e5: continue
                    i = np.searchsorted(t, o[0], "left") - 1
                    if i < 0: continue
                    j = i
                    while j >= 0 and b[j] < pull and t[i] - t[j] < 3000: j -= 1
                    if j < 0 or b[j] < pull: continue
                    fell = t[j + 1] if j < i else None; a = j
                    while a >= 0 and b[a] >= pull and t[j] - t[a] < 60000: a -= 1
                    x = np.flatnonzero(b[a + 1:j + 1] >= line - 1e-9); up = t[a + 1 + x[0]] if len(x) else None
                    if up is None or (fell or o[0]) - up < 3150: continue
                    d = None if fell is None else o[0] - fell
                    if d is not None and (d > 2000 or lastbreak == fell): continue
                    lastbreak = fell; under = sum(n for pr, n in o[4] if pr <= p + 1e-9); z = min(max(5, math.floor(usd / p + 1e-9)), under)
                    if z < 1: continue
                    if d is None: got = o[0]
                    e = np.searchsorted(at, o[0], "left") if len(A) else 0; lead = None
                    for w in range(e - 1, -1, -1):
                        if o[0] - A[w][0] > 4000: break
                        if A[w][1] != k: lead = o[0] - A[w][0]
                    rows.append((p, d, lead, z * p, z * (1. if res > .9 else 0. if res < .1 else res) - z * p, o[0], M[k][0], s, o[1], o[2], o[3]))
print(SPORT, len(G), "games,", round(hours, 1), "game hours,", alarms, "alarms =", round(alarms / max(hours, .01), 1), "an hour of a game;", len(rows), "purchases")
def show(name, R): print(f"  {name:44s} {len(R):4d} ${sum(r[3] for r in R):7.1f} -> {sum(r[4] for r in R):+8.1f}")
for ps, name in (((.12, .20), "12-20 c"), ((.30, .40), "30-40 c"), ((.50, .60), "50-60 c")):
    for kind, R in (("S", [r for r in rows if r[0] in ps and r[1] is None]), ("W", [r for r in rows if r[0] in ps and r[1] is not None])):
        show(f"{name} {kind} all", R); show("    no fall elsewhere in the 4 s before", [r for r in R if r[2] is None]); show("    a fall elsewhere < 150 ms before", [r for r in R if r[2] is not None and r[2] < 150]); show("    a fall elsewhere >= 150 ms before", [r for r in R if r[2] is not None and r[2] >= 150])
if "list" in sys.argv:
    for r in sorted(rows, key=lambda r: r[5]): print(time.strftime("%d %H:%M:%S", time.gmtime(r[5] / 1000)), f"{int(r[5]) % 1000:03d} {r[6][:52]:52s} side {r[7]} {r[0]:.2f}", "S      " if r[1] is None else f"W {r[1]:4.0f} ms", "| elsewhere: " + ("no fall" if r[2] is None else f"{r[2]:5.0f} ms before"), f"| order {r[8]:.2f}..{r[9]:.2f} x {r[10]:.0f}; ${r[3]:.1f} -> {r[4]:+.1f}")
