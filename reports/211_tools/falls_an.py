"""What the ladders of cheap bids would have made of the recorded falls (pmbot/fallrec.py), by how long a bid stays after the best price fell under its line.
    python falls_an.py FOLDER_OF_JSONL_GZ ... [since=2026-12-26T18:00] [until=...] [list]
A bid stood when the best price of its side was at or over the line of the ladder for three seconds before the fall (that long the bots wait before they place one). A sale = one order of a stranger: all trades of one
millisecond. The bid gets of the first sale that reaches its price what was sold at that price or under it, never more than its own size, and is held to the result (Gamma; without one yet: the last price)."""
import collections, glob, gzip, json, math, os, sys, time, calendar
import httpx
LAD = {.02: ("cheap", 6., .40, .28), .03: ("cheap", 8., .40, .28), .06: ("cheap", 10., .40, .28), .12: ("mid", 5., .42, .40), .20: ("mid", 5., .50, .48), .30: ("top", 1.5, .50, .48), .40: ("top", 2., .60, .58), .50: ("top", 2.5, .70, .68), .60: ("top", 3., .80, .78)}
CUT = (-1, 60, 150, 300, 600, 1000, 1250, 1500, 2000, 3000, 5000)      # ms after the fall; -1 = only sales that ran through a book that still held the line
BACK = ((600, 1250), (600, 1500), (600, 2000), (600, 5000))            # away at once, back from ... to ...
OUT = {"nba", "ufc", "mma", "boxing", "mlb"}
opt = lambda k: next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith(k + "=")), None)
when = lambda x: calendar.timegm(time.strptime(x, "%Y-%m-%dT%H:%M")) * 1000
def results(slugs, cache="falls_results.json"):
    R = json.load(open(cache)) if os.path.exists(cache) else {}; ask = [s for s in sorted(slugs) if s not in R]
    with httpx.Client(headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}, timeout=30) as c:
        for k in range(0, len(ask), 40):
            for closed in ("true", "false"):
                r = c.get("https://gamma-api.polymarket.com/markets", params=[("slug", s) for s in ask[k:k + 40]] + [("closed", closed), ("limit", 50)])
                for m in r.json() if r.status_code == 200 else []:
                    p = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
                    if m.get("closed") and len(p) == 2 and abs(sum(p) - 1) < 1e-6: R[m["slug"]] = p
            time.sleep(.15)
    json.dump(R, open(cache, "w")); return R
def sales(e, s):
    g = collections.OrderedDict()
    for ms, tok, act, p, n in e["x"]:
        if (tok == s) == (act == "S"): g.setdefault((ms, tok, act), []).append((p if tok == s else round(1 - p, 4), n))
    return [(k[0], v) for k, v in g.items()]
def rungs(e):
    """(price, side, ms after the fall or -1, shares) of each sale that reaches a rung whose bid stood before"""
    for s in e["sides"]:
        q = [(ms, b if s == 0 else 1 - a if 0 < a < 1 else 0.) for ms, b, a in e["q"]]
        for p, (lad, usd, line, pull) in LAD.items():
            stood = fell = None; since = None; i = 0; done = False
            for ms, v in sales(e, s):
                while i < len(q) and q[i][0] <= ms - (1 if ms else 0) and q[i][0] < ms:
                    t, b = q[i]; i += 1
                    if b >= pull - 1e-9:
                        if since is None and b >= line - 1e-9: since = t
                        if fell is not None and b >= line - 1e-9 and t - fell > 3000: fell, stood = None, None
                    else:
                        if since is not None and fell is None: fell, stood = t, t - since >= 3000 or since == q[0][0]
                        since = None
                if since is not None and fell is None: d = -1; ok = ms - since >= 3000 or since == q[0][0]
                elif fell is not None: d, ok = ms - fell, stood
                else: continue
                n = sum(x for pr, x in v if pr <= p + 1e-9)
                if ok and n >= 1: yield p, s, d, min(max(5, math.floor(usd / p + 1e-9)), n), ms
X, R, F, FAM = [], {}, [], {}
def main():
    global X, R, F; A, Z = when(opt("since") or "2020-01-01T00:00"), when(opt("until") or "2099-01-01T00:00"); seen = set()
    for d in [a for a in sys.argv[1:] if os.path.isdir(a)]:
        for f in sorted(glob.glob(d + "/*.jsonl.gz")):
            for l in gzip.open(f, "rt"):
                e = json.loads(l)
                if A <= e["t"] < Z and (e["slug"], e["t"]) not in seen and e.get("fam") not in OUT and e["slug"].split("-")[0] not in OUT: seen.add((e["slug"], e["t"])); F.append(e)
    R = results({e["slug"] for e in F}); open_ = 0; FAM.update({(e["slug"], e["t"]): e.get("fam") for e in F})
    for e in F:
        last = next((v for k, v in sorted(e["after"].items(), key=lambda x: -int(x[0])) if v), None)
        for p, s, d, n, ms in rungs(e):
            pay = R[e["slug"]][s] if e["slug"] in R else None
            if pay is None: open_ += 1; b = (last[0] if s == 0 else 1 - last[1]) if last else 0.; pay = 1. if b > .9 else 0. if b < .1 else b
            X.append((e["slug"], e["t"], p, s, d, n * p, n * (pay - p), LAD[p][0], e["ev"] or e["slug"], ms))
    span = (max(e["t"] for e in F) - min(e["t"] for e in F)) / 86.4e6 if F else 0
    print(f"{len(F)} falls in {span:.2f} days, {len(X)} sales to a rung, {open_} without a result yet")
    def make(rule):
        """first sale per rung and fall that the rule lets through"""
        got = {}
        for x in sorted(X, key=lambda x: x[1] + x[9]):
            if rule(x[4]) and (x[0], x[1], x[2], x[3]) not in got: got[x[0], x[1], x[2], x[3]] = x
        return list(got.values())
    def show(name, Y, lad):
        Y = [y for y in Y if y[7] == lad]; ev = collections.defaultdict(float)
        for y in Y: ev[y[8], int(y[1] // 60000)] += y[6]
        v = sorted(ev.values(), reverse=True); t = sum(v) / math.sqrt(sum(x * x for x in v)) if any(v) else 0
        print(f"  {name:22s} {len(Y):4d} rungs in {len(v):3d} moments ${sum(y[5] for y in Y):6.0f} -> {sum(v):+7.1f}  without the 3 best moments {sum(v[3:]):+7.1f}  won {sum(y[6] > 0 for y in Y):3d}  t {t:+.1f}")
    for lad in ("cheap", "mid", "top"):
        print(lad)
        for c in CUT: show("through the book" if c < 0 else f"stays {c} ms", make(lambda d: d <= c), lad)
        for a, b in BACK: show(f"away, back {a}-{b} ms", make(lambda d: d < 0 or d <= 60 or a <= d <= b), lad)
    if "list" in sys.argv:
        for x in sorted(make(lambda d: d <= 5000), key=lambda x: x[1]): print(time.strftime("%d %H:%M:%S", time.gmtime(x[1] / 1000)), f"{x[7]:5s} {x[2]:.2f} side {x[3]} {x[4]:5d} ms ${x[5]:5.1f} -> {x[6]:+6.1f} {x[0]}{'' if x[0] in R else '  (no result yet)'}")
main()
