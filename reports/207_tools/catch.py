"""How many of today's falls did the live ladders really buy? The public orders each ladder could have met (today3.py) against our own purchases (own/own.py -> act.json, local only).
python catch.py NAME CHEAP MID TOP [list]      times = the start of each ladder; own.py must have run just before"""
import sys, io, contextlib, runpy, json, time, collections
args = [a for a in sys.argv[1:] if a != "list"]; sys.argv = ["today3.py"] + args
with contextlib.redirect_stdout(io.StringIO()): g = runpy.run_path("today3s.py", run_name="x")
out, SINCE = [x for x in g["out"] if x[0] < time.time() - 660], g["SINCE"]; ACT = json.load(open("/tmp/claude-0/s/591621585521/scratchpad/own/act.json")); B = collections.defaultdict(list); seen = set()
for y in ACT:
    if y.get("side") != "BUY" or y.get("type", "TRADE") != "TRADE": continue
    k = (y["slug"], y["timestamp"], y["outcome_index"], round(float(y["price"]), 3), round(float(y["size"]), 3))
    if k in seen: continue
    seen.add(k); B[y["slug"], int(y["outcome_index"])].append((float(y["timestamp"]), float(y["price"]), float(y["size"])))
RUNGS = {"cheap": (.02, .03, .06), "mid": (.12, .20), "top": (.30, .40, .50, .60)}; used = set()
print(g["seen"], "public orders in", len(g["I"]), "markets")
for lad in ("cheap", "mid", "top"):
    A = sorted(x for x in out if x[1] == lad); rows = []
    for x in A:
        m = [b for b in B.get((x[4], x[5]), []) if abs(b[0] - x[0]) <= 8 and any(abs(b[1] - p) < .004 for p in RUNGS[lad])]
        for b in m: used.add((x[4], x[5], b))
        rows.append((x, m))
    for how, f in (("one order through the book", lambda h: h == "at once"), ("later in the same second and after", lambda h: h != "at once")):
        R = [r for r in rows if f(r[0][2])]; c = [r for r in R if r[1]]
        print(f"{lad:6s} {how:36s} {len(R):3d} chances ${sum(r[0][11] for r in R):6.1f} {sum(r[0][12] for r in R):+7.1f} | bought {len(c):3d} ${sum(b[1] * b[2] for r in c for b in r[1]):6.1f}" + (f" ({len(c) / len(R):.0%})" if R else ""))
    if "list" in sys.argv or True:
        for x, m in rows: print("    ", time.strftime("%H:%M:%S", time.gmtime(x[0])), "BOUGHT" if m else "missed", f"{x[2]:11s} {x[4][:50]:50s} side {x[5]} {x[7]:.2f} -> {x[8]:.3f} x {x[9]:.0f} |", " ".join(f"{p:g}x{k}" for p, k in x[10]), f"{x[13]} {x[12]:+.1f} |", " + ".join(f"{b[2]:g} at {b[1]:g}" for b in m) or x[14])
rest = [(b[0], k[0], b[2], b[1]) for k, v in B.items() for b in v if (k[0], k[1], b) not in used and b[0] >= min(SINCE)]
print("our other purchases:"); [print("    ", time.strftime("%H:%M:%S", time.gmtime(t)), s[:60], f"{n:g} at {p:g}") for t, s, n, p in sorted(rest)]
