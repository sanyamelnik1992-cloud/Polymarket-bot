import sys; sys.argv = ["x"]
src = open("relladder.py").read(); exec(src[:src.index("for k, (a, b) in L.items():")])
M = {"now": L["fixed 6 / 3 / 2 c (now)"], "now x 2": ([], [(.06, 20), (.03, 16), (.02, 12)]), "now + 12 c $10 + 20 c $10": L["now + 12 c $10 + 20 c $10 fixed"], "now + 30 c under $10": ([(.30, 10)], [(.06, 10), (.03, 8), (.02, 6)]), "now + 20, 30, 40 c under $10 each": ([(.2, 10), (.3, 10), (.4, 10)], [(.06, 10), (.03, 8), (.02, 6)])}
for k, (a, b) in M.items():
    P = run(a, b); c, g = sum(p[1] for p in P), [p[2] for p in P]; out = []
    for usd, stop in ((60, 30), (150, 100), (400, 250)):
        out.append(f"${usd} at once / -${stop}: " + ", ".join(f"{z[0]:3.0%} {z[1]:+5.1f}" for z in (capped(P, s, h, usd, stop, n=250) for s, h in ((.3, .5), (.3, 1 / 3)))))
    print(f"{k:34s} {len(P) / DAYS:5.1f} a day ${c / DAYS:5.0f} -> {sum(g) / DAYS:+5.0f} | " + " | ".join(out), flush=True)
