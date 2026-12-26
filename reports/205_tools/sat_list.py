"""Which sweeps of last night could our bids during games have bought? The order of the trades inside a second is the exchange's. python night_list.py LO RUNGS NBA(0/1) [touch]"""
import sys, time
sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import rule as R
X = [z for z in R.load("sat/" + sys.argv[4], "gb", "ev") if z[0][3] >= float(sys.argv[5])]
lo, rungs, nba = float(sys.argv[1]), [tuple(float(y) for y in r.split(":")) for r in sys.argv[2].split(",")], sys.argv[3] == "1"
print(len(X), "deep orders in play since", time.strftime("%d %H:%M", time.gmtime(float(sys.argv[5])))); tot, seen = {}, set()
for x, sp, slug in sorted(X, key=lambda z: z[0][3]):
    eid, cid, s, t, top, ref, lv, D, late, lastbid, pay, closed, last, rate, fam, start, tick = x
    if sp == "nba" and not nba: continue
    how = next((n for n, r in (("at once", top), ("same second", ref[0]), ("+1 s", ref[1]), ("+2 s", ref[2])) if lo - 1e-9 <= r <= .985 and r >= min(p for p, _ in rungs) + .2 - 1e-9), None)
    if how is None: continue
    r = {"at once": top, "same second": ref[0], "+1 s": ref[1], "+2 s": ref[2]}[how]; got, used = [], 0.
    for p, S in rungs:
        if r < max(p + .2, lo) - 1e-9: continue
        through = sum(n for y, n in lv if y <= p - tick + 1e-6) - used; at = sum(n for y, n in lv if abs(y - p) < 1e-6)
        q = min(int(S / p + 1e-9), through if through >= 1 else at)
        if q >= 1: got.append((p, round(q), "" if through >= 1 else "=")); used += q
    if not got: continue
    cost, n = sum(p * q for p, q, _ in got), sum(q for _, q, _ in got); sold = sum(q for a, q in (D.get(round(r, 4)) or []))
    res = "back" if sold >= n else "won" if pay else "lost" if pay == 0 else "?"; val = n * r if res == "back" else n * (pay or 0)
    k = tot.setdefault(how, [0, 0., 0.]); k[0] += 1; k[1] += cost; k[2] += val - cost
    print(time.strftime("%d %H:%M:%S", time.gmtime(t)), f"{how:11} {sp:6} was {r:.2f} order {top:.2f} -> {min(p for p, _ in lv):.3f} x {sum(n for p, n in lv):5.0f} | {' '.join(f'{p:g}{e}x{q}' for p, q, e in got):28} ${cost:5.1f} {res:5} {val - cost:+7.1f}  {slug} {'No' if s else 'Yes'}")
print({k: (v[0], round(v[1]), round(v[2])) for k, v in tot.items()})
