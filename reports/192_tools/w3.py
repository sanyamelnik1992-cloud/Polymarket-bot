"""Rule W3 of RULE_W.md, one look: side "No", 12 / 6 / 3 c at $10, gap 20 c, gone at once; daily temperature markets that ended 1 Apr - 19 Nov 2026. python w3.py"""
import an, glob, pickle, collections, time, sys
from an import *
from common import t_by
if __name__ == "__main__":
    F = [f for f in sorted(glob.glob("t_wxmid_*.pkl")) if "2026-04-01" <= f[-14:-4] <= "2026-11-19"]
    with Pool(4) as p:
        X = p.map(prep, F, chunksize=2); W = [w for _, x in X for w in x if w[2] in ("highest temp.", "lowest temp.")]; days = len(F); print(days, "days,", sum(n for n, _ in X), "markets,", len(W), "with an order over 10 c")
        for nm, kw in (("strict", dict(strict=True)), ("pulled after 1 s", dict())):
            A_ = [y for x in p.map(job, [(W[i::24], kw) for i in range(24)]) for y in x]
            for side, P in (("No", [y for y in A_ if y[7][-1] == "1"]), ("Yes", [y for y in A_ if y[7][-1] == "0"])):
                if not P: print(nm, side, "nothing"); continue
                line(f"{nm}, side {side}", P, days); ev = [y[7][:-1].rsplit("-", 1)[0] for y in P]; g = np.array([y[2] for y in P]); dd, mm, inn = collections.Counter(), collections.Counter(), collections.Counter()
                for y in P: dd[time.strftime("%d %b", time.gmtime(y[0]))] += y[2]; mm[time.strftime("%m", time.gmtime(y[0]))] += y[2]; inn[time.strftime("%m", time.gmtime(y[0]))] += y[1]
                print("    t by event", round(t_by(g, ev), 2), "t by day", round(t_by(g, [int(y[0] // 86400) for y in P]), 2), "best day", max(dd.items(), key=lambda x: x[1]), "days in plus", sum(v > 0 for v in dd.values()), "of", len(dd), "| without the 5 best", round(g.sum() - np.sort(g)[-5:].sum(), 1))
                print("    by month", {k: (round(inn[k]), round(mm[k])) for k in sorted(mm)})
                if side == "No":
                    for k in ("highest temp.", "lowest temp."): line("   " + k, [y for y in P if y[5] == k], days)
                    for r in ((.12,), (.06,), (.03,)): line(f"   only {r}", [y for y in P if y[9] == r], days)
                    for a, b in ((0, 6), (6, 12), (12, 24), (24, 48), (48, 999)): line(f"   {a} - {b} h before the end", [y for y in P if a <= y[6] / 3600 < b], days)
            if nm == "strict": pickle.dump(A_, open("P_weather_mid.pkl", "wb"))
