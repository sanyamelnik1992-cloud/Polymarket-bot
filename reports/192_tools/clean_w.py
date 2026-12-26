"""The clean test of RULE_W.md: markets that ended 20 Nov - 18 Dec."""
import an, glob, pickle, collections, time, sys
from an import *
if __name__ == "__main__":
    F = [f for f in sorted(glob.glob("t_weather_*.pkl")) if "2026-11-20" <= f[-14:-4] <= "2026-12-18"]
    with Pool(4) as p:
        X = p.map(prep, F); W = [w for _, x in X for w in x if w[2] in ("highest temp.", "lowest temp.")]; days = len(F); print(days, "days,", sum(n for n, _ in X), "markets,", len(W), "with an order over 10 c")
        for nm, kw in (("strict", dict(strict=True)), ("pulled after 1 s", dict())):
            P = [y for x in p.map(job, [(W[i::12], kw) for i in range(12)]) for y in x]; line(nm, P, days)
            ev = [y[7][:-1].rsplit("-", 1)[0] for y in P]; import numpy as np; from common import t_by; g = np.array([y[2] for y in P]); dd = collections.Counter()
            for y in P: dd[time.strftime("%d %b", time.gmtime(y[0]))] += y[2]
            print("    t by event", round(t_by(g, ev), 2), "t by day", round(t_by(g, [int(y[0] // 86400) for y in P]), 2), "best day", max(dd.items(), key=lambda x: x[1]), "days in plus", sum(v > 0 for v in dd.values()), "of", len(dd))
            for k in ("highest temp.", "lowest temp."): line("   " + k, [y for y in P if y[5] == k], days)
            line("   Yes side", [y for y in P if y[7][-1] == "0"], days); line("   No side", [y for y in P if y[7][-1] == "1"], days)
            for r in ((.12,), (.06,), (.03,)): line(f"   only {r}", [y for y in P if y[9] == r], days)
            for a, b in ((0, 6), (6, 12), (12, 24), (24, 48), (48, 999)): line(f"   {a} - {b} h before the end", [y for y in P if a <= y[6] / 3600 < b], days)
            if nm == "strict": pickle.dump(P, open("P_weather_clean.pkl", "wb"))
