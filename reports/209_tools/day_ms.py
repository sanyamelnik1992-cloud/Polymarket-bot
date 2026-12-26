"""The day in milliseconds: every fall that could have reached the three live ladders (recording of rec_play.py), which of them we really bought, and what each kind made. python day_ms.py FROM TO [list] [pull=120]
S = an order that ran through the book while the best price still held our line; W = a later one, so many ms after the best price fell under the line. We get S and the W that come before our pull is done."""
import sys, os, json, time, calendar, collections, math, re, numpy as np, httpx
import ms_load
from sport_grp import grp
HM = [a for a in sys.argv[1:] if ":" in a]; sec = lambda h: calendar.timegm(time.strptime("2026-12-" + (h if h[2] == " " else "26 " + h), "%Y-%m-%d %H:%M")) * 1000; A, Z = sec(HM[0]), sec(HM[1]); PULL = next((float(a[5:]) for a in sys.argv if a.startswith("pull=")), 120.)
RUNG = {.02: ("cheap", 6., .40, .28, 1e6), .03: ("cheap", 8., .40, .28, 1e6), .06: ("cheap", 10., .40, .28, 1e6), .12: ("mid", 5., .42, .40, 1e5), .20: ("mid", 5., .50, .48, 1e5), .30: ("top", 1.5, .50, .48, 1e5), .40: ("top", 2., .60, .58, 1e5), .50: ("top", 2.5, .70, .68, 1e5), .60: ("top", 3., .80, .78, 1e5)}
OUT = ("nba", "ufc", "boxing", "zuffa", "mlb", "mma"); HALF = ("first-half", "halftime", "1h-")
def bids(q, s): return np.where(q[:, 1] > 0, q[:, 1], 0.) if s == 0 else np.where((q[:, 2] > 0) & (q[:, 2] < 1), 1 - q[:, 2], 0.)
def main():
    M, Q, T = ms_load.load(A / 1000 - 300); rows = []; START = {}; B = collections.defaultdict(list); f = "../own/act.json"
    if os.path.exists(f):
        for y in json.load(open(f)):
            if y.get("side") == "BUY": B[y["slug"], int(y["outcome_index"])].append((float(y["timestamp"]), round(float(y["price"]), 3), float(y["size"])))
    ours = lambda slug, s, p, ms: any(-2 <= b[0] - ms / 1000 <= 9 and abs(b[1] - p) < .004 for b in B.get((slug, s), []))
    for k, m in M.items():
        sp0 = m[0].split("-")[0]
        if k not in Q or k not in T or m[3] in OUT or sp0 in OUT or "tennis_completed" in (m[2] or ""): continue
        sp = grp(sp0).replace("soccer+rest", "soccer"); q = np.array(Q[k], float); t = q[:, 0]; st = float(m[1] or 0) * 1000; START[m[0]] = st
        for s in (0, 1):
            g = collections.OrderedDict()
            for ms, side, act, p, n, _ in T[k]:
                if A <= ms < Z and ms >= st and ((side == s and act == "S") or (side != s and act == "B")): g.setdefault((ms, side, act), []).append((p if side == s else round(1 - p, 4), n))
            if not g: continue
            b = bids(q, s)
            for p, (lad, usd, line, pull, cap) in RUNG.items():
                got = -1e18; lastbreak = None
                for (ms, _, _), v in g.items():
                    low = min(x for x, _ in v)
                    if low > p + 1e-9 or got > 0: continue
                    i = np.searchsorted(t, ms, "left") - 1
                    if i < 0: continue
                    j = i
                    while j >= 0 and b[j] < pull - 1e-9 and t[i] - t[j] < 3000: j -= 1
                    if j < 0 or b[j] < pull - 1e-9: continue
                    fell = t[j + 1] if j < i else None; a = j
                    while a >= 0 and b[a] >= pull - 1e-9 and t[j] - t[a] < 60000: a -= 1
                    x = np.flatnonzero(b[a + 1:j + 1] >= line - 1e-9); up = t[a + 1 + x[0]] if len(x) else None
                    if up is None or (fell or ms) - up < 3150: continue
                    d = None if fell is None else ms - fell
                    if d is not None and (d > 2000 or lastbreak == fell): continue
                    lastbreak = fell; under = sum(n for pr, n in v if pr <= p - (0. if ours(m[0], s, p, ms) else .001) + 1e-9); z = min(max(5, math.floor(usd / p + 1e-9)), under)
                    if z < 1: continue
                    if d is None or d <= PULL: got = ms
                    minute = (ms - st) / 60000; cut = sp == "soccer" and minute >= (35 if any(h in m[0] for h in HALF) else 90)
                    rows.append([ms, lad, p, d, z, sp, m[0], s, minute, cut, None, max(x for x, _ in v), low])
    rows.sort(key=lambda r: (r[0], str(r[1:4]))); sl = sorted({r[6] for r in rows}); R = {}; c = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=20)
    for i in range(0, len(sl), 20):
        for cl in ("true", "false"):
            r = c.get("https://gamma-api.polymarket.com/markets", params=[("slug", x) for x in sl[i:i + 20]] + [("closed", cl), ("limit", 50)])
            for m in (r.json() if r.status_code == 200 else []): R[m["slug"]] = ([float(x) for x in json.loads(m.get("outcomePrices") or "[]")] or [.5, .5], bool(m.get("closed")), float(m.get("volumeNum") or 0))
    for r in rows:
        o = R.get(r[6]); r.append(o); r[10] = r[4] * ((o[0][r[7]] if o else .5) - r[2]); r.append(ours(r[6], r[7], r[2], r[0]))
    return rows
