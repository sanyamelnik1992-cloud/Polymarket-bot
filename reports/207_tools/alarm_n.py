"""Alarm of the match, second version: N different markets of one match jump within a second (best bid of a side >= 8 cents under what it was a second before). How often does it ring, and which purchases of the three ladders
would it have kept away? Recording of rec_play.py, exchange milliseconds. python alarm_n.py HH:MM [HH:MM] [list] [sport=soccer] [drop=0.08] [off=10]     off = seconds without bids after the last jump"""
import sys, time, calendar, collections, math, re, numpy as np
import ms_load
from sport_grp import grp
DAY = next((a for a in sys.argv[1:] if len(a) == 10 and a[4] == "-"), "2026-12-26"); HM = [a for a in sys.argv[1:] if ":" in a]; sec = lambda h: calendar.timegm(time.strptime(f"{DAY} {h}", "%Y-%m-%d %H:%M")) * 1000
SINCE = sec(HM[0]); UNTIL = sec(HM[1]) if len(HM) > 1 else 1e18; opt = lambda k, d: next((a.split("=")[1] for a in sys.argv[1:] if a.startswith(k + "=")), d)
DROP, SPORT, OFF, PULL = float(opt("drop", .08)), opt("sport", "soccer"), float(opt("off", 10)) * 1000, float(opt("pull", 130)); NS = (1, 2, 3, 4, 5, 6, 8)
def game(s):
    m = re.match(r"^(.*?-\d{4}-\d\d-\d\d)", s); return m.group(1) if m else s
def bids(q, s): return np.where(q[:, 1] > 0, q[:, 1], 0.) if s == 0 else np.where((q[:, 2] > 0) & (q[:, 2] < 1), 1 - q[:, 2], 0.)
def jolts(t, b):
    """ms of every quote at which the bid is DROP under what it was a second before"""
    i = np.searchsorted(t, t - 1000, "right") - 1; was = np.where(i >= 0, b[np.maximum(i, 0)], 0.); m = np.maximum.accumulate(np.zeros(1)) if not len(b) else None
    return t[(i >= 0) & (was >= .12) & (b <= was - DROP + 1e-9)]
RUNG = {.02: ("cheap", 6., .40, .28), .03: ("cheap", 8., .40, .28), .06: ("cheap", 10., .40, .28), .12: ("mid", 5., .42, .40), .20: ("mid", 5., .50, .48), .30: ("top", 1.5, .50, .48), .40: ("top", 2., .60, .58), .50: ("top", 2.5, .70, .68), .60: ("top", 3., .80, .78)}
def orders(k, s):
    g = collections.OrderedDict()
    for ms, side, act, p, n, _ in T.get(k, ()):
        if (side == s and act == "S") or (side != s and act == "B"): g.setdefault((ms, side, act), []).append((p if side == s else round(1 - p, 4), n))
    return [(k_[0], max(p for p, _ in v), min(p for p, _ in v), sum(n for _, n in v), v) for k_, v in g.items()]
if __name__ == "__main__":
    M, Q, T = ms_load.load(SINCE / 1000); G = collections.defaultdict(list)
    for k, m in M.items():
        if k in Q and (("nba" if m[3] == "nba" else grp(m[0].split("-")[0]).replace("soccer+rest", "soccer")) == SPORT): G[game(m[0]), k[1]].append(k)
    rows, hours, rings = [], 0., collections.Counter(); nm = []
    for g, ks in G.items():
        J, B = [], {}
        for i, k in enumerate(ks):
            q = np.array(Q[k], float); q = q[(q[:, 0] >= SINCE - 60000) & (q[:, 0] < UNTIL)]
            if len(q) < 2: continue
            t = q[:, 0]; B[k] = (t, bids(q, 0), bids(q, 1)); J += [(x, i) for s in (0, 1) for x in jolts(t, B[k][1 + s]) if x >= SINCE]
        if not B: continue
        t0, t1 = min(v[0][0] for v in B.values()), max(v[0][-1] for v in B.values()); hours += (t1 - max(t0, SINCE)) / 3.6e6; nm.append((g[0], len(B), (t1 - t0) / 3.6e6)); J.sort(); R = {n: [] for n in NS}; last = {}; w = collections.deque(); cnt = collections.Counter()
        for x, i in J:
            w.append((x, i)); cnt[i] += 1
            while w[0][0] < x - 1000:
                cnt[w[0][1]] -= 1
                if not cnt[w[0][1]]: del cnt[w[0][1]]
                w.popleft()
            for n in NS:
                if len(cnt) >= n:
                    if R[n] and x - R[n][-1][1] < OFF: R[n][-1][1] = x
                    else: R[n].append([x, x]); rings[n] += 1
        for k, (t, b0, b1) in B.items():
            for s, b in ((0, b0), (1, b1)):
                O = [o for o in orders(k, s) if SINCE <= o[0] < UNTIL]
                if not O: continue
                res = b[-1]
                for p, (lad, usd, line, pull) in RUNG.items():
                    got = -1e18; lastbreak = None; pull -= 1e-9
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
                        al = {n: next((o[0] - r[0] for r in reversed(R[n]) if r[0] <= o[0]), 9e9) if any(r[0] <= o[0] - PULL and o[0] <= r[1] + OFF for r in R[n]) else None for n in NS}
                        rows.append((o[0], lad, p, d, z * p, z * ((1. if res > .9 else 0. if res < .1 else res) - p), al, M[k][0], s))
    print(f"{len(nm)} matches, {hours:.1f} match-hours; rings per match-hour:", " ".join(f"N={n}: {rings[n] / hours if hours else 0:.1f}" for n in NS))
    for lad in ("cheap", "mid", "top"):
        A = [r for r in rows if r[1] == lad]
        for nm_, f in (("first orders and those within 100 ms (nobody can pull)", lambda r: r[3] is None or r[3] <= 100), ("later than 100 ms", lambda r: r[3] is not None and r[3] > 100)):
            X = [r for r in A if f(r)]
            if X: print(f"{lad:5s} {nm_:56s} {len(X):3d} ${sum(r[4] for r in X):6.1f} -> {sum(r[5] for r in X):+7.1f} | kept away by the alarm: " + " ".join(f"N={n}: {sum(r[6][n] is not None for r in X)} ({sum(r[5] for r in X if r[6][n] is not None):+.1f})" for n in NS))
    if "list" in sys.argv:
        for r in sorted(rows): print(time.strftime("%H:%M:%S", time.gmtime(r[0] / 1000)), f"{int(r[0]) % 1000:03d} {r[7][:52]:52s} side {r[8]} {r[2]:.2f}", "S      " if r[3] is None else f"W {r[3]:4.0f}", f"${r[4]:4.1f} -> {r[5]:+6.1f} | rang ms before:", " ".join("-" if r[6][n] is None else f"{r[6][n]:.0f}" for n in NS))
    if "size" in sys.argv:
        z = sorted(v[1] for v in nm); print("markets with quotes a match: smallest", z[0], "quarter", z[len(z) // 4], "median", z[len(z) // 2], "three quarters", z[3 * len(z) // 4], "most", z[-1]); print([x for x in sorted(nm, key=lambda v: -v[1])][:12])
