"""Weather "No" with a small purse: $ a day, how often the test ends at its stop within 14 days, deepest fall. python wx_purse.py FROM"""
import pickle, sys, random, collections, time, numpy as np
A0 = sys.argv[1] if len(sys.argv) > 1 else "2026-10-01"; import calendar
t0 = calendar.timegm(time.strptime(A0, "%Y-%m-%d")); t1 = calendar.timegm(time.strptime("2026-12-24", "%Y-%m-%d")); D = (t1 - t0) / 86400
SETS = {"all eight": (.6, .5, .4, .3, .2, .12, .06, .03), "40..3": (.4, .3, .2, .12, .06, .03), "30..3": (.3, .2, .12, .06, .03), "20/12/6/3": (.2, .12, .06, .03), "12/6/3": (.12, .06, .03)}
def go(R, cap, stop, catch, half, seed, a, z, perev=3):
    rnd = random.Random(seed); open_, real, low, peak, spent = [], 0., 0., 0., 0.; end = None; ev = collections.Counter()
    for r in R:
        if r[0] < a: continue
        if r[0] >= z: break
        for o in [o for o in open_ if o[0] <= r[0]]:
            open_.remove(o); real += o[1]; ev[o[3]] -= 1; peak = max(peak, real); low = min(low, real - peak)
            if real <= -stop: return real, spent, low, True
        if rnd.random() > catch or ev[r[6]] >= perev: continue
        if sum(o[2] for o in open_) + r[2] > min(cap, stop + real): continue
        g = r[3] if r[3] < 0 or not half else r[3] / 2
        open_.append((r[4], g, r[2], r[6])); ev[r[6]] += 1; spent += r[2]
    for o in sorted(open_): real += o[1]
    return real, spent, min(low, real - peak), real <= -stop
if __name__ == "__main__":
    ROWS = {k: pickle.load(open(f"wx_rows_{k}.pkl", "rb")) for k in ("S", "SW")}
    for mode in ("S", "SW"):
        for nm, rs in SETS.items():
            R = [r for r in ROWS[mode] if r[1] in rs and r[0] >= t0]; al = [r for r in R if r[0] < t1]; print(f"{mode:2s} {nm:10s} everything ${sum(r[2] for r in al) / D:6.1f} -> {sum(r[3] for r in al) / D:+6.2f} a day |", end="")
            for cap, stop in ((40., 15.), (60., 30.)):
                for catch, half in ((1., False), (.5, True)):
                    X = [go(R, cap, stop, catch, half, s, a, a + 14 * 86400) for a in np.arange(t0, t1 - 14 * 86400, 86400) for s in range(3 if catch < 1 else 1)]
                    print(f" ${cap:.0f}/-{stop:.0f} {'all' if catch == 1 else 'half, half gain'}: {np.mean([x[0] for x in X]) / 14:+5.2f} a day, ends {np.mean([x[3] for x in X]):3.0%} |", end="")
            print()