if __name__ == "__main__":
    rows = main(); no = [r for r in rows if r[13] is None or not r[13][1]]; print(len(rows), "rungs hit;", len(no), "in markets without a result yet (counted at the last price)")
    for lad in ("cheap", "mid", "top"):
        for sp in ("soccer", "esports", "rest"):
            X = [r for r in rows if r[1] == lad and (r[5] if r[5] in ("soccer", "esports") else "rest") == sp]
            if not X: continue
            def line(nm, z): print(f"{lad:5s} {sp:8s} {nm:34s} {len(z):3d} rungs ${sum(r[2] * r[4] for r in z):6.1f} -> {sum(r[10] for r in z):+7.1f} | we bought {sum(r[14] for r in z)}")
            line("S, through the book", [r for r in X if r[3] is None]); line(f"W before the pull ({PULL:.0f} ms)", [r for r in X if r[3] is not None and r[3] <= PULL]); line("W later, we are gone", [r for r in X if r[3] is not None and r[3] > PULL])
            if lad == "top" and sp == "soccer": line("ours, before the end game", [r for r in X if not r[9] and (r[3] is None or r[3] <= PULL)]); line("ours, after it", [r for r in X if r[9] and (r[3] is None or r[3] <= PULL)])
    W = [r for r in rows if r[3] is not None and r[2] >= .12 and r[5] == "soccer"]; w = sum(r[2] * r[4] for r in W) or 1
    print(f"soccer 12 - 60 c, later sales within 2 s: {len(W)} rungs ${w:.0f}; share of the dollars within", " ".join(f"{L} ms {sum(r[2] * r[4] for r in W if r[3] <= L) / w:.0%}" for L in (60, 120, 250, 500, 1000)))
    if "list" in sys.argv:
        for r in rows: print(time.strftime("%H:%M:%S", time.gmtime(r[0] / 1000)), f"{r[1]:5s} {r[2]:.2f}", "S     " if r[3] is None else f"W{r[3]:5.0f}", f"{r[5][:7]:7s} {r[6][:58]:58s} side {r[7]} min {r[8]:4.0f} {r[11]:.2f}->{r[12]:.2f} x{r[4]:.0f} {r[10]:+6.1f}", "BOUGHT" if r[14] else "", "" if r[13] and r[13][1] else "(no result yet)")
