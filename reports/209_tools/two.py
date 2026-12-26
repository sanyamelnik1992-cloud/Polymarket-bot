"""The last seconds before two purchases: best prices and trades of the market and how many markets of the same game moved. python two.py"""
import ms_load, time, calendar, numpy as np
M, Q, T = ms_load.load(calendar.timegm((2026, 12, 26, 15, 0, 0)))
t = lambda ms: time.strftime("%H:%M:%S", time.gmtime(ms / 1000)) + f".{int(ms % 1000):03d}"
for slug in ("elc-wol-swa-2026-12-26-first-half-total-0pt5", "elc-whu-nor-2026-12-26-first-half-total-0pt5"):
    i = next(i for i in M if M[i][0] == slug); buy = [x for x in T[i] if abs(x[4] - 166) < 1 and (x[3] > .9 or x[3] < .1)]; t0 = buy[0][0]; ev = M[i][4]
    print(slug, "our purchase", t(t0), "start of the game", str(M[i][1:4]))
    q = Q[i]; L = [(ms, f"Under best {1 - a:.2f}, ask {1 - b:.2f}") for ms, b, a in q if t0 - 45000 < ms < t0 + 3000] + [(x[0], f"      trade {'Over' if x[1] == 0 else 'Under'} {x[2]} {x[3]} x {x[4]:g}") for x in T[i] if t0 - 45000 < x[0] < t0 + 3000]
    L.sort(); [print("  ", t(a), b) for a, b in L[-26:]]
    n = []
    for j in M:
        if M[j][4] == ev and j != i and j in Q and len(Q[j]):
            z = Q[j]; k0, k1, k2 = (np.searchsorted(z[:, 0], t0 - d) - 1 for d in (3000, 1000, 0))
            if min(k0, k1, k2) >= 0:
                m = [(z[k, 1] + z[k, 2]) / 2 for k in (k0, k1, k2)]
                if abs(m[2] - m[0]) >= .1: n.append((M[j][0][len(ev) + 1:], round(m[0], 2), round(m[1], 2), round(m[2], 2)))
    print("   other markets of the game that moved by 10 cents in the 3 s before:", len(n), n[:6])
