"""What happened in every market of one game around a moment: best prices and trades by exchange milliseconds. python goal_line.py GAME-SLUG-PREFIX "2026-12-26 11:47:54" BEFORE AFTER"""
import sys, time, calendar, ms_load
g, at, bef, aft = sys.argv[1], calendar.timegm(time.strptime(sys.argv[2], "%Y-%m-%d %H:%M:%S")), float(sys.argv[3]), float(sys.argv[4])
M, Q, T = ms_load.load(at - 60); a, b = (at - bef) * 1000, (at + aft) * 1000; L = []
for k, m in M.items():
    if not m[0].startswith(g) or k not in Q: continue
    q = Q[k]; prev = None
    for x in q:
        if x[0] < a: prev = x; continue
        if x[0] > b: break
        if prev is None or abs((x[1] or 0) - (prev[1] or 0)) >= .03 or abs((x[2] or 1) - (prev[2] or 1)) >= .03: L.append((x[0], m[0][len(g):], f"{(x if prev is None else prev)[1]:g}/{(x if prev is None else prev)[2]:g} -> {x[1]:g}/{x[2]:g}")); prev = x
    for t in T.get(k, ()):
        if a <= t[0] <= b: L.append((t[0], m[0][len(g):], f"      trade side {t[1]} {t[2]} {t[3]:g} x {t[4]:g}"))
for t, s, w in sorted(L): print(time.strftime("%H:%M:%S", time.gmtime(t / 1000)) + f".{int(t) % 1000:03d}", f"{s[:34]:34s}", w)
