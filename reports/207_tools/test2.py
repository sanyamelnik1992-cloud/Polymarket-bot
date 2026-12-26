"""Q2 and Q3 of RULE_JUNE_JULY.md: soccer at 30 + 40 c, $5 each; the middle ladder 20 / 12 c. python jun/test2.py"""
import sys; sys.path[:0] = [".", "soc", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import glob, json, pickle, collections
from concurrent.futures import ProcessPoolExecutor
import rule as R
import test_3040 as T3
from common import ts
from top2 import grp
T3.A0, T3.A1 = ts("2026-06-01T00:00:00Z"), ts("2026-08-03T00:00:00Z")
if __name__ == "__main__":
    IDS, SP = {}, {}
    for k in ("soccer", "esports"):
        for e in json.load(open(f"jun/evs_{k}.json")):
            for m in e[5]:
                s = R.start(e, m)
                if s and sorted(map(str, m[4])) == ["0", "1"]: IDS[m[0]] = (s, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[5] or 0, m[8]); SP[m[0]] = grp(e[0].split("-")[0])
    F = sorted(glob.glob("jun/soccer/orders/*.pkl")) + sorted(glob.glob("jun/esports/orders/*.pkl"))
    with ProcessPoolExecutor(4) as ex: X = [x for z in ex.map(T3.job, [(F[k::16], IDS) for k in range(16)]) for x in z]
    pickle.dump((X, SP), open("jun/x.pkl", "wb")); X = [x for x in X if x[4] in (0., 1., .5)]; S = [x for x in X if SP[x[6]] == "soccer+rest"]
    line = lambda P: T3.line(P); once, same = T3.play(S, "once", {.30: 5., .40: 5.}), T3.play(S, "same", {.30: 5., .40: 5.})
    mix = list(once) + [(t, c * .1, g * .1, e, ty) for t, c, g, e, ty in same] + [(t, -c * .1, -g * .1, e, ty) for t, c, g, e, ty in once]
    print("Q2 soccer 30 + 40 c: first order only", line(once), "\n                     every order     ", line(same), "\n   THE TEST (10 % late)", line(mix))
    for p in (.12, .20, .30, .40, .50, .60): print(f"  soccer {p:.2f} $5: first {line(T3.play(S, 'once', {p: 5.}))}\n                 every {line(T3.play(S, 'same', {p: 5.}))}")
    for g in ("soccer+rest", "esports"):
        Y = [x for x in X if SP[x[6]] == g]
        for m in ("once", "same"): print(f"Q3 middle ladder 20 / 12 c, {g:12s} {'first' if m == 'once' else 'every'} {line(T3.play(Y, m, {.20: 5., .12: 5.}))}")
